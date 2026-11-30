# Render demo audio against the LOCAL mock Deepgram (free; no network; NOT recognition).
# Starts the mock on port 8766, renders, stops the mock. With -Script digits|emails the mock emits
# fixed fictional words on a timer, whatever is in the audio, so masking appears at scripted times.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\demo\render-mock.ps1 -In a.wav[,b.wav] [-Script digits] [-OutDir dir]
param(
    [Parameter(Mandatory = $true)][string]$In,   # one file, or several separated by commas
    [ValidateSet('', 'digits', 'emails')][string]$Script = '',
    [string]$OutDir = (Join-Path $PSScriptRoot 'out-mock')
)
$ErrorActionPreference = 'Stop'
$root = Join-Path $PSScriptRoot '..\..' | Resolve-Path
$py = Join-Path $root 'worker\.venv\Scripts\python.exe'
foreach ($name in 'DEEPGRAM_API_KEY', 'DEEPGRAM_URL', 'STT_TEST_WINDOW', 'USAGE_STATE_FILE', 'DEMO_MOCK_SCRIPT') {
    Remove-Item "Env:$name" -ErrorAction SilentlyContinue
}
$mockArgs = @('tests\mock_deepgram.py', '--port', '8766')
if ($Script) { $mockArgs += @('--script', $Script); $env:DEMO_MOCK_SCRIPT = $Script }
$mock = Start-Process -FilePath $py -ArgumentList $mockArgs -WorkingDirectory $root -WindowStyle Hidden -PassThru
try {
    Start-Sleep -Seconds 2
    $env:DEEPGRAM_API_KEY = 'mock-key'
    $env:DEEPGRAM_URL = 'ws://127.0.0.1:8766/v1/listen'
    $env:STT_SPENDING_CAP_USD = '1'
    $env:WALL_CLOCK_LIMIT_S = '86400'
    # Throwaway counter: never worker/.usage_state.json
    $env:USAGE_STATE_FILE = Join-Path ([IO.Path]::GetTempPath()) 'deadline-demo-mock-usage.json'
    Remove-Item $env:USAGE_STATE_FILE -ErrorAction SilentlyContinue
    $env:PYTHONIOENCODING = 'utf-8'
    $pyArgs = @((Join-Path $PSScriptRoot 'render_masked.py'), '--out-dir', $OutDir)
    foreach ($f in ($In -split ',' | Where-Object { $_ })) { $pyArgs += @('--in', (Resolve-Path $f).Path) }
    & $py @pyArgs
    exit $LASTEXITCODE
} finally {
    Stop-Process -Id $mock.Id -Force -ErrorAction SilentlyContinue
    Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'mock_deepgram.py --port 8766' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}
