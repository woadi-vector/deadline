# Starts the worker against the LOCAL mock STT (no network, no billing). Callers see the red
# "RELAY TEST - audio is unredacted" banner, because the mock recognizes nothing.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\live\start-mock-worker.ps1 [-DigitShape] [-LogFile <path>]
#
# Pair with:  worker\.venv\Scripts\python.exe tests\mock_deepgram.py --port 8765 [--script digits]
param([switch]$DigitShape, [switch]$EmailShape, [string]$LogFile)
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..\..\worker' | Resolve-Path)
foreach ($name in 'REMOTE_TONE_TEST', 'LIVEKIT_LOCAL_TEST_RELAY', 'DEEPGRAM_URL', 'DEEPGRAM_API_KEY',
                  'STT_TEST_WINDOW', 'DIGIT_SHAPE_LOG', 'EMAIL_SHAPE_LOG', 'USAGE_STATE_FILE') {
    Remove-Item "Env:$name" -ErrorAction SilentlyContinue
}
# Load only LIVEKIT_* values; the real Deepgram key is never loaded here.
Get-Content .env | Where-Object { $_ -match '^LIVEKIT_[A-Z_]+=' } | ForEach-Object {
    $i = $_.IndexOf('=')
    [Environment]::SetEnvironmentVariable($_.Substring(0, $i), $_.Substring($i + 1).Trim().Trim('"'), 'Process')
}
$env:DEEPGRAM_API_KEY = 'mock-key'
$env:DEEPGRAM_URL = 'ws://127.0.0.1:8765/v1/listen'
$env:STT_SPENDING_CAP_USD = '1'
# Mock only: a throwaway counter (never worker/.usage_state.json) and a long window, so the
# mock worker doesn't exit after the default 300 s test window during long local runs.
$env:WALL_CLOCK_LIMIT_S = '86400'
$env:USAGE_STATE_FILE = Join-Path ([IO.Path]::GetTempPath()) 'deadline-mock-usage.json'
Remove-Item $env:USAGE_STATE_FILE -ErrorAction SilentlyContinue
if ($DigitShape) { $env:DIGIT_SHAPE_LOG = '1' }
if ($EmailShape) { $env:EMAIL_SHAPE_LOG = '1' }   # format markers, timing, order only
$env:PYTHONIOENCODING = 'utf-8'
if ($LogFile) {
    # Merge stderr in cmd: Windows PowerShell turns native stderr lines into terminating errors.
    cmd /c ".\.venv\Scripts\python.exe main.py 2>&1" | Tee-Object -FilePath $LogFile
} else {
    .\.venv\Scripts\python.exe main.py
}
