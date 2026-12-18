# Wrapper that loads .env before invoking Rasa Pro.
$root = Split-Path $PSScriptRoot -Parent
$env:PYTHONIOENCODING = 'utf-8'
& (Join-Path $PSScriptRoot 'use-env.ps1')

# Rasa's OpenAI-compatible client reads OPENAI_API_KEY / OPENAI_API_BASE.
if ($env:LLM_API_KEY -and -not $env:OPENAI_API_KEY) {
    $env:OPENAI_API_KEY = $env:LLM_API_KEY
}
if ($env:LLM_API_BASE -and -not $env:OPENAI_API_BASE) {
    $env:OPENAI_API_BASE = $env:LLM_API_BASE
}

$rasaArgs = @($args)
if (
    $rasaArgs.Count -gt 0 -and $rasaArgs[0] -eq 'run' -and
    -not ($rasaArgs -contains '-i' -or $rasaArgs -contains '--interface')
) {
    # Do not expose an unauthenticated development API to the whole LAN.
    $rasaArgs += @('-i', '127.0.0.1')
}

& (Join-Path $root '.venv-rasa\Scripts\rasa.exe') @rasaArgs
