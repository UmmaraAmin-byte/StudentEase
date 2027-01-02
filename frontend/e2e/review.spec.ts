import { expect, test } from '@playwright/test'

import { courseWithTopics, pageIsSound } from './helpers'

test('a wrong answer comes back as a card, in the mistakes and on the sheet', async ({ page }) => {
  test.setTimeout(120_000)
  const shot = (name: string) => page.screenshot({ path: test.info().outputPath(name), fullPage: true })
  await courseWithTopics(page)
  await page.getByRole('link', { name: 'Back to Software Quality' }).click()
  await expect(page.getByRole('heading', { name: 'Your first steps' })).toBeVisible()
  await expect(page.getByText('Build the topic map (done)')).toBeVisible()
  await pageIsSound(page)
  await shot('course.png')

  // One wrong answer in a quiz
  await page.getByRole('link', { name: 'Practice tests' }).click()
  await page.getByRole('button', { name: 'Free practice' }).click()
  await page.getByLabel('Questions', { exact: true }).fill('3')
  await page.getByRole('button', { name: 'Prepare test' }).click()
  await page.getByRole('button', { name: 'Start' }).click({ timeout: 30_000 })
  await page.getByLabel('Wrong one', { exact: true }).check()
  await page.getByRole('button', { name: 'Check answer' }).click()
  await expect(page.getByText('Mixes up a part and the whole')).toBeVisible()
  await page.getByRole('link', { name: 'All tests' }).click()
  await page.getByRole('link', { name: 'Back to Software Quality' }).click()

  // It is the first card. Not known once more, it returns at the end of the round.
  await page.getByRole('link', { name: 'Review cards' }).click()
  await expect(page.getByText('You got this wrong before')).toBeVisible()
  await pageIsSound(page)
  await shot('card.png')
  await page.getByLabel('Wrong one', { exact: true }).check()
  await page.getByRole('button', { name: 'Check' }).click()
  await expect(page.getByText('Not right')).toBeVisible()
  await pageIsSound(page)
  await shot('card-answer.png')
  await page.getByRole('button', { name: 'Next card' }).click()
  await expect(page.getByText('From your notes')).toBeVisible()
  while (await page.getByText('From your notes').isVisible()) {
    await page.getByRole('button', { name: 'Show the answer' }).click()
    await page.getByRole('button', { name: 'I knew it' }).click()
    await expect(page.getByRole('button', { name: 'I knew it' })).toHaveCount(0)
  }
  await expect(page.getByText('One more try')).toBeVisible()
  await page.getByLabel('The right one').check()
  await page.getByRole('button', { name: 'Check' }).click()
  await page.getByRole('button', { name: 'Next card' }).click()
  await expect(page.getByText('You finished this round')).toBeVisible()
  await expect(page.getByText('1 needed another look and comes back tomorrow.')).toBeVisible()
  await page.reload()
  await expect(page.getByText('Nothing to review today')).toBeVisible()

  await page.getByRole('link', { name: 'See all your mistakes' }).click()
  await expect(page.getByText('1 wrong answer, newest first.')).toBeVisible()
  await page.getByText('Why', { exact: true }).click()
  await expect(page.getByText('Mixes up a part and the whole')).toBeVisible()
  await pageIsSound(page)
  await shot('mistakes.png')

  await page.getByRole('link', { name: 'Back to Software Quality' }).click()
  await page.getByRole('link', { name: 'Revision sheet' }).click()
  await expect(page.getByText('You got this wrong')).toBeVisible()
  await pageIsSound(page)
  await shot('sheet.png')

  await page.getByRole('link', { name: 'Dashboard' }).click()
  await expect(page.getByRole('heading', { name: 'Your first steps' })).toBeVisible()
  await pageIsSound(page)
  await shot('dashboard.png')
})
