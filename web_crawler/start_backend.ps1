# Start the backend using the project's venv Python.
# This avoids the system Python (which does NOT have jinja2 / langgraph installed).
$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Definition
$backendDir  = Join-Path $projectRoot "backend"
$venvPython  = Join-Path $backendDir "venv\Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    Write-Error "venv not found. Run once: py -3.11 -m venv venv ; .\venv\Scripts\pip install -r requirements.txt"
    exit 1
}

Set-Location $backendDir
& $venvPython "main.py"
