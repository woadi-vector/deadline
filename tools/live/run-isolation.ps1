# Runs the live-LiveKit isolation gate tests (no STT, no billing). Needs the local LiveKit server.
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\live\run-isolation.ps1
Set-Location (Join-Path $PSScriptRoot '..\..\worker' | Resolve-Path)
foreach ($name in 'REMOTE_TONE_TEST', 'LIVEKIT_LOCAL_TEST_RELAY', 'DEEPGRAM_URL', 'DEEPGRAM_API_KEY',
                  'USAGE_STATE_FILE', 'STT_TEST_WINDOW', 'DIGIT_SHAPE_LOG') {
    Remove-Item "Env:$name" -ErrorAction SilentlyContinue
}
Get-Content .env | Where-Object { $_ -match '^LIVEKIT_[A-Z_]+=' } | ForEach-Object {
    $i = $_.IndexOf('=')
    [Environment]::SetEnvironmentVariable($_.Substring(0, $i), $_.Substring($i + 1).Trim().Trim('"'), 'Process')
}
$env:PYTHONIOENCODING = 'utf-8'
cmd /c "..\worker\.venv\Scripts\python.exe ..\tests\test_isolation.py 2>&1"
