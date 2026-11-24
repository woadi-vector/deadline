# Starts the worker for ONE authorized live Deepgram listening window.
# Billable once a caller joins. Run only with the author's explicit authorization.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\live\start-live-window.ps1 -WindowId <id> [-Preflight]
#
# -Preflight reads the usage state and resolves the STT mode WITHOUT contacting Deepgram.
# Guarantees enforced here (the worker also enforces them):
#   - real Deepgram endpoint only: DEEPGRAM_URL is removed, so no mock recognition
#   - no unredacted relay: LIVEKIT_LOCAL_TEST_RELAY and REMOTE_TONE_TEST are removed
#   - cumulative $1 estimated cap; a 300 s window that starts at the first stream
#   - the persisted usage counter (worker/.usage_state.json) is used, never reset
#   - holdback 2.5 s; unresolved-digit masking is the detector default
# Secrets are loaded from worker/.env into this process only and never printed.
param(
    [Parameter(Mandatory = $true)][string]$WindowId,
    [switch]$Preflight,
    [switch]$DigitShape,
    [switch]$EmailShape,   # opt-in: email format markers, timing, order only (author-authorized)   # opt-in: digit group lengths, timing, order only (author-authorized)
    [string]$LogFile
)
$ErrorActionPreference = 'Stop'
$worker = Join-Path $PSScriptRoot '..\..\worker' | Resolve-Path
Set-Location $worker

Get-Content .env | Where-Object { $_ -match '^(LIVEKIT_[A-Z_]+|DEEPGRAM_API_KEY)=' } | ForEach-Object {
    $i = $_.IndexOf('=')
    [Environment]::SetEnvironmentVariable($_.Substring(0, $i), $_.Substring($i + 1).Trim().Trim('"'), 'Process')
}
foreach ($name in 'LIVEKIT_LOCAL_TEST_RELAY', 'REMOTE_TONE_TEST', 'DEEPGRAM_URL', 'USAGE_STATE_FILE', 'DIGIT_SHAPE_LOG', 'EMAIL_SHAPE_LOG') {
    Remove-Item "Env:$name" -ErrorAction SilentlyContinue
}
$env:STT_SPENDING_CAP_USD = '1'
$env:WALL_CLOCK_LIMIT_S = '300'
$env:STT_TEST_WINDOW = $WindowId
$env:HOLDBACK_MS = '2500'
$env:PYTHONIOENCODING = 'utf-8'
if ($DigitShape) { $env:DIGIT_SHAPE_LOG = '1' }
if ($EmailShape) { $env:EMAIL_SHAPE_LOG = '1' }   # format markers, timing, order only

if ($Preflight) {
    .\.venv\Scripts\python.exe ..\tools\live\preflight.py
    exit $LASTEXITCODE
}
if ($LogFile) {
    # Merge stderr in cmd: Windows PowerShell turns native stderr lines into terminating errors.
    cmd /c ".\.venv\Scripts\python.exe main.py 2>&1" | Tee-Object -FilePath $LogFile
} else {
    .\.venv\Scripts\python.exe main.py
}
