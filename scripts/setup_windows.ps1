# Create the two isolated virtual environments and install dependencies.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$env:PYTHONIOENCODING = 'utf-8'
$pythonVersion = (Get-Content (Join-Path $root '.python-version') -Raw).Trim()

if (-not (Test-Path (Join-Path $root '.env'))) {
    Copy-Item (Join-Path $root '.env.example') (Join-Path $root '.env')
    Write-Host 'Created .env from .env.example. Fill in license, API key and passwords before starting.'
}

$useUv = $false
if (Get-Command uv -ErrorAction SilentlyContinue) {
    $useUv = $true
} else {
    Write-Host 'uv not found; falling back to python -m venv. Ensure the matching Python version is on PATH.'
}

function New-ProjectVenv {
    param([string]$Name)

    $venvPath = Join-Path $root $Name
    if (-not (Test-Path $venvPath)) {
        if ($useUv) {
            & uv venv $venvPath --python $pythonVersion
        } else {
            & python -m venv $venvPath
        }
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to create virtual environment: $Name"
        }
    }
    $pythonExe = Join-Path $venvPath 'Scripts\python.exe'
    Write-Host "Using $pythonExe"
    return $pythonExe
}

function Install-Requirements {
    param([string]$PythonExe, [string]$Requirements)

    $requirementsPath = Join-Path $root $Requirements
    if ($useUv) {
        & uv pip install --python $PythonExe -r $requirementsPath
    } else {
        & $PythonExe -m pip install --upgrade pip
        & $PythonExe -m pip install -r $requirementsPath
    }
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install $Requirements"
    }
}

$rasaPython = New-ProjectVenv -Name '.venv-rasa'
Install-Requirements -PythonExe $rasaPython -Requirements 'requirements-rasa.txt'

$servicesPython = New-ProjectVenv -Name '.venv-services'
Install-Requirements -PythonExe $servicesPython -Requirements 'requirements-services.txt'

Write-Host 'Both virtual environments are ready.'
Write-Host 'Next: docker compose up -d mysql neo4j, then run scripts\check_services.py, init_mysql.py and init_neo4j.py.'
