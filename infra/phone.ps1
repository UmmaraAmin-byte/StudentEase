# Starts ExamReady so that phones on the same network can reach it. Run it through phone.cmd.
# Plain ASCII only, because Windows PowerShell 5.1 misreads anything else.
param([ValidateSet('on', 'off')][string]$Phones = 'on')
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')

$envFile = Join-Path (Get-Location) '.env'
if (-not (Test-Path $envFile)) { throw 'There is no .env file yet. Set ExamReady up first, as the README says.' }
if ($Phones -eq 'on' -and [IO.File]::ReadAllText($envFile) -match '(?m)^COOKIE_SECURE=true') {
    throw 'ExamReady is set up for the internet, and a login over Wi-Fi would fail. Run infra\online.cmd off first.'
}
$bind = '127.0.0.1'
if ($Phones -eq 'on') { $bind = '0.0.0.0' }
$text = [IO.File]::ReadAllText($envFile)
if ($text -match '(?m)^WEB_BIND=') { $text = $text -replace '(?m)^WEB_BIND=[^\r\n]*', "WEB_BIND=$bind" }
else { $text = $text.TrimEnd() + "`nWEB_BIND=$bind`n" }
# Without a byte order mark, which Docker would take for a part of the first name.
[IO.File]::WriteAllText($envFile, $text, (New-Object Text.UTF8Encoding $false))

docker compose up --detach
if ($LASTEXITCODE -ne 0) { throw 'Docker could not start ExamReady. Is Docker Desktop running?' }
if ($Phones -eq 'off') { 'Only this computer can open ExamReady now.'; return }

# Networks that lead somewhere, such as the Wi-Fi. This leaves out the ones inside Docker.
# 192.168.137.1 is this computer when it is the hotspot itself.
$addresses = @([Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() |
    Where-Object { $_.OperationalStatus -eq 'Up' -and $_.NetworkInterfaceType -ne 'Loopback' } |
    ForEach-Object {
        $ip = $_.GetIPProperties()
        $way = @($ip.GatewayAddresses | Where-Object { $_.Address.AddressFamily -eq 'InterNetwork' }).Count -gt 0
        $ip.UnicastAddresses | Where-Object { $_.Address.AddressFamily -eq 'InterNetwork' } |
            ForEach-Object { $_.Address.ToString() } | Where-Object { $way -or $_ -eq '192.168.137.1' }
    })
''
if ($addresses.Count -eq 0) { 'This computer is not on a network. Connect it to the same Wi-Fi as the phone and run this again.'; return }
'Type this address in the ExamReady app on the phone:'
''
$addresses | ForEach-Object { "    ${_}:8080" }
''
if ($addresses.Count -gt 1) { 'If there are several, try them one after another.' }
'The address can change when the computer joins another network. Then run this again.'
'If the phone finds nothing: allow "Docker Desktop Backend" in Windows Firewall, for private and public networks.'
'University Wi-Fi often keeps devices apart. Then turn on the hotspot of the phone and connect the computer to it.'
