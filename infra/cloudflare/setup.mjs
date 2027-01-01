// Once for each computer: makes the tunnel and the fixed address in a free Cloudflare account, and
// stores TUNNEL_TOKEN and ONLINE_HOST in .env. It needs no domain. online.ps1 starts it in Docker.
// Safe to run again: it uses what is there already.
import { execFileSync } from 'node:child_process'
import { cpSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { randomInt } from 'node:crypto'

const NAME = 'examready'
const ENV_FILE = process.env.ENV_FILE ?? '/env'
const API = process.env.CLOUDFLARE_API_BASE_URL ?? 'https://api.cloudflare.com/client/v4'
const WRANGLER = ['--yes', 'wrangler@4.174.0']
// Only what is needed, and nothing about payments or domains.
const SCOPES = ['account:read', 'user:read', 'workers:write', 'workers_scripts:write', 'connectivity:admin']

const wrangler = (args, options = {}) =>
  execFileSync('npx', [...WRANGLER, ...args], { stdio: 'inherit', ...options })

if (!process.env.CLOUDFLARE_API_TOKEN) {
  console.log('\nOpen the link below in your browser, sign in to Cloudflare and allow the access.\n')
  wrangler(['login', '--device', '--browser=false', '--scopes', ...SCOPES])
}
const shown = wrangler(['auth', 'token', '--json'], { stdio: ['ignore', 'pipe', 'inherit'] }).toString()
const { token } = JSON.parse(shown.slice(shown.indexOf('{')))

async function call(method, path, body) {
  const response = await fetch(API + path, {
    method,
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    body: body && JSON.stringify(body),
  })
  const answer = await response.json().catch(() => ({}))
  if (!response.ok || !answer.success) {
    const why = (answer.errors ?? []).map((e) => `${e.code} ${e.message}`).join(', ')
    throw Object.assign(new Error(`Cloudflare refused ${method} ${path}: ${response.status} ${why}`), {
      codes: (answer.errors ?? []).map((e) => e.code),
    })
  }
  return answer.result
}

const accounts = await call('GET', '/accounts')
if (accounts.length !== 1 && !process.env.CLOUDFLARE_ACCOUNT_ID) {
  throw new Error(`Expected one Cloudflare account and found ${accounts.length}. Set CLOUDFLARE_ACCOUNT_ID.`)
}
const id = process.env.CLOUDFLARE_ACCOUNT_ID ?? accounts[0].id
const account = `/accounts/${id}`

const tunnels = await call('GET', `${account}/cfd_tunnel?is_deleted=false&name=${NAME}`)
const tunnel =
  tunnels.find((t) => t.name === NAME) ??
  (await call('POST', `${account}/cfd_tunnel`, { name: NAME, config_src: 'cloudflare' }))
const tunnelToken = await call('GET', `${account}/cfd_tunnel/${tunnel.id}/token`)

// The name that docker-compose.yml gives the web container. The tunnel looks it up inside Docker.
const wanted = {
  name: NAME,
  type: 'http',
  http_port: 80,
  host: { hostname: 'examready.internal', resolver_network: { tunnel_id: tunnel.id } },
}
const directory = `${account}/connectivity/directory/services`
const old = (await call('GET', directory)).find((s) => s.name === NAME)
const service = old
  ? await call('PUT', `${directory}/${old.service_id}`, wanted)
  : await call('POST', directory, wanted)

// A new account has no workers.dev name yet.
let subdomain
try {
  subdomain = (await call('GET', `${account}/workers/subdomain`)).subdomain
} catch (problem) {
  if (!problem.codes?.includes(10007)) throw problem
}
if (!subdomain) {
  const name = `student-${randomInt(10000, 100000)}`
  subdomain = (await call('PUT', `${account}/workers/subdomain`, { subdomain: name })).subdomain
}

mkdirSync('/tmp/worker', { recursive: true })
cpSync(new URL('worker.js', import.meta.url), '/tmp/worker/worker.js')
writeFileSync(
  '/tmp/worker/wrangler.json',
  JSON.stringify({
    name: NAME,
    main: 'worker.js',
    account_id: id,
    compatibility_date: '2026-12-01',
    workers_dev: true,
    preview_urls: false,
    vpc_services: [{ binding: 'APP', service_id: service.service_id }],
  }),
)
wrangler(['deploy'], { cwd: '/tmp/worker' })

const host = `${NAME}.${subdomain}.workers.dev`
let env = readFileSync(ENV_FILE, 'utf8')
for (const [key, value] of Object.entries({ TUNNEL_TOKEN: tunnelToken, ONLINE_HOST: host })) {
  const line = new RegExp(`^${key}=.*$`, 'm')
  env = line.test(env) ? env.replace(line, () => `${key}=${value}`) : `${env.trimEnd()}\n${key}=${value}\n`
}
writeFileSync(ENV_FILE, env)
console.log(`\nThe address is ${host}. It stays the same from now on.`)
