param(
    [string]$OrganizationSlug,
    [switch]$Fixture,
    [string]$PythonExe
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $RepoRoot "Backend"
if (-not $PythonExe) {
    $LocalPython = Join-Path $Backend ".venv\Scripts\python.exe"
    $PythonExe = if (Test-Path -LiteralPath $LocalPython) { $LocalPython } else {
        (Get-Command python -ErrorAction Stop).Source
    }
}
if (-not (Test-Path -LiteralPath $PythonExe)) { throw "Python interpreter not found: $PythonExe" }

Push-Location $Backend
try {
    if ($Fixture) {
        & $PythonExe manage.py fixture_nifty_paper_capture --settings=config.settings.test
        if ($LASTEXITCODE -ne 0) { throw "Synthetic Nifty capture self-check failed ($LASTEXITCODE)." }
        return
    }
    if (-not $OrganizationSlug) { throw "Pass -OrganizationSlug <slug> or use -Fixture." }
    $PreviousAutoScan = $env:V55_AUTO_SCAN_ENABLED
    $env:V55_AUTO_SCAN_ENABLED = "False"
    try {
        & $PythonExe manage.py preflight_nifty_paper $OrganizationSlug --settings=config.settings.dev
        if ($LASTEXITCODE -ne 0) { throw "Nifty paper preflight failed ($LASTEXITCODE)." }
        $PortProbe = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 8767)
        try { $PortProbe.Start() } catch { throw "127.0.0.1:8767 is already in use; do not stop or restart the existing service." }
        finally { $PortProbe.Stop() }
        & $PythonExe manage.py runserver 127.0.0.1:8767 --noreload --settings=config.settings.dev
        if ($LASTEXITCODE -ne 0) { throw "Local Nifty paper server exited ($LASTEXITCODE)." }
    } finally {
        if ($null -eq $PreviousAutoScan) { Remove-Item Env:V55_AUTO_SCAN_ENABLED -ErrorAction SilentlyContinue }
        else { $env:V55_AUTO_SCAN_ENABLED = $PreviousAutoScan }
    }
} finally {
    Pop-Location
}
