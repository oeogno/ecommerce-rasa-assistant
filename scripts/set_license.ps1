# Securely write RASA_LICENSE into .env (input is hidden).
$ErrorActionPreference = 'Stop'

$envPath = Join-Path $PSScriptRoot '..\.env'
if (-not (Test-Path -LiteralPath $envPath)) {
    throw ".env not found: $envPath"
}

$secure = Read-Host 'Paste the Rasa License Key, then press Enter (input hidden)' -AsSecureString
$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try {
    $key = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
}
finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
}

$key = $key.Trim()
if ([string]::IsNullOrWhiteSpace($key)) {
    throw 'RASA_LICENSE is empty. Nothing was changed.'
}

$lines = @(Get-Content -LiteralPath $envPath)
$found = $false
$newLines = foreach ($line in $lines) {
    if ($line -match '^\s*RASA_LICENSE\s*=') {
        $found = $true
        "RASA_LICENSE=$key"
    }
    else {
        $line
    }
}
if (-not $found) {
    $newLines += "RASA_LICENSE=$key"
}

Set-Content -LiteralPath $envPath -Value $newLines -Encoding utf8
$env:RASA_LICENSE = $key

Write-Host "Saved RASA_LICENSE to .env (length=$($key.Length))."
Write-Host 'Verifying with rasa --version...'
& (Join-Path $PSScriptRoot 'rasa.ps1') --version
