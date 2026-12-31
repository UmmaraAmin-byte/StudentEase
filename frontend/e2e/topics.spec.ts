import { expect, test } from '@playwright/test'

import { addCourse, addSemester, inDays, noSidewaysScroll, register } from './helpers'

const file = (name: string, text: string) => ({ name, mimeType: 'text/plain', buffer: Buffer.from(text) })

test('a student builds, reads and corrects the topic map', async ({ page }) => {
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

  await page.getByRole('link', { name: 'Topics' }).click()
  await page.getByRole('link', { name: 'Choose in your profile' }).click()
  await page.getByLabel('Send passages of my documents to Google Gemini').click()
  await expect(page.getByLabel('Send passages of my documents to Google Gemini')).toBeChecked()
  await page.goBack()
  await page.getByRole('button', { name: 'Build topic map' }).click()
  await expect(page.getByText('3 topics, 1 without material')).toBeVisible({ timeout: 30_000 })

  // The map works with the keyboard, in learning order.
  await page.getByRole('button', { name: 'Map', exact: true }).click()
  const first = page.getByRole('button', { name: /^Unit testing/ })
  await first.focus()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', { name: /^Integration testing/ })).toBeFocused()
  await noSidewaysScroll(page)
  await page.screenshot({ path: test.info().outputPath('map.png'), fullPage: true })
  await page.keyboard.press('Enter')
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByText('“Integration testing checks that parts work together.”')).toBeVisible()
  await expect(dialog.getByRole('link', { name: 'lecture 1.txt, Part 1' })).toBeVisible()
  await page.screenshot({ path: test.info().outputPath('topic.png') })
  await dialog.getByRole('button', { name: 'Unit testing is right' }).click()
  await expect(dialog.getByText('Parts come before the whole (suggested by AI)')).toHaveCount(0)
  await dialog.getByRole('button', { name: 'Edit topic' }).click()
  await dialog.getByLabel('Share of the exam, % (optional)').fill('40')
  await dialog.getByRole('button', { name: 'Save topic' }).click()
  await expect(dialog.getByText('40% of the exam')).toBeVisible()
  await dialog.getByRole('button', { name: 'Close' }).click()

  await page.getByRole('button', { name: 'List', exact: true }).click()
  await expect(page.getByRole('listitem').filter({ hasText: 'Regression testing' })).toContainText('No material')
  await expect(page.getByRole('listitem').filter({ hasText: 'Integration testing' })).toContainText('40% of exam')
  await noSidewaysScroll(page)

  await page.getByRole('button', { name: 'Add topic' }).click()
  await dialog.getByLabel('Topic name').fill('Mutation testing')
  await dialog.getByRole('button', { name: 'Add topic' }).click()
  await expect(page.getByText('4 topics, 2 without material')).toBeVisible()
})
