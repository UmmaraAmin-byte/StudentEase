// A stand-in for Safepay's sandbox. It follows the addresses and answers of Safepay's own library,
// github.com/getsafepay/safepay-python, so the browser tests can pay without an account.
import { createServer } from 'node:http'

const payments = new Map()

const page = (title, body) =>
  `<!doctype html><html lang="en"><title>${title}</title><main><h1>${title}</h1>${body}</main></html>`

createServer((request, response) => {
  const url = new URL(request.url, 'http://127.0.0.1:4181')
  const reply = (status, body, type = 'application/json') => {
    response.writeHead(status, { 'content-type': type })
    response.end(type === 'application/json' ? JSON.stringify(body) : body)
  }
  let text = ''
  request.on('data', (part) => (text += part))
  request.on('end', () => {
    const secret = request.headers['x-sfpy-merchant-secret']
    if (request.method === 'POST' && url.pathname === '/order/payments/v3/') {
      if (!secret) return reply(401, {})
      const { amount, currency } = JSON.parse(text)
      const token = `track_${crypto.randomUUID()}`
      payments.set(token, { amount, currency, state: 'TRACKER_STARTED' })
      return reply(201, { data: { tracker: { token, state: 'TRACKER_STARTED' } } })
    }
    if (request.method === 'POST' && url.pathname === '/client/passport/v1/token')
      return secret ? reply(201, { data: 'a-short-lived-token' }) : reply(401, {})
    if (url.pathname.startsWith('/reporter/api/v1/payments/')) {
      const payment = payments.get(url.pathname.split('/').at(-1))
      return payment ? reply(200, { data: { tracker: { state: payment.state } } }) : reply(404, {})
    }
    if (url.pathname === '/embedded/') {
      const tracker = url.searchParams.get('tracker')
      const payment = payments.get(tracker)
      if (!payment || !url.searchParams.get('tbt')) return reply(404, page('Not found', ''), 'text/html')
      const amount = `${payment.currency} ${(payment.amount / 100).toFixed(2)}`
      const cancel = url.searchParams.get('cancel_url').replaceAll('&', '&amp;')
      if (request.method === 'GET')
        return reply(200, page('Safepay stand-in', `<p>${amount}</p><form method="post"><button>Pay</button></form><a href="${cancel}">Cancel</a>`), 'text/html')
      payment.state = 'TRACKER_ENDED'
      const back = new URL(url.searchParams.get('redirect_url'))
      back.searchParams.set('tracker', tracker)
      response.writeHead(303, { location: back.href })
      return response.end()
    }
    reply(url.pathname === '/' ? 200 : 404, {})
  })
}).listen(4181, '127.0.0.1')
