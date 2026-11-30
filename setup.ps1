param(
    [switch]$Install
)

$ErrorActionPreference = "Stop"

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python was not found on PATH. Install Python 3.11 or newer, then run this script again."
}

if (-not (Test-Path ".venv")) {
    python -m venv .venv
}

if (-not (Test-Path ".env")) {
    Copy-Item .env.example .env
    Write-Host "Created .env. Add COHERE_API_KEY to .env only if you want to enable reranking."
}

if ($Install) {
    & .\.venv\Scripts\python.exe -m pip install --upgrade pip
    & .\.venv\Scripts\python.exe -m pip install -r requirements.txt
}

Write-Host "Environment ready. Activate it with: .\.venv\Scripts\Activate.ps1"

