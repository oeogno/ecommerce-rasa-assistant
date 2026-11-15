# Run the FastAPI Web BFF with the project environment loaded.
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$env:PYTHONIOENCODING = 'utf-8'
& (Join-Path $PSScriptRoot 'use-env.ps1')

$hostName = if ($env:WEB_HOST) { $env:WEB_HOST } else { '127.0.0.1' }
$port = if ($env:WEB_PORT) { $env:WEB_PORT } else { '8080' }

& (Join-Path $root '.venv-services\Scripts\python.exe') -m uvicorn `
    services.web_bff.app:app --host $hostName --port $port
