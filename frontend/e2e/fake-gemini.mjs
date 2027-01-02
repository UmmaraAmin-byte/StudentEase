// A stand-in for Google's service. It gives fixed kinds of answers about the text it receives,
// so the browser tests check the app and not the quality of an AI model.
import { createServer } from 'node:http'

const names = ['Unit testing', 'Integration testing', 'Regression testing']

const points = { short: 2, scenario: 4, programming: 4, long: 6, project: 10 }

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
  const quoted = (p) => p.trim().split('\n').at(-1)
  if (rule.startsWith('You help a student')) {
    const question = text.match(/<question>([\s\S]*)<\/question>/)[1]
    const known = passages.find(([, , p]) => names.some((n) => question.includes(n) && p.includes(`${n} checks`)))
    if (!known) return { answered: false, paragraphs: [], general: null }
    const cite = { passage: +known[1], quote: quoted(known[2]) }
    return {
      answered: true,
      paragraphs: [{ text: 'It is explained in your lecture.', citations: [cite] }],
      general: 'For example, testing one function of a calculator.',
    }
  }
  if (rule.startsWith('Split a teacher')) {
    const asked = [...text.matchAll(/^(Question \d+)[.:] (.*?) \((\d+) marks\)$/gm)]
    return { title: 'Kinds of tests', parts: asked.map(([, label, question, marks]) => ({ label, question, marks: +marks })) }
  }
  if (rule.startsWith('Write a first draft') || rule.startsWith("Write a student's answer")) {
    const again = rule.startsWith("Write a student's answer")
    const known = passages.find(([, , p]) => p.includes(`${names[0]} checks`))
    const answer = {
      pieces: [
        { text: again ? 'A shorter answer.' : 'A unit test looks at one part only.', citations: known ? [{ passage: +known[1], quote: 'Unit testing checks one part alone.' }] : [] },
        ...(again ? [] : [{ text: 'A calculator is a good example.', citations: [] }, { text: '```\nassert add(1, 2) == 3\n```', citations: [] }]),
      ],
      add_yourself: again ? [] : ['a screenshot of your test run'],
    }
    if (again) return answer
    const viva = [{ question: 'Why one part alone?', answer: 'Then a failure shows where the fault is.' }]
    return { parts: [...text.matchAll(/<part id="(\d+)"/g)].map(([, id]) => ({ part: +id, ...answer, viva })) }
  }
  if (rule.startsWith('Write exam questions')) {
    const orders = [...text.matchAll(/<order id="(\d+)" type="(\w+)" level="(\w+)">(.*?)<\/order>/g)]
    return {
      questions: orders.map(([, id, type, level, topic]) => {
        const [, passage, content] = passages.find(([, , p]) => p.includes(`${topic} checks`)) ?? passages[0]
        return {
          order: +id,
          question: `Sample ${level} question ${Math.random().toString(36).slice(2, 7)} about ${topic}${type === 'project' ? ' 1. Design it. 2. Write it. 3. Fill it. 4. Test it.' : ''}`,
          options:
            type === 'mcq'
              ? ['The right one', 'Wrong one', 'Another wrong one', 'A third wrong one'].map((t, i) => ({
                  text: t,
                  correct: i === 0,
                  misconception: i ? 'Mixes up a part and the whole' : '',
                }))
              : [],
          is_true: type === 'true_false' ? true : null,
          accepted: [],
          marking_points: Array.from({ length: points[type] ?? 0 }, (_, i) => ['Says what is tested', 'Says when'][i] ?? `Point ${i + 1}`),
          explanation: 'Because the lecture says so.',
          passage: +passage,
          quote: quoted(content),
        }
      }),
    }
  }
  if (rule.startsWith('You mark')) {
    const answers = [...text.matchAll(/<answer id="(\d+)">([\s\S]*?)<\/answer>/g)]
    const again = text.includes('<reason>')
    return {
      marks: answers.map(([, id, body]) => {
        const words = body.match(/<student_answer>([\s\S]*?)<\/student_answer>/)[1]
        const points = [...body.matchAll(/<point id="(\d+)">/g)].map(([, n]) => +n)
        return {
          answer: +id,
          points: points.map((n) => ({ point: n, marks: n === 1 || again ? 1 : 0, evidence: n === 1 || again ? words : '' })),
          feedback: 'You said what is tested. Add when it is done.',
          misconception: null,
          misconception_evidence: null,
          confidence: 'medium',
        }
      }),
    }
  }
  // The agents: read the results, make or update the plan, and stop.
  const log = text.match(/<log>([\s\S]*)<\/log>/)?.[1] ?? ''
  const planned = /(create|update)_study_plan/.test(log)
  if (rule.startsWith('You lead')) {
    const next = planned ? 'finish' : log.includes('get_student_performance') ? 'learning_strategy' : 'performance_intelligence'
    return { reason: 'It is the next step', next, task: 'Do your part', question: '' }
  }
  if (rule.startsWith('You are the')) {
    const plan = /Active study plan: none/.test(text) ? 'create_study_plan' : 'update_study_plan'
    const tool = rule.includes('learning strategy') ? plan : 'get_student_performance'
    const reason = tool === plan ? 'The exam is near' : 'Your results show where to start'
    return {
      requests: [
        { tool, reason, topics: [], query: null, answer: null, test_kind: null, count: null, topic_advice: [] },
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
