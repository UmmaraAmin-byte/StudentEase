import { expect, test } from 'vitest'

import { due } from './names'
import { bits, numbersIn, pieces } from './text'

test('reads lists, tables and code', () => {
  expect(pieces('One\n\n- a\n- b\n1. c\n| x | y\\|z |\n|---|---|\n| 1 | 2 |\n```py\na[1]\n\nb\n```\n## Two')).toEqual([
    { kind: 'text', text: 'One' },
    { kind: 'list', items: [{ mark: '•', text: 'a' }, { mark: '•', text: 'b' }, { mark: '1.', text: 'c' }] },
    { kind: 'table', rows: [['x', 'y|z'], ['1', '2']] },
    { kind: 'code', text: 'a[1]\n\nb' },
    { kind: 'heading', text: 'Two' },
  ])
})

test('tells source numbers from other brackets', () => {
  expect(bits('It **is** so [2]. [Add: your output] `x[1]` a[3]')).toEqual([
    { kind: 'text', text: 'It ' },
    { kind: 'bold', text: 'is' },
    { kind: 'text', text: ' so ' },
    { kind: 'source', number: 2 },
    { kind: 'text', text: '. ' },
    { kind: 'open', text: 'your output' },
    { kind: 'text', text: ' ' },
    { kind: 'code', text: 'x[1]' },
    { kind: 'text', text: ' a[3]' },
  ])
  expect(numbersIn('B [2] [1]\n- again [2]\n```\n[9]\n```')).toEqual([2, 1])
})

test('says when an assignment is due', () => {
  expect([-2, -1, 0, 1, 5].map(due)).toEqual(['2 days late', '1 day late', 'Due today', 'Due tomorrow', 'Due in 5 days'])
})
