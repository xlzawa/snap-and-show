# Allow inbound connections for snap-and-show (requires Administrator).
#
# Why: Windows Firewall blocks all inbound traffic by default; only programs with
# an allow rule are reachable from the phone. The first time a program listens,
# Windows normally shows an "allow access" prompt -- if it gets dismissed, inbound
# packets are dropped silently and the phone shows ERR_TIMED_OUT. The Mobile
# Hotspot adapter is usually an "unidentified network" mapped to the Public
# profile, so a Private-only rule would not help -- these rules use Profile Any.

$ErrorActionPreference = 'Stop'

$pythonPaths = @(
    'C:\Users\ljc__\AppData\Local\Programs\Python\Python312\python.exe',
    'D:\dsh\workspace\snap-and-show\.venv\Scripts\python.exe'
)

function Ensure-Rule {
    param([string]$DisplayName, [hashtable]$Params)
    $existing = Get-NetFirewallRule -DisplayName $DisplayName -ErrorAction SilentlyContinue
    if ($existing) {
        Remove-NetFirewallRule -DisplayName $DisplayName | Out-Null
    }
    New-NetFirewallRule -DisplayName $DisplayName @Params | Out-Null
    Write-Host "  [OK] $DisplayName"
}

Write-Host "== snap-and-show: allowing inbound =="

# Port rule covers any interpreter -- the most reliable one.
Ensure-Rule 'snap-and-show HTTP 8080-8099' @{
    Direction = 'Inbound'
    Action    = 'Allow'
    Protocol  = 'TCP'
    LocalPort = '8080-8099'
    Profile   = 'Any'
}

# Program rules for the interpreters that actually run the scripts (rules match
# the real image path, which for a venv launcher is the base interpreter).
foreach ($path in $pythonPaths) {
    if (Test-Path $path) {
        Ensure-Rule "snap-and-show python [$path]" @{
            Direction = 'Inbound'
            Action    = 'Allow'
            Program   = $path
            Profile   = 'Any'
        }
    }
}

Write-Host ""
Write-Host "Done. Verify with:"
Get-NetFirewallRule -DisplayName 'snap-and-show*' |
    Select-Object DisplayName, Enabled, Direction, Action |
    Format-Table -AutoSize | Out-String | Write-Host
Write-Host "Now run probe.bat again and reload the page on the phone."
