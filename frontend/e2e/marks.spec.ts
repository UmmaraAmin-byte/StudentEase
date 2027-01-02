import { expect, test } from '@playwright/test'

import { addCourse, addSemester, courseWithTopics, inDays, pageIsSound, register } from './helpers'

test('a student enters marks, sees what the final needs, and gets a GPA', async ({ page }) => {
  await register(page)
  await addSemester(page)
  await addCourse(page, 'Database Systems', inDays(20))
  await page.getByRole('link', { name: 'Marks and grade' }).click()
  await expect(page.getByRole('heading', { name: 'Marks and grade' })).toBeVisible()

  // 4(3,1): the lab counts a quarter.
  await page.getByRole('button', { name: 'Change the marking scheme' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Lab credit hours').fill('1')
  await expect(dialog.getByLabel('The lab counts, %')).toHaveValue('25')
  await pageIsSound(page)
  await dialog.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('heading', { name: 'Lab counts 25%' })).toBeVisible()

  // Every mark but the final: 80% in all of them.
  for (const n of [1, 2, 3, 4])
    for (const name of ['Quizzes', 'Assignments', 'Lab assignments'])
      await page.getByLabel(`${name} ${n}, marks`, { exact: true }).fill('8')
  await page.getByLabel('Midterm exam, marks', { exact: true }).fill('20')
  await page.getByLabel('Lab midterm, marks', { exact: true }).fill('20')
  await page.getByLabel('Lab final, marks', { exact: true }).fill('40')
  await page.getByLabel('I want').selectOption('A')
  // 84.5 rounds to A. 50 of 62.5 marks are earned, so 34.5 of the 37.5 in the final are missing.
  await expect(page.getByText('92%', { exact: true }).first()).toBeVisible()
  await expect(page.getByText('which is 46 of 50 marks')).toBeVisible()
  await page.getByRole('button', { name: 'Save marks' }).click()
  await expect(page.getByRole('button', { name: 'Save marks' })).toBeHidden()

  // The trained model predicts the final, and the slider starts there.
  await expect(page.getByRole('heading', { name: 'Your final exam, predicted' })).toBeVisible()
  await expect(page.getByText('predicted from your marks by the exam model')).toBeVisible()
  const predicted = Number(await page.getByRole('slider', { name: /^Final exam/ }).inputValue())
  expect(predicted).toBeGreaterThan(50)
  expect(predicted).toBeLessThan(90)

  // The slider changes the grade, and the goal goes into the study plan.
  await page.getByRole('slider', { name: /^Final exam/ }).fill('0')
  await expect(page.getByText('The theory would be failed')).toBeVisible()
  await page.getByRole('button', { name: 'Back to the estimates' }).click()
  await page.getByRole('button', { name: 'Aim for 92% in my study plan' }).click()
  await expect(page.getByText('Your study plan aims for 92%.')).toBeVisible()
  await page.reload()
  await expect(page.getByLabel('I want')).toHaveValue('A')
  await expect(page.getByLabel('Quizzes 1, marks')).toHaveValue('8')
  await pageIsSound(page)
  await page.screenshot({ path: test.info().outputPath('marks.png'), fullPage: true })

  // The grades of the degree
  await page.getByRole('link', { name: 'Grades', exact: true }).click()
  await expect(page.getByText(/heading for 7\d(\.\d)? of 100/)).toBeVisible()
  await expect(page.getByLabel('Grade in Database Systems')).toHaveValue('')
  await page.getByRole('button', { name: 'Earlier semesters and goal' }).click()
  await dialog.getByRole('button', { name: 'Add a semester' }).click()
  await dialog.getByLabel('Credits').fill('16')
  await dialog.getByLabel('GPA', { exact: true }).fill('3')
  await dialog.getByLabel('CGPA I want').fill('3.5')
  await dialog.getByLabel('Credit hours of the degree').fill('40')
  await dialog.getByRole('button', { name: 'Save' }).click()
  // 50 marks are earned and the model expects a B+: (16 × 3 + 4 × 3.33) / 20, and (3.5 × 40 − 61.32) / 20 for the rest
  await expect(page.getByText('3.07', { exact: true })).toBeVisible()
  await expect(page.getByText('you need 3.94 on average in the 20 credit hours')).toBeVisible()
  await page.getByLabel('Grade in Database Systems').selectOption('B')
  await expect(page.getByText('3.00', { exact: true }).first()).toBeVisible()
  await pageIsSound(page)

  // Another university
  await page.getByRole('button', { name: 'Grading scale' }).click()
  await dialog.getByLabel('University').fill('Another University')
  await dialog.getByLabel('B starts at, %').fill('70')
  await pageIsSound(page)
  await dialog.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText('The scale is the one of Another University.')).toBeVisible()
})

test('a practice midterm looks like the real one', async ({ page }) => {
  test.setTimeout(120_000)
  await courseWithTopics(page)
  await page.getByRole('link', { name: 'Back to Software Quality' }).click()
  await page.getByRole('link', { name: 'Practice tests' }).click()
  // A course without a lab does not offer lab exams.
  await expect(page.getByRole('radio', { name: /^Final exam/ })).toBeVisible()
  await expect(page.getByRole('radio', { name: /^Lab final/ })).toBeHidden()
  await page.getByRole('radio', { name: /^Midterm exam/ }).check()
  await expect(page.getByText('10 multiple choice, 5 short answer')).toBeVisible()
  await page.getByLabel('Length').selectOption('45')
  await pageIsSound(page)
  await page.screenshot({ path: test.info().outputPath('new-paper.png'), fullPage: true })
  await page.getByRole('button', { name: 'Prepare midterm exam' }).click()
  await expect(page.getByRole('heading', { name: 'Midterm exam practice' })).toBeVisible()
  await page.getByRole('button', { name: 'Start' }).click({ timeout: 30_000 })
  await expect(page.getByRole('heading', { name: 'Section A: Multiple choice 5 marks' })).toBeVisible()
  await expect(page.getByRole('heading', { name: /^Section C: Long answer/ })).toBeVisible()
  await pageIsSound(page)
  await page.getByRole('textbox').first().fill('One part alone')
  await page.getByRole('button', { name: 'Hand in' }).first().click()
  await page.getByRole('dialog').getByRole('button', { name: 'Hand in' }).click()
  await page.getByRole('link', { name: 'See what this would do to your grade' }).click({ timeout: 30_000 })
  await expect(page.getByText('Now from your last practice of it')).toBeVisible()
})
