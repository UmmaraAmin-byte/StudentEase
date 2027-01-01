import { AxeBuilder } from '@axe-core/playwright'
import { expect, type Page } from '@playwright/test'

export const PASSWORD = 'correct horse battery'

export async function register(page: Page) {
  const email = `${crypto.randomUUID()}@example.com`
  await page.goto('/')
  await page.getByRole('link', { name: 'Create an account' }).click()
  await page.getByLabel('Full name').fill('Sample Student')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByLabel('I am 18 or older').check()
  await page.getByLabel(/I accept the/).check()
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('heading', { name: 'No upcoming exams' })).toBeVisible()
  return email
}

export async function addSemester(page: Page) {
  await page.getByRole('link', { name: 'Semesters', exact: true }).click()
  await page.getByRole('button', { name: 'Add semester' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Name').fill('Fall 2026')
  await dialog.getByLabel('Starts').fill('2026-09-01')
  await dialog.getByLabel('Ends').fill('2027-01-31')
  await dialog.getByRole('button', { name: 'Add semester' }).click()
  await expect(page.getByRole('heading', { name: 'Fall 2026' })).toBeVisible()
}

export function inDays(days: number) {
  const d = new Date(Date.now() + days * 86_400_000)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T09:00`
}

export async function addCourse(page: Page, title: string, exam: string) {
  await page.getByRole('link', { name: 'Semesters', exact: true }).click()
  await page.getByRole('button', { name: 'Add course' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Course title').fill(title)
  await dialog.getByLabel('Exam date and time (optional)').fill(exam)
  await dialog.getByLabel('Exam format').selectOption('mixed')
  await dialog.getByLabel('Target grade, % (optional)').fill('85')
  await dialog.getByRole('button', { name: 'Add course' }).click()
}

/** The layout fits, and the automatic checks of WCAG 2.2 AA find nothing. */
export async function pageIsSound(page: Page) {
  const extra = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(extra).toBe(0)
  // Colors change softly after a click, so wait for their final contrast.
  await page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished.catch(() => null))))
  const { violations } = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
    .analyze()
  expect(violations.map((v) => [v.id, v.nodes.map((n) => n.target.join(' '))])).toEqual([])
}

/** A course with three topics. Two of them have material. */
export async function courseWithTopics(page: Page) {
  const file = (name: string, text: string) => ({ name, mimeType: 'text/plain', buffer: Buffer.from(text) })
  await register(page)
  await addSemester(page)
  await addCourse(page, 'Software Quality', inDays(20))
  await page
    .getByLabel('Files to upload')
    .setInputFiles([
      file('syllabus.txt', 'Unit testing, Integration testing, Regression testing'),
      file('lecture 1.txt', 'Unit testing checks one part alone.\n\nIntegration testing checks that parts work together.'),
    ])
  await page.getByRole('button', { name: 'Upload', exact: true }).click()
  await expect(page.getByRole('link', { name: 'syllabus.txt' })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByRole('link', { name: 'lecture 1.txt' })).toBeVisible({ timeout: 30_000 })
  await page.getByRole('link', { name: 'Topics', exact: true }).click()
  await page.getByRole('link', { name: 'Choose in your profile' }).click()
  await page.getByLabel('Send passages of my documents').click()
  await expect(page.getByLabel('Send passages of my documents')).toBeChecked()
  await page.goBack()
  await page.getByRole('button', { name: 'Build topic map' }).click()
  await expect(page.getByText('3 topics, 1 without material')).toBeVisible({ timeout: 30_000 })
}
