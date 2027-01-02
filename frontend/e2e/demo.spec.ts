import { AxeBuilder } from '@axe-core/playwright'
import { expect, type Page, test } from '@playwright/test'

// These tests need the sample data: `python -m app.demo reset` in the backend, and a few of the
// sample students: `python -m app.demo.students load --count 30`.
test.describe.configure({ mode: 'parallel' })

type Row = Record<string, string>

/** Log in to the sample account, and return a function that reads from its API. */
async function enter(page: Page) {
  await page.goto('/login')
  await page.getByLabel('Email').fill('demo@example.com')
  await page.getByLabel('Password').fill('ExamReady-Demo-2027')
  const answer = page.waitForResponse('**/auth/login')
  await page.getByRole('button', { name: 'Log in' }).click()
  const { access_token } = await (await answer).json()
  await page.waitForURL('**/dashboard')
  return async (path: string): Promise<Row[]> => {
    const response = await page.request.get(`/api/v1/${path}`, {
      headers: { Authorization: `Bearer ${access_token}` },
    })
    expect(response.ok(), path).toBe(true)
    const body = await response.json()
    return body.items ?? body
  }
}

async function everyPage(get: (path: string) => Promise<Row[]>) {
  const pages = ['dashboard', 'semesters', 'grades', 'notifications', 'history', 'profile', 'model', 'samples', 'pass', 'terms', 'privacy', 'nowhere']
  for (const course of await get('courses')) {
    const here = `courses/${course.id}`
    pages.push(here, ...['topics', 'progress', 'plan', 'tests', 'assistant', 'marks'].map((p) => `${here}/${p}`))
    pages.push(`${here}/assignments`)
    for (const made of await get(`${here}/assignments`)) pages.push(`${here}/assignments/${made.id}`)
    if (course.code !== 'SE-412') continue
    pages.push(`${here}/templates/${(await get('assignment-templates'))[0].id}`)
    pages.push(...['agents', 'review', 'mistakes', 'sheet'].map((p) => `${here}/${p}`))
    const materials = await get(`${here}/materials`)
    const tests = await get(`${here}/assessments`)
    pages.push(`${here}/materials/${materials[0].id}`)
    pages.push(...['finished', 'ready'].map((s) => `${here}/tests/${tests.find((t) => t.stage === s)!.id}`))
  }
  return pages
}

const SIZES = {
  'small phone': [320, 568],
  phone: [360, 740],
  'phone on its side': [740, 360],
  tablet: [768, 1024],
  'tablet on its side': [1024, 768],
  laptop: [1280, 720],
  'large screen': [1920, 1080],
}

for (const [name, [width, height]] of Object.entries(SIZES)) {
  test(`every page fits a ${name}, ${width} pixels wide`, async ({ page }) => {
    test.setTimeout(150_000)
    const errors: string[] = []
    await page.setViewportSize({ width, height })
    const get = await enter(page)
    page.on('pageerror', (e) => errors.push(e.message))
    page.on('response', (r) => r.status() >= 400 && errors.push(`${r.status()} ${r.url()}`))
    const problems: unknown[] = []
    const pages = await everyPage(get)
    expect(pages.length).toBeGreaterThan(25)
    for (const path of pages) {
      await page.goto(`/${path}`)
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
      await page.waitForLoadState('networkidle')
      const wider = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
      if (wider > 0) problems.push([path, `${wider} px too wide`])
      if (await page.getByRole('alert').count()) problems.push([path, await page.getByRole('alert').innerText()])
      // The same rules at every size would find the same things, so one phone and one computer are enough.
      if (width !== 360 && width !== 1280) continue
      const { violations } = await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
        .analyze()
      for (const v of violations) problems.push([path, v.id, v.nodes.map((n) => n.target.join(' '))])
    }
    expect(problems).toEqual([])
    expect(errors).toEqual([])
  })
}

test('the steps of the demonstration work without an AI', async ({ page }) => {
  test.setTimeout(90_000)
  const get = await enter(page)
  const courses = await get('courses')
  const id = (code: string) => courses.find((c) => c.code === code)!.id

  // The first plan waits for approval.
  await page.goto(`/courses/${id('CS-322')}/plan`)
  await page.getByRole('button', { name: 'Approve and start' }).click()
  await expect(page.getByRole('button', { name: 'Approve and start' })).toBeHidden()
  // Its first day depends on how much time the other courses need.
  await expect(page.getByRole('heading', { name: /^Your plan until/ })).toBeVisible()

  // The topic map
  await page.goto(`/courses/${id('SE-412')}/topics`)
  await expect(page.getByText('Integration testing').first()).toBeVisible()

  // The prepared quiz, with marks and reasons at once.
  const tests = await get(`courses/${id('SE-412')}/assessments`)
  const ready = (mode: string) => tests.find((t) => t.mode === mode && t.stage === 'ready')!.id
  await page.goto(`/courses/${id('SE-412')}/tests/${ready('quiz')}`)
  await page.getByRole('button', { name: 'Start' }).click()
  for (let left = true; left; ) {
    await page.getByRole('button', { name: 'I don’t know' }).click()
    const next = page.getByRole('button', { name: /^(Next question|See result)$/ })
    left = (await next.innerText()) === 'Next question'
    await next.click()
  }
  await expect(page.getByText(/^0 of \d+ marks$/)).toBeVisible()

  // The prepared mock exam keeps its answers, and its result comes without an AI.
  await page.goto(`/courses/${id('SE-412')}/tests/${ready('mock')}`)
  await page.getByRole('button', { name: 'Start' }).click()
  await expect(page.getByRole('timer')).toBeVisible()
  await page.getByRole('radio').first().check()
  await expect(page.getByText('All answers saved')).toBeVisible()
  await page.reload()
  await expect(page.getByRole('radio').first()).toBeChecked()
})

test('a sample student can be found, opened and left again', async ({ page }) => {
  await enter(page)
  await page.getByRole('link', { name: 'Students' }).click()
  await page.getByLabel('Order').selectOption('best_cgpa')
  const list = page.getByRole('region', { name: 'All students' })
  await page.getByLabel('Semester', { exact: true }).selectOption('4')
  const row = list.getByRole('listitem').filter({ hasText: 'semester 4' }).first()
  await expect(row).toBeVisible()
  const name = (await row.getByRole('button').getAttribute('aria-label'))!.replace('Open ', '')
  await page.getByLabel('Name or number').fill(name)
  await page.getByRole('button', { name: 'Search' }).click()
  await expect(list.getByText('1 found')).toBeVisible()

  await page.getByRole('button', { name: `Open ${name}` }).click()
  await page.waitForURL('**/dashboard')
  await expect(page.getByText(`Hello, ${name}`)).toBeVisible()
  await expect(page.getByText('You are looking at an invented student.')).toBeVisible()
  await page.getByRole('link', { name: 'Grades' }).click()
  await expect(page.getByRole('region', { name: 'Your CGPA' })).toBeVisible()

  await page.getByRole('link', { name: 'All sample students' }).click()
  await page.getByRole('button', { name: 'Back to Ayesha Demo' }).click()
  await expect(page.getByText('Hello, Ayesha Demo')).toBeVisible()
  await expect(page.getByText('You are looking at an invented student.')).toBeHidden()
})

test('the web app opens by itself when a restarted server is ready', async ({ page }) => {
  let down = true
  await page.route('**/api/v1/auth/refresh', (route) => (down ? route.fulfill({ status: 502 }) : route.fallback()))
  await page.goto('/')
  await expect(page.getByText('It may still be starting.')).toBeVisible()
  down = false
  await expect(page.getByRole('link', { name: 'Create an account' }).first()).toBeVisible({ timeout: 8_000 })
})
