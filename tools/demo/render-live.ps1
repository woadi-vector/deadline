# Render demo audio through REAL Deepgram recognition. BILLABLE.
# Run only with the author's explicit authorization for this specific render.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\demo\render-live.ps1 -WindowId <new-id> -In cedar.wav,maple.wav
#
# Same guarantees as tools\live\start-live-window.ps1:
#   - real Deepgram endpoint only (DEEPGRAM_URL removed), mip_opt_out=true on every stream
#   - cumulative $1 estimated cap and a 300 s window from the first stream
#   - the persisted usage counter (worker/.usage_state.json) is used, never reset
#   - secrets are loaded from worker/.env into this process only and never printed
# Cost: audio is streamed at real-time speed, so a 30 s file is about 34 s of streaming
# (plus 4 s of trailing silence). Deepgram has no enforceable hard spend cap; the cap is a
# local estimate.
param(
    [Parameter(Mandatory = $true)][string]$WindowId,
    [Parameter(Mandatory = $true)][string]$In,   # one file, or several separated by commas
    [string]$OutDir = (Join-Path $PSScriptRoot 'out-live')
)
$ErrorActionPreference = 'Stop'
$root = Join-Path $PSScriptRoot '..\..' | Resolve-Path
$worker = Join-Path $root 'worker'
$py = Join-Path $worker '.venv\Scripts\python.exe'
$inputs = @(($In -split ',' | Where-Object { $_ }) | ForEach-Object { (Resolve-Path $_).Path })   # resolve before changing folder
$OutDir = [IO.Path]::GetFullPath($OutDir)
Get-Content (Join-Path $worker '.env') | Where-Object { $_ -match '^DEEPGRAM_API_KEY=' } | ForEach-Object {
    $i = $_.IndexOf('=')
    [Environment]::SetEnvironmentVariable($_.Substring(0, $i), $_.Substring($i + 1).Trim().Trim('"'), 'Process')
}
foreach ($name in 'DEEPGRAM_URL', 'USAGE_STATE_FILE', 'DEMO_MOCK_SCRIPT', 'LIVEKIT_LOCAL_TEST_RELAY') {
    Remove-Item "Env:$name" -ErrorAction SilentlyContinue
}
if (-not $env:DEEPGRAM_API_KEY) { Write-Error 'DEEPGRAM_API_KEY not found in worker\.env'; exit 1 }
$env:STT_SPENDING_CAP_USD = '1'
$env:WALL_CLOCK_LIMIT_S = '300'
$env:STT_TEST_WINDOW = $WindowId
$env:HOLDBACK_MS = '2500'
$env:PYTHONIOENCODING = 'utf-8'
Set-Location $worker   # the default usage counter path is relative to the worker folder
$pyArgs = @((Join-Path $PSScriptRoot 'render_masked.py'), '--out-dir', $OutDir)
foreach ($f in $inputs) { $pyArgs += @('--in', $f) }
& $py @pyArgs
exit $LASTEXITCODE
