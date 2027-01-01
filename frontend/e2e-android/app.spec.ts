import { execFileSync } from 'node:child_process'
import { mkdirSync, readFileSync } from 'node:fs'

import { _android, type AndroidDevice, expect, type Page, test } from '@playwright/test'

import { addCourse, addSemester, inDays, PASSWORD } from '../e2e/helpers'

const APP = 'com.studentease.examready'
const SERVER = process.env.SERVER ?? '10.0.2.2'
const SHOTS = 'test-results/screens'
const WAIT = { timeout: 60_000 }
// For a click that puts another Android app in front. Our page then pauses, so waiting for it can hang.
const AWAY = { noWaitAfter: true }

let device: AndroidDevice
const id = (name: string) => ({ res: `${APP}:id/${name}` })
const adb = (...args: string[]) => execFileSync('adb', args, { maxBuffer: 1e8 })
// Playwright itself waits for ever here, and then nobody knows which command hung.
const shell = async (command: string) => {
  const late = new Promise<never>((_, reject) => {
    setTimeout(() => reject(new Error(`No answer from the phone after 60 s: ${command}`)), 60_000).unref()
  })
  const answer = device.shell(command)
  answer.catch(() => {})
  return (await Promise.race([answer, late])).toString()
}
const compose = (...args: string[]) => execFileSync('docker', ['compose', ...args], { cwd: '..' })
const shot = async (name: string) => {
  await new Promise((done) => setTimeout(done, 1500))
  await device.screenshot({ path: `${SHOTS}/${name}.png` })
}

/** As a person does it: leaves the app, ends it and opens it again. */
async function start() {
  await shell('input keyevent HOME')
  await new Promise((done) => setTimeout(done, 1500))
  await shell(`am force-stop ${APP}`)
  await shell(`am start -W -n ${APP}/.MainActivity`)
}

async function openPage(): Promise<Page> {
  return (await device.webView({ pkg: APP }, WAIT)).page()
}

test.beforeAll(async () => {
  mkdirSync(SHOTS, { recursive: true })
  ;[device] = await _android.devices()
  device.setDefaultTimeout(45_000)
})
test.afterEach(async () => {
  if (test.info().status !== 'passed') await device.screenshot({ path: `${SHOTS}/failed.png` }).catch(() => {})
})

test('a student uses ExamReady on a phone', async () => {
  await test.step('wrong addresses are explained', async () => {
    await start()
    await shot('1-connect')
    await device.fill(id('address'), '192.168.1')
    await device.tap(id('go'))
    await device.wait({ text: /^This is not an address.*/ })
    await device.fill(id('address'), 'http://example.com')
    await device.tap(id('go'))
    await device.wait({ text: /.*must use https.*/ })
    await device.fill(id('address'), `${SERVER.split(':')[0]}:9`)
    await device.tap(id('go'))
    await device.wait({ text: /^Nothing answers.*/ })
    await shot('2-nothing-answers')
  })

  let page: Page
  await test.step('sign up, and read the terms on the way', async () => {
    await device.fill(id('address'), SERVER)
    await device.tap(id('go'))
    page = await openPage()
    await shot('3-welcome')
    await page.getByRole('link', { name: 'Create an account' }).click()
    await page.getByLabel('Full name').fill('Sample Student')
    await page.getByLabel('Email').fill(`${crypto.randomUUID()}@example.com`)
    await page.getByLabel('Password').fill(PASSWORD)
    await page.getByLabel('I am 18 or older').check()
    await page.getByLabel(/I accept the/).check()
    await page.getByRole('link', { name: 'terms of use' }).click()
    await device.wait(id('close'))
    await shot('4-terms')
    await shell('input keyevent BACK')
    await shot('5-form-kept')
    await expect(page.getByLabel('Full name')).toHaveValue('Sample Student')
    await page.getByRole('button', { name: 'Create account' }).click()
    await expect(page.getByRole('heading', { name: 'No upcoming exams' })).toBeVisible()
  })

  await test.step('upload a PDF with the file picker of the phone', async () => {
    await addSemester(page)
    await addCourse(page, 'Software Quality', inDays(20))
    await expect(page.getByRole('button', { name: 'Choose folder' })).toHaveCount(0)
    await page.getByRole('button', { name: 'Choose files' }).click(AWAY)
    await device.wait({ text: 'Lecture 1.pdf' })
    await shot('6-pick-a-file')
    await device.tap({ text: 'Lecture 1.pdf' })
    await page.getByRole('button', { name: 'Upload', exact: true }).click()
    await expect(page.getByRole('link', { name: 'Lecture 1.pdf' })).toBeVisible(WAIT)
    await shot('7-course')
    await page.getByRole('searchbox').fill('checking that old features still work')
    await page.getByRole('button', { name: 'Search' }).click()
    await page.getByRole('link', { name: 'Lecture 1.pdf, Page 2' }).first().click()
    await expect(page.getByRole('heading', { name: 'Regression testing' })).toBeVisible()
    await shot('8-document')
  })

  await test.step('open the original, twice', async () => {
    const original = readFileSync('/tmp/sample/Lecture 1.pdf')
    await shell('rm -f /sdcard/Download/*.pdf')
    for (const count of ['1', '2']) {
      await page.getByRole('button', { name: 'Open original' }).click(AWAY)
      await expect.poll(async () => (await shell('ls /sdcard/Download/*.pdf | wc -l')).trim(), WAIT).toBe(count)
      await new Promise((done) => setTimeout(done, 4000))
      // Whatever app showed the file, go back to ours.
      await shell(`am start -W -n ${APP}/.MainActivity`)
    }
    expect(adb('exec-out', 'cat "/sdcard/Download/Lecture 1.pdf"').equals(original)).toBe(true)
  })

  await test.step('print', async () => {
    await page.evaluate(() => window.print())
    await expect.poll(() => shell('dumpsys activity activities | grep -m1 ResumedActivity'), WAIT).toMatch(/print/i)
    await shot('9-print')
    await shell('input keyevent BACK')
  })

  await test.step('download my data', async () => {
    await page.getByRole('link', { name: 'Profile' }).click()
    await page.getByRole('button', { name: 'Download my data' }).click(AWAY)
    await device.tap({ text: /^(Save|SAVE)$/ })
    const size = async () => Number((await shell('stat -c %s /sdcard/Download/examready-export.zip')).trim())
    await expect.poll(size, WAIT).toBeGreaterThan(1000)
    await new Promise((done) => setTimeout(done, 2000))
    adb('pull', '/sdcard/Download/examready-export.zip', '/tmp/export.zip')
    expect(execFileSync('unzip', ['-t', '/tmp/export.zip']).toString()).toContain('No errors')
  })

  await test.step('stay signed in after the app was closed', async () => {
    await start()
    page = await openPage()
    await expect(page.getByRole('link', { name: 'Semesters', exact: true })).toBeVisible()
    await shot('10-dashboard')
  })

  await test.step('say that the server is off, and come back', async () => {
    compose('stop', 'web')
    await start()
    await device.wait({ text: /^Nothing answers.*/ })
    compose('start', 'web')
    await expect
      .poll(() => fetch('http://localhost:8080/api/v1/health').then((r) => r.ok, () => false), WAIT)
      .toBe(true)
    await device.tap(id('go'))
    page = await openPage()
    await expect(page.getByRole('link', { name: 'Semesters', exact: true })).toBeVisible()
  })
})
