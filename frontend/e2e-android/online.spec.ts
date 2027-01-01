import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'

import { _android, type AndroidDevice, expect, type Page, test } from '@playwright/test'

import { addCourse, addSemester, inDays, PASSWORD } from '../e2e/helpers'

// Against the real server on the internet, so only when asked. Everything it makes, it deletes.
const ONLINE = process.env.ONLINE
test.skip(!ONLINE, 'ONLINE has no address')

const APP = 'com.studentease.examready'
const WAIT = { timeout: 120_000 }
const id = (name: string) => ({ res: `${APP}:id/${name}` })

test('a student uses ExamReady on the internet', async () => {
  const [device] = (await _android.devices()) as [AndroidDevice]
  device.setDefaultTimeout(60_000)
  const shell = async (command: string) => (await device.shell(command)).toString()
  const openPage = async (): Promise<Page> => {
    const page = await (await device.webView({ pkg: APP }, WAIT)).page()
    // While the server sleeps, the app shows another page first.
    await page.waitForURL(/\/app\//, WAIT)
    return page
  }

  await shell(`am start -W -n ${APP}/.MainActivity`)
  await device.fill(id('address'), ONLINE!)
  await device.tap(id('go'))
  let page = await openPage()
  await page.getByRole('link', { name: 'Create an account' }).click()
  await page.getByLabel('Full name').fill('Sample Student')
  await page.getByLabel('Email').fill(`${crypto.randomUUID()}@example.com`)
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByLabel('I am 18 or older').check()
  await page.getByLabel(/I accept the/).check()
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('heading', { name: 'No upcoming exams' })).toBeVisible(WAIT)

  try {
    await test.step('upload a PDF and open the original', async () => {
      await addSemester(page)
      await addCourse(page, 'Software Quality', inDays(20))
      await page.getByRole('button', { name: 'Choose files' }).click({ noWaitAfter: true })
      await device.tap({ text: 'Lecture 1.pdf' })
      await page.getByRole('button', { name: 'Upload', exact: true }).click()
      await page.getByRole('link', { name: 'Lecture 1.pdf' }).click(WAIT)
      // These appear when the document was read.
      await expect(page.getByRole('navigation', { name: 'Pages' })).toBeVisible({ timeout: 180_000 })
      await shell('rm -f /sdcard/Download/*.pdf')
      await page.getByRole('button', { name: 'Open original' }).click({ noWaitAfter: true })
      const files = async () => (await shell('ls /sdcard/Download/ | cat')).trim()
      await expect.poll(files, WAIT).toBe('Lecture 1.pdf')
      await new Promise((done) => setTimeout(done, 4000))
      const saved = execFileSync('adb', ['exec-out', 'cat "/sdcard/Download/Lecture 1.pdf"'], { maxBuffer: 1e8 })
      expect(saved.equals(readFileSync('/tmp/sample/Lecture 1.pdf'))).toBe(true)
    })
    await test.step('stay signed in after the app was closed', async () => {
      await shell('input keyevent HOME')
      await new Promise((done) => setTimeout(done, 4000))
      await shell(`am force-stop ${APP}`)
      await shell(`am start -W -n ${APP}/.MainActivity`)
      page = await openPage()
      await expect(page.getByRole('link', { name: 'Semesters', exact: true })).toBeVisible(WAIT)
    })
  } finally {
    await shell(`am start -W -n ${APP}/.MainActivity`)
    page = await openPage()
    await page.getByRole('link', { name: 'Profile' }).click()
    await page.getByRole('button', { name: 'Delete my account' }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByLabel('Your password').fill(PASSWORD)
    await dialog.getByRole('button', { name: 'Delete everything' }).click()
    await expect(page).toHaveURL(/\/login$/, WAIT)
  }
})
