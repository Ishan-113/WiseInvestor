param(
    [string]$Target = "lib/user_main.dart",
    [switch]$Preview,
    [switch]$Pub,
    [int]$WebPort = 5173
)

$ErrorActionPreference = "Stop"

if ($Preview) {
    $Target = "lib/user_dashboard_preview_main.dart"
}

Write-Host "========================================================" -ForegroundColor Cyan
Write-Host "  WiseInvestor - Fast Web Dev Launcher                  " -ForegroundColor Cyan
Write-Host "========================================================" -ForegroundColor Cyan

# Ensure local CanvasKit assets are synced from the active Flutter SDK so Chrome
# never stalls waiting on gstatic.com CDN downloads.
$flutterCmd = (Get-Command flutter -ErrorAction Stop).Source
$flutterBin = Split-Path -Parent $flutterCmd
$sdkCanvaskit = Join-Path $flutterBin "cache\flutter_web_sdk\canvaskit"
$localCanvaskit = Join-Path $PSScriptRoot "web\canvaskit"

if (Test-Path $sdkCanvaskit) {
    $needsSync = -not (Test-Path (Join-Path $localCanvaskit "canvaskit.wasm"))
    if (-not $needsSync) {
        $sdkWasm = Get-Item (Join-Path $sdkCanvaskit "canvaskit.wasm")
        $localWasm = Get-Item (Join-Path $localCanvaskit "canvaskit.wasm")
        if ($sdkWasm.Length -ne $localWasm.Length) {
            $needsSync = $true
        }
    }
    if ($needsSync) {
        Write-Host "[Info] Syncing local CanvasKit assets from Flutter SDK..." -ForegroundColor Green
        New-Item -ItemType Directory -Path (Join-Path $localCanvaskit "chromium") -Force | Out-Null
        Copy-Item (Join-Path $sdkCanvaskit "canvaskit.js") (Join-Path $localCanvaskit "canvaskit.js") -Force
        Copy-Item (Join-Path $sdkCanvaskit "canvaskit.wasm") (Join-Path $localCanvaskit "canvaskit.wasm") -Force
        Copy-Item (Join-Path $sdkCanvaskit "chromium\canvaskit.js") (Join-Path $localCanvaskit "chromium\canvaskit.js") -Force
        Copy-Item (Join-Path $sdkCanvaskit "chromium\canvaskit.wasm") (Join-Path $localCanvaskit "chromium\canvaskit.wasm") -Force
    }
}

$argsList = @(
    "run",
    "-d", "chrome",
    "-t", $Target,
    "--no-web-resources-cdn"
)

if (-not $Pub) {
    $argsList += "--no-pub"
}

if ($WebPort -gt 0) {
    $portBusy = Get-NetTCPConnection -LocalPort $WebPort -ErrorAction SilentlyContinue
    if (-not $portBusy) {
        $argsList += @("--web-port", "$WebPort")
    }
}

Write-Host "[Info] Target: $Target (local CanvasKit, no CDN)" -ForegroundColor Green
Write-Host "[Info] Tip: Press 'r' (hot reload), 'R' (hot restart), or 'q' (quit)." -ForegroundColor Yellow

$stopWatch = [System.Diagnostics.Stopwatch]::StartNew()
try {
    & flutter @argsList
} finally {
    $stopWatch.Stop()
    Write-Host "[Info] Session ended after $($stopWatch.Elapsed.ToString())" -ForegroundColor Cyan
}
