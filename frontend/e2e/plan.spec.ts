import { expect, test } from '@playwright/test'

import { courseWithTopics, pageIsSound } from './helpers'

test('agents propose a plan, and the student approves, changes and follows it', async ({ page }) => {
  test.setTimeout(120_000)
  const shot = (name: string) => page.screenshot({ path: test.info().outputPath(name), fullPage: true })
  await courseWithTopics(page)
  await page.getByRole('link', { name: 'Back to Software Quality' }).click()
  await page.getByRole('link', { name: 'Study plan' }).click()
  await page.getByRole('button', { name: 'Make my study plan' }).click()

  // Each step is shown with its reason
  await expect(page.getByText('Needs your approval')).toBeVisible({ timeout: 40_000 })
  await expect(page.getByText('Read your results')).toBeVisible()
  await expect(page.getByText('Why: The exam is near')).toBeVisible()
  await expect(page.getByText('Waits for you')).toBeVisible()
  await pageIsSound(page)
  await shot('run.png')

  // Nothing starts before the approval, and the proposal can be changed
  await page.getByRole('link', { name: 'See the proposed plan' }).click()
  await expect(page.getByRole('heading', { name: 'Proposed plan' })).toBeVisible()
  await expect(page.getByText('It is your first plan for this course')).toBeVisible()
  await expect(page.getByRole('checkbox')).toHaveCount(0)
  await page.getByRole('button', { name: /^Skip: / }).first().click()
  await expect(page.getByText('Skipped')).toBeVisible()
  await pageIsSound(page)
  await shot('proposal.png')
  await page.getByRole('button', { name: 'Approve and start' }).click()
  await expect(page.getByRole('heading', { name: /^Your plan until/ })).toBeVisible()
  await expect(page.getByText('Skipped')).toBeVisible()

  // Doing and moving
  await page.getByRole('checkbox', { name: /^Done: / }).nth(1).click()
  await expect(page.getByText(/^1 of \d+ tasks done/)).toBeVisible()
  const move = page.getByRole('button', { name: /^Change day: / }).last()
  await move.click()
  const day = page.getByLabel('New day')
  await day.fill((await day.getAttribute('min'))!)
  await page.getByRole('button', { name: 'Move task' }).click()
  await expect(page.getByText(/no free study time/).or(page.getByLabel('New day'))).toBeVisible()
  await pageIsSound(page)
  await shot('plan.png')

  // A task opens what it needs, and leads to the next one
  await page.getByText('How this plan works').click()
  await expect(page.getByText('takes the task out of your plan')).toBeVisible()
  await page.getByRole('link', { name: /^Start (reading|practising|revising): .*(Unit|Integration) testing$/ }).first().click()
  await expect(page.getByRole('heading', { level: 1, name: /^(Read|Practise|Revise): / })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Prepare 5 questions' })).toBeVisible()
  await pageIsSound(page)
  await shot('task.png')
  await page.getByRole('button', { name: 'I am done with this task' }).click()
  await expect(page.getByText('This task is done.')).toBeVisible()
  await page.getByRole('link', { name: 'Back to your plan' }).click()
  await expect(page.getByText(/^2 of \d+ tasks done/)).toBeVisible()

  // The run is finished, and the messages lead back to it
  await page.getByRole('link', { name: /^Notifications/ }).click()
  await expect(page.getByRole('heading', { name: 'Notifications' })).toBeVisible()
  await shot('notifications.png')
  await page.getByRole('link', { name: /the agents finished/ }).click()
  await expect(page.getByRole('status')).toHaveText('Finished', { timeout: 20_000 })
  await expect(page.getByRole('listitem').filter({ hasText: /^You approved plan 1/ })).toBeVisible()

  // The work of today is on the dashboard
  await page.getByRole('link', { name: 'Dashboard' }).click()
  await expect(page.getByRole('heading', { name: 'Today’s tasks' })).toBeVisible()
  await pageIsSound(page)
  await shot('dashboard.png')
})
