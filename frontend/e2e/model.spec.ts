import { expect, test } from '@playwright/test'

import { pageIsSound, register } from './helpers'

test('a student watches a real training and decides what the model may learn from', async ({ page }) => {
  test.setTimeout(120_000)
  await register(page)
  await page.getByRole('link', { name: 'Model', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'How the AI model learns' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Does learning from students help?' })).toBeVisible()
  await expect(page.getByText('8.9 points too high')).toBeVisible()
  await pageIsSound(page)

  // Nothing here is played: the service trains while the page waits.
  const practice = page.getByRole('region', { name: 'Watch a training' })
  await practice.getByRole('button', { name: 'Train now' }).click()
  await expect(practice.getByRole('button', { name: 'Train now' })).toBeEnabled({ timeout: 60_000 })
  await expect(practice.getByText(/made-up answers of 60 made-up students/)).toBeVisible()
  await expect(practice.getByText('The error after each round of training')).toBeVisible()
  await practice.getByRole('img').focus()
  await page.keyboard.press('ArrowRight')
  await expect(practice.getByText(/^Round \d+: 0\.\d+ for students it has not seen/)).toBeVisible()

  const share = page.getByRole('checkbox', { name: 'Let the model learn from my answers' })
  await expect(share).not.toBeChecked()
  await share.click()
  await expect(share).toBeChecked()
  await expect(page.getByText('You share 0 answers.')).toBeVisible()
  await pageIsSound(page)
  await page.screenshot({ path: test.info().outputPath('model.png'), fullPage: true })
  await page.getByRole('link', { name: 'Profile' }).click()
  await expect(page.getByLabel('Use my results to improve the predictions')).toBeChecked()
})
