import { expect, type Page } from '@playwright/test'

export const PASSWORD = 'correct horse battery'

export async function register(page: Page) {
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

export async function noSidewaysScroll(page: Page) {
  const extra = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(extra).toBe(0)
}
