# Starts the worker in fail-closed HOLD mode: no STT, no relay, no billing.
# Audio is held and then discarded; nothing is played to anyone. Use it to check that both
# browser windows publish their microphones before opening a billable live window.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\live\start-hold-worker.ps1
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..\..\worker' | Resolve-Path)
foreach ($name in 'REMOTE_TONE_TEST', 'LIVEKIT_LOCAL_TEST_RELAY', 'DEEPGRAM_URL', 'DEEPGRAM_API_KEY',
                  'STT_TEST_WINDOW', 'STT_SPENDING_CAP_USD', 'USAGE_STATE_FILE') {
    Remove-Item "Env:$name" -ErrorAction SilentlyContinue
}
# Load only LIVEKIT_* values; the Deepgram key is never loaded here.
Get-Content .env | Where-Object { $_ -match '^LIVEKIT_[A-Z_]+=' } | ForEach-Object {
    $i = $_.IndexOf('=')
    [Environment]::SetEnvironmentVariable($_.Substring(0, $i), $_.Substring($i + 1).Trim().Trim('"'), 'Process')
}
$env:PYTHONIOENCODING = 'utf-8'
.\.venv\Scripts\python.exe main.py
