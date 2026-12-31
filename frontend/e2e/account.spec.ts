import { expect, test } from '@playwright/test'

import { addSemester, noSidewaysScroll, PASSWORD, register } from './helpers'

test('a student takes their data away and deletes the account', async ({ page }) => {
  const email = await register(page)
  await addSemester(page)
  await page.getByRole('link', { name: 'Profile' }).click()
  await noSidewaysScroll(page)
  const waiting = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Download my data' }).click()
  expect((await waiting).suggestedFilename()).toBe('examready-export.zip')

  await page.getByRole('button', { name: 'Delete my account' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Your password').fill('something else')
  await dialog.getByRole('button', { name: 'Delete everything' }).click()
  await expect(dialog.getByText('This password is not correct')).toBeVisible()
  await dialog.getByLabel('Your password').fill(PASSWORD)
  await dialog.getByRole('button', { name: 'Delete everything' }).click()
  await expect(page).toHaveURL(/\/login$/)
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: 'Log in' }).click()
  await expect(page.getByText('Email or password is incorrect')).toBeVisible()
})
