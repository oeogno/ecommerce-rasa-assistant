# Run the FastAPI AI Service with the project environment loaded.
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$env:PYTHONIOENCODING = 'utf-8'
& (Join-Path $PSScriptRoot 'use-env.ps1')

$hostName = if ($env:AI_SERVICE_HOST) { $env:AI_SERVICE_HOST } else { '127.0.0.1' }
$port = if ($env:AI_SERVICE_PORT) { $env:AI_SERVICE_PORT } else { '8001' }

& (Join-Path $root '.venv-services\Scripts\python.exe') -m uvicorn `
    services.ai_service.app:app --host $hostName --port $port
