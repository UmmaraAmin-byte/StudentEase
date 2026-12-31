import { expect, type Page, test } from '@playwright/test'

const PASSWORD = 'correct horse battery'

async function register(page: Page) {
  const email = `${crypto.randomUUID()}@example.com`
  await page.goto('/')
  await page.getByRole('link', { name: 'Create an account' }).click()
  await page.getByLabel('Full name').fill('Sample Student')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('heading', { name: 'No upcoming exams' })).toBeVisible()
  return email
}

async function addSemester(page: Page) {
  await page.getByRole('link', { name: 'Semesters', exact: true }).click()
  await page.getByRole('button', { name: 'Add semester' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Name').fill('Fall 2026')
  await dialog.getByLabel('Starts').fill('2026-09-01')
  await dialog.getByLabel('Ends').fill('2027-01-31')
  await dialog.getByRole('button', { name: 'Add semester' }).click()
  await expect(page.getByRole('heading', { name: 'Fall 2026' })).toBeVisible()
}

function inDays(days: number) {
  const d = new Date(Date.now() + days * 86_400_000)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T09:00`
}

async function addCourse(page: Page, title: string, exam: string) {
  await page.getByRole('link', { name: 'Semesters', exact: true }).click()
  await page.getByRole('button', { name: 'Add course' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Course title').fill(title)
  await dialog.getByLabel('Exam date and time (optional)').fill(exam)
  await dialog.getByLabel('Exam format').selectOption('mixed')
  await dialog.getByLabel('Target grade, % (optional)').fill('85')
  await dialog.getByRole('button', { name: 'Add course' }).click()
}

test('a student registers, adds a course, changes it and deletes it', async ({ page }) => {
  await register(page)
  await addSemester(page)

  await addCourse(page, 'Software Quality', '2020-01-01T09:00')
  await expect(page.getByText('The exam date must be in the future')).toBeVisible()
  await page.getByRole('dialog').getByLabel('Exam date and time (optional)').fill(inDays(4))
  await page.getByRole('dialog').getByRole('button', { name: 'Add course' }).click()
  await expect(page.getByRole('heading', { name: 'Software Quality' })).toBeVisible()
  await expect(page.getByText('4 days left')).toBeVisible()
  await expect(page.getByText('85%')).toBeVisible()

  await addCourse(page, 'Machine Learning', inDays(20))
  await expect(page.getByRole('heading', { name: 'Machine Learning' })).toBeVisible()

  await page.getByRole('link', { name: 'Dashboard' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Software Quality: 4 days left')
  await expect(page.getByRole('listitem').filter({ hasText: 'Machine Learning' })).toContainText('20 days left')
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow).toBe(0)

  await page.getByRole('link', { name: /Software Quality/ }).click()
  await page.getByRole('button', { name: 'Edit course' }).click()
  await page.getByRole('dialog').getByLabel('Course title').fill('Software Testing')
  await page.getByRole('button', { name: 'Save changes' }).click()
  await expect(page.getByRole('heading', { name: 'Software Testing' })).toBeVisible()

  await page.getByRole('button', { name: 'Delete' }).click()
  await page.getByRole('button', { name: 'Delete course' }).click()
  await expect(page.getByRole('heading', { name: 'Semesters' })).toBeVisible()
  await expect(page.getByText('Software Testing')).toHaveCount(0)
  await expect(page.getByText('Machine Learning')).toBeVisible()
})

test('the session survives a reload and ends at log out', async ({ page }) => {
  const email = await register(page)
  await page.getByRole('link', { name: 'Profile' }).click()
  await page.getByLabel('Study time per day, in minutes').fill('90')
  await page.getByRole('button', { name: 'Save profile' }).click()
  await expect(page.getByText('Profile saved')).toBeVisible()
  await page.reload()
  await expect(page.getByLabel('Study time per day, in minutes')).toHaveValue('90')

  await page.getByRole('button', { name: 'Log out' }).click()
  await expect(page.getByRole('heading', { name: 'Log in' })).toBeVisible()
  await page.goto('/semesters')
  await expect(page.getByRole('heading', { name: 'Log in' })).toBeVisible()

  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill('not the password')
  await page.getByRole('button', { name: 'Log in' }).click()
  await expect(page.getByRole('alert')).toHaveText('Email or password is incorrect')
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: 'Log in' }).click()
  await expect(page.getByRole('heading', { name: 'Semesters' })).toBeVisible()
})

test('one student cannot open another student’s course', async ({ page, browser }) => {
  await register(page)
  await addSemester(page)
  await addCourse(page, 'Private Course', inDays(10))
  await expect(page.getByRole('heading', { name: 'Private Course' })).toBeVisible()

  const other = await (await browser.newContext()).newPage()
  await register(other)
  await other.goto(page.url())
  await expect(other.getByRole('heading', { name: 'This course does not exist' })).toBeVisible()
  await expect(other.getByText('Private Course')).toHaveCount(0)
})
