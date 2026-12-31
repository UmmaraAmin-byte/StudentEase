import { expect, test } from '@playwright/test'

import { addCourse, addSemester, inDays, noSidewaysScroll, register } from './helpers'

// These tests need the worker running, because the files are really read.
const READ = { timeout: 45_000 }

test('a student uploads a ZIP, searches it and opens the page', async ({ page }) => {
  await register(page)
  await addSemester(page)
  await addCourse(page, 'Software Quality', inDays(20))
  await page.getByLabel('Files to upload').setInputFiles('e2e/samples/SQE.zip')
  await page.getByRole('button', { name: 'Upload', exact: true }).click()

  await expect(page.getByRole('heading', { name: 'SQE/Lectures' })).toBeVisible(READ)
  await expect(page.getByLabel('Type of Lecture 1.pdf')).toHaveValue('lecture')
  await expect(page.getByLabel('Type of 2025.docx')).toHaveValue('past_paper')
  await expect(page.getByText('This file type is not supported')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Lecture 1.pdf' })).toBeVisible(READ)
  await expect(page.getByRole('link', { name: '2025.docx' })).toBeVisible(READ)
  await noSidewaysScroll(page)
  await page.screenshot({ path: test.info().outputPath('library.png'), fullPage: true })

  await page.getByRole('searchbox').fill('checking that old features still work')
  await page.getByRole('button', { name: 'Search' }).click()
  await page.getByRole('link', { name: 'Lecture 1.pdf, Page 2' }).first().click()
  await expect(page.getByRole('heading', { name: 'Regression testing' })).toBeVisible()
  await expect(page.getByRole('cell', { name: 'One part alone' })).toBeVisible()
  const picture = page.getByAltText('Page 2 as it looks in the original')
  await expect.poll(() => picture.evaluate((i: HTMLImageElement) => i.naturalWidth)).toBeGreaterThan(100)
  await noSidewaysScroll(page)
  await page.screenshot({ path: test.info().outputPath('page.png'), fullPage: true })

  await page.getByRole('link', { name: 'Back to the course' }).click()
  await page.getByRole('button', { name: 'Delete Lecture 1.pdf' }).click()
  await page.getByRole('button', { name: 'Delete document' }).click()
  await expect(page.getByText('Lecture 1.pdf')).toHaveCount(0)
})

test('a student corrects a handwritten page', async ({ page }) => {
  await register(page)
  await page.getByRole('link', { name: 'Profile' }).click()
  const consent = page.getByLabel('Send my handwritten pages to Google Gemini to read them')
  await expect(consent).not.toBeChecked()

  await addSemester(page)
  await addCourse(page, 'Biology', inDays(20))
  await page.getByLabel('Files to upload').setInputFiles('e2e/samples/notes.png')
  await page.getByLabel('Type of material').selectOption('handwritten')
  await page.getByRole('button', { name: 'Upload', exact: true }).click()
  await page.getByRole('link', { name: '1 page to check' }).click(READ)
  await expect(page.getByText('Compare this text with the original')).toBeVisible()
  await expect(page.getByText(/Regression testing checks/)).toBeVisible()
  await page.screenshot({ path: test.info().outputPath('check.png'), fullPage: true })

  await page.getByRole('button', { name: 'Correct the text' }).click()
  await page.getByLabel('Page text').fill('## Cell division\n\nThe third phase is anaphase.')
  await page.getByRole('button', { name: 'Save text' }).click()
  await expect(page.getByRole('heading', { name: 'Cell division' })).toBeVisible()
  await expect(page.getByText('Corrected by you')).toBeVisible()

  await page.getByRole('link', { name: 'Back to the course' }).click()
  await expect(page.getByText('page to check')).toHaveCount(0)
  await page.getByRole('searchbox').fill('anaphase')
  await page.getByRole('button', { name: 'Search' }).click()
  await expect(page.getByRole('link', { name: 'notes.png, Image' })).toBeVisible()
})
