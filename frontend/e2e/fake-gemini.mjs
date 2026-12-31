// A stand-in for Google's service. It gives fixed kinds of answers about the text it receives,
// so the browser tests check the app and not the quality of an AI model.
import { createServer } from 'node:http'

const names = ['Unit testing', 'Integration testing', 'Regression testing']

function answer(rule, text) {
  const passages = [...text.matchAll(/<passage id="(\d+)">\n([\s\S]*?)\n<\/passage>/g)]
  const topics = [...text.matchAll(/<topic id="(\d+)">(.*?)<\/topic>/g)].map(([, id, name]) => [+id, name])
  const at = (words) => +(passages.find(([, , p]) => p.includes(words))?.[1] ?? 1)
  if (rule.startsWith('List the examinable'))
    return {
      topics: names.map((name) => ({ name, part_of: null, weight_percent: null, passage: at(name), quote: name })),
    }
  if (rule.startsWith('Find which passages'))
    return {
      sources: topics.flatMap(([topic, name]) =>
        passages.flatMap(([, id, p]) => {
          const quote = p.match(new RegExp(`${name} (checks|repeats)[^.]*\\.`))?.[0]
          return quote ? [{ topic, passage: +id, concept: 'What it is', quote }] : []
        }),
      ),
      conflicts: [],
    }
  if (rule.startsWith('Decide which topics')) {
    const id = (name) => topics.find(([, n]) => n === name)?.[0] ?? 0
    return {
      links: [
        { learn_first: id(names[0]), then: id(names[1]), reason: 'Parts come before the whole', quote: null, passage: null },
        { learn_first: id(names[1]), then: id(names[2]), reason: 'It repeats these tests', quote: null, passage: null },
      ],
    }
  }
  return { lines: [] }
}

createServer(async (request, response) => {
  let body = ''
  for await (const part of request) body += part
  if (request.method !== 'POST') return response.end('ready')
  const { systemInstruction, contents } = JSON.parse(body)
  const result = answer(systemInstruction.parts[0].text, contents[0].parts[0].text ?? '')
  response.setHeader('Content-Type', 'application/json')
  response.end(JSON.stringify({ candidates: [{ content: { parts: [{ text: JSON.stringify(result) }] } }] }))
}).listen(4180, '127.0.0.1')
