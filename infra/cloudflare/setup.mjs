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

let token

function signIn() {
  console.log('\nOpen the link below in your browser, sign in to Cloudflare and allow the access.\n')
  wrangler(['login', '--device', '--browser=false', '--scopes', ...SCOPES])
}

function readToken(errors = 'inherit') {
  const shown = wrangler(['auth', 'token', '--json'], { stdio: ['ignore', 'pipe', errors] }).toString()
  token = JSON.parse(shown.slice(shown.indexOf('{'))).token
}

// online.ps1 keeps the sign-in of a run that failed, so that the next one need not ask again.
let kept = true
try {
  readToken('ignore')
} catch {
  kept = false
  signIn()
  readToken()
}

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

const wantedId = process.env.CLOUDFLARE_ACCOUNT_ID
let accounts = wantedId ? [{ id: wantedId }] : await call('GET', '/accounts')
if (accounts.length === 0 && kept && !process.env.CLOUDFLARE_API_TOKEN) {
  // The kept sign-in may be for another login, or older than the account.
  signIn()
  readToken()
  accounts = await call('GET', '/accounts')
}
if (accounts.length === 0) {
  // Enough to recognise the login, without writing the whole address in a log.
  const { email = '' } = await call('GET', '/user').catch(() => ({}))
  const login = email.replace(/^(.{2}).*@/, '$1...@') || 'unknown'
  console.error(`
The sign-in worked, but this login (${login}) has no Cloudflare account yet. Nothing was made.
1. Open https://dash.cloudflare.com with the same login, and finish the sign-up there.
2. Open the email from Cloudflare and confirm the address.
3. Run this again. The sign-in is kept.`)
  process.exit(1)
}
if (accounts.length > 1) {
  console.error('\nThis login has more than one Cloudflare account. Set CLOUDFLARE_ACCOUNT_ID to one of these:')
  for (const a of accounts) console.error(`  ${a.id}  ${a.name}`)
  process.exit(1)
}
const { id } = accounts[0]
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
// The tunnel has its own key, so the sign-in is not needed any more.
if (!process.env.CLOUDFLARE_API_TOKEN) {
  try {
    wrangler(['logout'])
  } catch {
    console.error('The sign-in could not be ended at Cloudflare. It is deleted from this computer.')
  }
}
console.log(`\nThe address is ${host}. It stays the same from now on.`)
