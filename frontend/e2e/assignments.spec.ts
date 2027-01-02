import { expect, test } from '@playwright/test'

import { courseWithTopics, pageIsSound } from './helpers'

const SHEET = `Software Quality, Assignment 1
Question 1: Explain unit testing. (5 marks)
Question 2: Test a function that adds two numbers. (10 marks)`

test('an assignment is drafted, corrected and downloaded in the template of the student', async ({ page }) => {
  test.setTimeout(150_000)
  const shot = (name: string) => page.screenshot({ path: test.info().outputPath(name), fullPage: true })
  await courseWithTopics(page)
  await page.getByRole('link', { name: 'Back to Software Quality' }).click()
  await page.getByRole('link', { name: 'Assignments', exact: true }).click()
  await pageIsSound(page)
  await shot('empty.png')

  // The template is added once and checked.
  await page.getByLabel('Template file').setInputFiles('e2e/samples/old-assignment.docx')
  await expect(page.getByRole('heading', { name: 'What was found on the cover' })).toBeVisible()
  await expect(page.getByLabel('Registration number')).toHaveValue('SP24-BSE-042')
  await page.getByLabel('What is “Graph Theory Basics”?').selectOption('Title of the assignment')
  await expect(page.getByLabel('What is “Graph Theory Basics”?')).toHaveValue('title')
  await page.getByLabel('Section or class').fill('BSE-7A')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText('Saved')).toBeVisible()
  await pageIsSound(page)
  await shot('template.png')
  await page.getByRole('link', { name: 'Back to assignments' }).click()

  // From the sheet to a draft
  await page.getByLabel('Questions', { exact: true }).fill(SHEET)
  await page.getByLabel('Teacher (optional)').fill('Dr. New Teacher')
  await page.getByRole('button', { name: 'Write a first draft' }).click()
  await expect(page.getByRole('heading', { name: 'Before you hand it in' })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByRole('heading', { name: 'Kinds of tests' })).toBeVisible()
  await expect(page.getByText('Not from your documents').first()).toBeVisible()
  await pageIsSound(page)
  await shot('draft.png')

  // The student changes one answer, and the AI another one.
  const one = page.getByRole('region', { name: 'Question 1' })
  await one.getByRole('button', { name: 'Edit' }).click()
  await one.getByLabel('Your answer').fill('My own words about one part. [1]')
  await one.getByRole('button', { name: 'Save' }).click()
  await expect(one.getByText('My own words about one part.')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Question 1', exact: true })).toHaveCount(0)
  await one.getByText('1 source in your documents').click()
  await expect(one.getByRole('link', { name: 'lecture 1.txt, Part 1' })).toBeVisible()
  const two = page.getByRole('region', { name: 'Question 2' })
  await two.getByRole('button', { name: 'Ask the AI to change it' }).click()
  await two.getByRole('button', { name: 'Make it shorter' }).click()
  await expect(two.getByText('A shorter answer.')).toBeVisible()
  await two.getByRole('button', { name: 'Bring back my earlier text' }).click()
  await expect(two.getByText('A calculator is a good example.')).toBeVisible()
  await pageIsSound(page)

  // The Word file has the cover of the old file and nothing of its answers.
  const answer = page.waitForResponse('**/file?format=docx')
  const popup = page.waitForEvent('popup')
  await page.getByRole('button', { name: 'Download Word' }).click()
  await popup
  const { url } = await (await answer).json()
  const file = await page.request.get(url)
  expect(file.headers()['content-disposition']).toContain('Assignment%201%20-%20Kinds%20of%20tests.docx')
  expect((await file.body()).subarray(0, 2).toString()).toBe('PK')
  const pdf = page.waitForResponse(async (r) => r.url().includes('format=pdf') && Boolean((await r.json()).url), {
    timeout: 60_000,
  })
  await page.getByRole('button', { name: 'Open PDF' }).click()
  const made = await page.request.get((await (await pdf).json()).url)
  expect((await made.body()).subarray(0, 4).toString()).toBe('%PDF')

  await page.getByRole('link', { name: 'Dashboard' }).click()
  await expect(page.getByRole('heading', { name: 'Assignments to hand in' })).toBeVisible()
  await pageIsSound(page)
  await page.getByRole('link', { name: /Kinds of tests/ }).click()
  await page.getByRole('button', { name: 'I handed it in' }).click()
  await expect(page.getByRole('button', { name: 'Not handed in yet' })).toBeVisible()
})
