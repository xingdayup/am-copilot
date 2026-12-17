param(
    [switch]$Sample,
    [switch]$Offline,
    [int]$Port = 5173
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONPATH = (Resolve-Path backend).Path
$env:PYTHONUTF8 = '1'
$py = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$hasUv = Get-Command uv -ErrorAction SilentlyContinue
if (-not (Test-Path -LiteralPath $py)) {
    if ($hasUv) {
        uv venv --python ">=3.10,<3.12" .venv
        if ($LASTEXITCODE -ne 0) { throw 'Python setup failed' }
    } else {
        python -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.10 or 3.11 first' }
    }
}
$deps = (Get-FileHash -LiteralPath 'backend/requirements.txt' -Algorithm SHA256).Hash
$stamp = Join-Path $PSScriptRoot '.venv\am-requirements.txt'
if (-not (Test-Path -LiteralPath $stamp) -or (Get-Content -LiteralPath $stamp -Raw).Trim() -ne $deps) {
    if ($hasUv) {
        uv pip install --python $py -r backend/requirements.txt
    } else {
        & $py -m pip install -r backend/requirements.txt
    }
    if ($LASTEXITCODE -ne 0) { throw 'Backend dependency installation failed' }
    Set-Content -LiteralPath $stamp -Value $deps -Encoding ASCII
}
if (-not (Test-Path 'frontend/dist/index.html')) {
    npm.cmd --prefix frontend ci
    if ($LASTEXITCODE -ne 0) { throw 'Frontend dependency installation failed' }
    npm.cmd --prefix frontend run build
    if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed' }
}
$env:DATA_DIR = Join-Path $PSScriptRoot 'backend\data'
if ($Sample) {
    $env:DATA_DIR = Join-Path $env:DATA_DIR 'demo'
    $env:DATABASE_URL = Join-Path $env:DATA_DIR 'sample.sqlite3'
    $env:OFFLINE = 'true'
    if (-not (Test-Path -LiteralPath $env:DATABASE_URL)) {
        & $py backend/scripts/sample_data.py
        if ($LASTEXITCODE -ne 0) { throw 'Sample database generation failed' }
    }
} else {
    $env:DATABASE_URL = Join-Path $env:DATA_DIR 'am_copilot.sqlite3'
    if ($Offline) { $env:OFFLINE = 'true' }
    if (-not (Test-Path -LiteralPath $env:DATABASE_URL)) {
        throw 'No local archive. Use -Sample for the fictional demo or see README.md.'
    }
}
Write-Output "AM Copilot: http://127.0.0.1:$Port/"
& $py backend/scripts/serve.py --port $Port

