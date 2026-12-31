import { expect, test } from 'vitest'

import { formatSize, parsePage, sizeProblem } from './files'

test('page text becomes headings, tables and paragraphs', () => {
  const text = '## Coverage\n\nFirst line\nsecond line\n\n| A | B |\n| --- | --- |\n| 1 | x\\|y |\n|  | z |'
  expect(parsePage(text)).toEqual([
    { kind: 'heading', text: 'Coverage' },
    { kind: 'text', text: 'First line\nsecond line' },
    { kind: 'table', rows: [['A', 'B'], ['1', 'x|y'], ['', 'z']] },
  ])
})

test('sizes and limits are explained', () => {
  expect(formatSize(10)).toBe('1 KB')
  expect(formatSize(5.25 * 1024 * 1024)).toBe('5.3 MB')
  const file = new File(['x'], 'a.txt')
  expect(sizeProblem([{ file, path: 'a.txt' }])).toBeNull()
  expect(sizeProblem(Array(501).fill({ file, path: 'a.txt' }))).toMatch('500 files')
})
