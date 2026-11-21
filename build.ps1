$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$rfiPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $rfiPython)) {
    throw 'Create .venv and install requirements-dev.txt first. See README.md.'
}
& $rfiPython -m PyInstaller --noconfirm --distpath release_0109 'RFI_Desktop.spec'
if ($LASTEXITCODE -ne 0) { throw 'Application build failed.' }
Write-Host 'Ready: release_0109\RFI_Desktop\RFI_Desktop.exe'

