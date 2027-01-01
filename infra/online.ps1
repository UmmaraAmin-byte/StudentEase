# Gives ExamReady on this computer a fixed address on the internet, with HTTPS. Run it through
# online.cmd. It needs a free Cloudflare account, and no domain. Students need neither.
# Plain ASCII only, because Windows PowerShell 5.1 misreads anything else.
param([ValidateSet('on', 'off')][string]$Online = 'on')
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')

$envFile = Join-Path (Get-Location) '.env'
if (-not (Test-Path $envFile)) { throw 'There is no .env file yet. Set ExamReady up first, as the README says.' }

function Get-Value($name) {
    if ([IO.File]::ReadAllText($envFile) -match "(?m)^$name=([^\r\n]*)") { return $Matches[1] }
}

function Set-Value($name, $value) {
    $text = [IO.File]::ReadAllText($envFile)
    if ($text -match "(?m)^$name=") { $text = $text -replace "(?m)^$name=[^\r\n]*", "$name=$value" }
    else { $text = $text.TrimEnd() + "`n$name=$value`n" }
    # Without a byte order mark, which Docker would take for a part of the first name.
    [IO.File]::WriteAllText($envFile, $text, (New-Object Text.UTF8Encoding $false))
}

function Start-ExamReady {
    docker compose up --detach
    if ($LASTEXITCODE -ne 0) { throw 'Docker could not start ExamReady. Is Docker Desktop running?' }
}

function Close-Tunnel {
    docker compose --profile online rm --stop --force tunnel
    $left = docker compose --profile online ps --quiet tunnel
    if ($LASTEXITCODE -ne 0 -or $left) { throw 'ExamReady may still be on the internet. Quit Docker Desktop to be sure.' }
    Set-Value 'COMPOSE_PROFILES' ''
    # Phones on the same Wi-Fi use plain HTTP, where a login needs this.
    Set-Value 'COOKIE_SECURE' 'false'
    Set-Value 'PUBLIC_URL' 'http://localhost:8080'
    Set-Value 'REGISTER_ATTEMPTS_PER_WINDOW' '20'
}

if ($Online -eq 'off') {
    Close-Tunnel
    Start-ExamReady
    ''
    'ExamReady is no longer on the internet.'
    return
}

if (-not (Get-Value 'TUNNEL_TOKEN') -or -not (Get-Value 'ONLINE_HOST')) {
    $setup = Join-Path $PSScriptRoot 'cloudflare'
    # The volume keeps the sign-in to Cloudflare until the address is made.
    docker run --rm --init --env CLOUDFLARE_ACCOUNT_ID --volume "${setup}:/app:ro" --volume "${envFile}:/env" --volume examready-sign-in:/root/.config node:22-slim node /app/setup.mjs
    if ($LASTEXITCODE -ne 0) { throw 'The address could not be made. Read the message above and run this again.' }
    docker volume rm examready-sign-in | Out-Null
}
$name = Get-Value 'ONLINE_HOST'

Set-Value 'COMPOSE_PROFILES' 'online'
Set-Value 'COOKIE_SECURE' 'true'
Set-Value 'PUBLIC_URL' "https://$name"
# A class on one Wi-Fi looks like one visitor.
Set-Value 'REGISTER_ATTEMPTS_PER_WINDOW' '100'
# Closes what phone.cmd opened, because a login over plain HTTP does not work from here on.
Set-Value 'WEB_BIND' '127.0.0.1'
try { Start-ExamReady } catch { $problem = $_; Close-Tunnel; throw $problem }

'Waiting until the address answers. This can take 5 minutes.'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$ready = $false
foreach ($try in 1..60) {
    try {
        $ready = (Invoke-WebRequest "https://$name/api/v1/health" -UseBasicParsing -TimeoutSec 10).StatusCode -eq 200
    } catch { Start-Sleep -Seconds 5 }
    if ($ready) { break }
}
if (-not $ready) {
    docker compose --profile online logs --tail 15 tunnel
    Close-Tunnel
    Start-ExamReady
    throw 'The address does not answer, so it was closed again. Some Wi-Fi blocks the tunnel: try the hotspot of a phone.'
}
''
'ExamReady is on the internet. The address for the app, on any phone:'
''
"    $name"
''
'It works while this computer is on, awake and online. Close it with: infra\online.cmd off'
