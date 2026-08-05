# Start the frontend dev server.
# Node is expected to be on the user PATH.
$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Definition
$frontendDir = Join-Path $projectRoot "frontend"

Set-Location $frontendDir
& "npm.cmd" "run" "dev"
