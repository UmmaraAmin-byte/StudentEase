import { execFileSync } from 'node:child_process'

import { expect, test } from '@playwright/test'

import { pageIsSound, PASSWORD, register } from './helpers'

/** What the operator types on the server. */
function operator(command: string, email: string) {
  return execFileSync('.venv/bin/python', ['-m', 'app.admin', command, email], { cwd: '../backend' })
    .toString()
    .trim()
}

test('a visitor reads the price, the terms and the privacy notice', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByText('Free for 7 days, without a card. Then Rs 500 for 30 days')).toBeVisible()
  await pageIsSound(page)
  for (const name of ['Terms of use', 'Privacy notice']) {
    await page.getByRole('link', { name }).click()
    await expect(page.getByRole('heading', { level: 1, name })).toBeVisible()
    await expect(page.getByText('From 1 January 2027')).toBeVisible()
    await pageIsSound(page)
  }
  await page.goto('/register')
  await page.getByLabel('Full name').fill('Too Quick')
  await page.getByLabel('Email').fill('quick@example.com')
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByLabel('I am 18 or older')).toBeFocused() // nothing was sent
  await pageIsSound(page)
})

test('a forgotten password is replaced with a link that works once', async ({ page }) => {
  const email = await register(page)
  await page.getByRole('button', { name: 'Log out' }).click()
  await page.goto('/login')
  await page.getByRole('link', { name: 'Forgotten password?' }).click()
  await expect(page.getByText('This server cannot send email')).toBeVisible()
  await pageIsSound(page)

  const link = new URL(operator('reset-link', email))
  await page.goto(link.pathname + link.hash)
  await expect(page).toHaveURL(/\/reset$/) // the token is gone from the address
  await pageIsSound(page)
  await page.getByLabel('New password').fill('a completely new one')
  await page.getByRole('button', { name: 'Change password' }).click()
  await expect(page.getByText('Your new password works now.')).toBeVisible()
  await page.getByRole('link', { name: 'Log in' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill('a completely new one')
  await page.getByRole('button', { name: 'Log in' }).click()
  await expect(page.getByRole('heading', { name: 'No upcoming exams' })).toBeVisible()

  await page.goto('/')
  await page.goto(link.pathname + link.hash)
  await page.getByLabel('New password').fill('a completely new one')
  await page.getByRole('button', { name: 'Change password' }).click()
  await expect(page.getByText('This link is no longer valid')).toBeVisible()
})

test('the operator adds paid days and closes an account', async ({ page, browser }) => {
  const second = await browser.newContext()
  const other = await second.newPage()
  const student = await register(other)
  await expect(other.getByText('7 days of access left.')).toBeVisible()
  await other.getByRole('link', { name: 'See the pass' }).click()
  await expect(other.getByText('To buy a pass, write to')).toBeVisible()
  await pageIsSound(other)

  const boss = await register(page)
  await page.goto('/admin')
  await expect(page).toHaveURL(/dashboard/) // not for everyone
  operator('make-admin', boss)
  await page.reload()
  await page.getByRole('link', { name: 'Admin' }).click()
  await expect(page.getByText('There is no backup yet.')).toBeVisible()
  await pageIsSound(page)
  await page.getByLabel('Name or email').fill(student)
  await page.getByRole('button', { name: 'Search' }).click()
  await expect(page.getByText('1 found')).toBeVisible()
  await page.getByRole('button', { name: `Add days for ${student}` }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Add' }).click()
  await expect(page.getByRole('dialog')).toBeHidden()

  await other.reload()
  await expect(other.getByText(/Open until/)).toBeVisible()
  await expect(other.getByText('days of access left')).toBeHidden()

  await page.getByRole('button', { name: `Close: ${student}` }).click()
  await expect(page.getByRole('button', { name: `Open again: ${student}` })).toBeVisible()
  await other.reload()
  await expect(other.getByRole('button', { name: 'Log in' })).toBeVisible()
  await other.getByLabel('Email').fill(student)
  await other.getByLabel('Password').fill(PASSWORD)
  await other.getByRole('button', { name: 'Log in' }).click()
  await expect(other.getByText('This account was closed.')).toBeVisible()
  await second.close()
})
