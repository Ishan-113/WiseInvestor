param([int]$WebPort=5173, [switch]$ReuseBuild)
$ErrorActionPreference = 'Stop'
$Root = Split-Path $PSScriptRoot -Parent
$Build = Join-Path $Root '.tmp\web-release-final'
$Temp = Join-Path $Root '.tmp\flutter-web'
if (Get-NetTCPConnection -LocalPort $WebPort -State Listen -ErrorAction SilentlyContinue) {
    throw "Port $WebPort is already in use. Stop the existing preview before starting another."
}
if (!$ReuseBuild) {
    New-Item -ItemType Directory -Force $Temp | Out-Null
    $env:TEMP = $Temp; $env:TMP = $Temp
    Push-Location $PSScriptRoot
    try {
        & flutter build web --release --no-pub --no-web-resources-cdn --no-wasm-dry-run -t lib/user_main.dart --output=$Build
        if ($LASTEXITCODE -ne 0) { throw 'Flutter release build failed.' }
    } finally { Pop-Location }
}
$Python = Join-Path $Root 'Backend\.venv\Scripts\python.exe'
& $Python (Join-Path $PSScriptRoot 'tool\serve_preview.py') --directory $Build --port $WebPort
