# Gives ExamReady on this computer an address on the internet, with HTTPS. Run it through online.cmd.
# It needs Tailscale (https://tailscale.com/download), which students do not need on their phones.
# Plain ASCII only, because Windows PowerShell 5.1 misreads anything else.
param([ValidateSet('on', 'off')][string]$Online = 'on')
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')

$envFile = Join-Path (Get-Location) '.env'
if (-not (Test-Path $envFile)) { throw 'There is no .env file yet. Set ExamReady up first, as the README says.' }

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

# Right after its installation, an open window does not know the program by name yet.
$tailscale = 'tailscale'
if (-not (Get-Command $tailscale -ErrorAction SilentlyContinue)) {
    $tailscale = "$env:ProgramFiles\Tailscale\tailscale.exe"
    if (-not (Test-Path $tailscale)) { throw 'Install Tailscale first: https://tailscale.com/download' }
}

# Phones on the same Wi-Fi use plain HTTP, where a login needs the first one.
function Set-Offline {
    Set-Value 'COOKIE_SECURE' 'false'
    Set-Value 'PUBLIC_URL' 'http://localhost:8080'
}

if ($Online -eq 'off') {
    # This also fails when nothing was open, so what counts is the state afterwards.
    & $tailscale funnel --https=443 off
    $left = & $tailscale funnel status --json | Out-String
    $unsure = $LASTEXITCODE -ne 0 -or $left -match '"AllowFunnel"'
    Set-Offline
    Start-ExamReady
    ''
    if ($unsure) { throw 'Tailscale may still show ExamReady on the internet. Quit Tailscale, next to the clock, to be sure.' }
    'ExamReady is no longer on the internet.'
    return
}

$state = (& $tailscale status --json | Out-String | ConvertFrom-Json).BackendState
if ($state -ne 'Running') {
    'Sign in to Tailscale in the browser window that opens.'
    & $tailscale up
    if ($LASTEXITCODE -ne 0) { throw 'Tailscale is not signed in yet. Sign in and run this again.' }
}
$name = (& $tailscale status --json | Out-String | ConvertFrom-Json).Self.DNSName.TrimEnd('.')
if (-not $name) { throw 'Tailscale gave no address. Turn on MagicDNS at https://login.tailscale.com/admin/dns and run this again.' }

Set-Value 'COOKIE_SECURE' 'true'
Set-Value 'PUBLIC_URL' "https://$name"
# Closes what phone.cmd opened, because a login over plain HTTP does not work from here on.
Set-Value 'WEB_BIND' '127.0.0.1'
try { Start-ExamReady } catch { Set-Offline; throw }
'If a link appears below, open it once and allow Funnel.'
& $tailscale funnel --bg 8080
if ($LASTEXITCODE -ne 0) {
    Set-Offline
    Start-ExamReady
    throw 'Tailscale could not open the address. Read the message above. For phones on the same Wi-Fi, run infra\phone.cmd again.'
}
''
'Type this address in the ExamReady app, on any phone with internet:'
''
"    $name"
''
'The first time, it can take 10 minutes before phones find it.'
'It works while this computer is on, awake and online. Close it with: infra\online.cmd off'
