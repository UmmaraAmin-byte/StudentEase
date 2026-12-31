import { expect, test } from '@playwright/test'

import { courseWithTopics, noSidewaysScroll } from './helpers'

test('a student builds, reads and corrects the topic map', async ({ page }) => {
  test.setTimeout(60_000)
  await courseWithTopics(page)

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
