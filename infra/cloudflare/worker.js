// Runs at Cloudflare under the fixed address and passes each request through the tunnel to the
// computer with ExamReady. setup.mjs puts it there.
const OFF = 'ExamReady is switched off at the moment. Try again later.'

export default {
  async fetch(request, env) {
    const url = new URL(request.url)
    const headers = new Headers(request.headers)
    // The limits for logins and new accounts count each visitor by this. What they sent is replaced.
    headers.set('X-Forwarded-For', request.headers.get('CF-Connecting-IP') ?? '')
    url.protocol = 'http:'
    try {
      const { method, body } = request
      return await env.APP.fetch(new Request(url, { method, headers, body, redirect: 'manual' }))
    } catch (problem) {
      console.error(problem)
      if (url.pathname.startsWith('/api/')) {
        return Response.json(
          { error: { code: 'unavailable', message: OFF, fields: null, request_id: '' } },
          { status: 503 },
        )
      }
      return new Response(
        `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>ExamReady</title><body style="font:18px system-ui;margin:20vh auto;max-width:28rem;padding:0 1rem;color:#17324d">
<h1>ExamReady</h1><p>${OFF}</p></body></html>`,
        { status: 503, headers: { 'Content-Type': 'text/html; charset=utf-8', 'Retry-After': '300' } },
      )
    }
  },
}
