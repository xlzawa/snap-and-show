# Mobile hotspot probe / power-on helper for Windows 11.
#
# Uses the WinRT NetworkOperatorTetheringManager: no admin rights needed, and it
# avoids the deprecated `netsh wlan hostednetwork`.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\hotspot.ps1 -Action probe
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\hotspot.ps1 -Action start
#
# Prints one line of JSON:
#   {"ok":true,"state":"On","ssid":"<当前热点名>","pass":"<当前密码>","canStart":true}
#
# NOTE: this file is deliberately ASCII-only. Windows PowerShell reads BOM-less
# scripts as ANSI, so UTF-8 CJK comments get mangled and can break parsing.
#
# NOTE: WinRT __ComObject values must not be passed into functions -- PowerShell's
# adapter then fails with "Value cannot be null. Parameter name: source". Keep all
# COM calls in the script scope.

param(
    [ValidateSet('probe', 'start')]
    [string]$Action = 'probe',
    [int]$TimeoutSec = 20
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

# 输出走管道时 PowerShell 默认用控制台代码页（GBK），中文 SSID/错误信息会乱码；
# 统一成 UTF-8，Python 那边按 utf-8 解就行。
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }

$result = [ordered]@{
    ok       = $false
    state    = 'Unknown'
    ssid     = ''
    pass     = ''
    canStart = $false
    error    = ''
}

try {
    [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager, Windows.Networking.NetworkOperators, ContentType = WindowsRuntime] > $null
    [Windows.Networking.Connectivity.NetworkInformation, Windows.Networking.Connectivity, ContentType = WindowsRuntime] > $null

    $profile = [Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile()
    if ($null -eq $profile) { throw 'no-internet-profile' }

    $mgr = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::CreateFromConnectionProfile($profile)
    $state = [string]$mgr.TetheringOperationalState

    if ($Action -eq 'start' -and $state -ne 'On') {
        $op = $mgr.StartTetheringAsync()

        Add-Type -AssemblyName System.Runtime.WindowsRuntime -ErrorAction SilentlyContinue
        $methods = [System.WindowsRuntimeSystemExtensions].GetMethods() |
            Where-Object {
                $_.Name -eq 'AsTask' -and
                $_.GetParameters().Count -eq 1 -and
                $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
            }
        if (-not $methods) { throw 'as-task-unavailable' }

        $task = $methods[0].MakeGenericMethod([Windows.Networking.NetworkOperators.NetworkOperatorTetheringOperationResult]).Invoke($null, @($op))
        if (-not $task.Wait([Math]::Max(5, $TimeoutSec) * 1000)) { throw 'start-timeout' }
        $opResult = $task.Result
        if ($null -ne $opResult -and [string]$opResult.Status -eq 'Failed') {
            throw ('start-failed: ' + $opResult.AdditionalErrorMessage)
        }
        $state = [string]$mgr.TetheringOperationalState
    }

    $ssid = ''
    $pass = ''
    try {
        $cfg = $mgr.GetCurrentAccessPointConfiguration()
        if ($null -ne $cfg) {
            $ssid = [string]$cfg.Ssid
            $pass = [string]$cfg.Passphrase
        }
    } catch {
        # Configuration unavailable; leave SSID/pass empty and let the UI fall back.
    }

    $result.ok = $true
    $result.state = $state
    $result.ssid = $ssid
    $result.pass = $pass
    $result.canStart = $true
}
catch {
    $result.error = $_.Exception.Message
    if ($_.Exception.InnerException) { $result.error += ' | inner: ' + $_.Exception.InnerException.Message }
}

# Emit UTF-8 bytes explicitly: when stdout is redirected (python pipe) there is no
# console, [Console]::OutputEncoding may fail to apply and PS 5.1 would fall back to
# the ANSI code page, which turns CJK error messages into mojibake on the Python side.
$json = $result | ConvertTo-Json -Compress
try {
    $out = [Console]::OpenStandardOutput()
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($json + "`r`n")
    $out.Write($bytes, 0, $bytes.Length)
    $out.Flush()
} catch {
    $json
}
