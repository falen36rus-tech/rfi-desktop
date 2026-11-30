[CmdletBinding()]
param([string]$ProgramRoot)
$ErrorActionPreference = 'Stop'
if (-not $ProgramRoot) { $ProgramRoot = Split-Path $PSScriptRoot -Parent }
$version = '0.16.02'
$destination = Join-Path $ProgramRoot 'release_01602'
if (Test-Path -LiteralPath $destination) { throw 'Папка release_01602 уже существует. Она не будет перезаписана.' }
$base = Join-Path $ProgramRoot 'release_01601'
if (-not (Test-Path -LiteralPath (Join-Path $base 'RFI_Desktop\_internal\python312.dll'))) {
    $base = Join-Path $ProgramRoot 'release_01508'
}
if (-not (Test-Path -LiteralPath (Join-Path $base 'RFI_Desktop\_internal\python312.dll'))) {
    throw 'Не найдена полная базовая версия 0.16.01 или 0.15.08. Сначала восстановите архив скриптом restore_backup.ps1.'
}
$archive = Join-Path (Split-Path $PSScriptRoot -Parent) 'updates\RFI_Desktop_0.16.02_Windows_x64.zip'
$manifest = Get-Content -LiteralPath ($archive + '.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant() -ne $manifest.sha256) { throw 'Архив обновления повреждён.' }
$staging = Join-Path $ProgramRoot ('_install_' + [guid]::NewGuid().ToString('N'))
Copy-Item -LiteralPath $base -Destination $staging -Recurse
Expand-Archive -LiteralPath $archive -DestinationPath $staging -Force
$bundle = Join-Path $staging 'RFI_Desktop'
$info = Get-Content -LiteralPath (Join-Path $bundle 'BUILD_INFO.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if ($info.version -ne $version) { throw 'Версия в архиве не соответствует установщику.' }
foreach ($file in $manifest.files) {
    $path = Join-Path $staging $file.path
    if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant() -ne $file.sha256) { throw ('Повреждён файл: ' + $file.path) }
}
# Rename within the same parent only after the complete release is verified.
$parent = [IO.Path]::GetFullPath($ProgramRoot).TrimEnd('\') + '\'
foreach($target in @($staging,$destination)) {
    if (-not ([IO.Path]::GetFullPath($target).StartsWith($parent,[StringComparison]::OrdinalIgnoreCase))) { throw 'Путь установки выходит за общую папку.' }
}
Move-Item -LiteralPath $staging -Destination $destination
Write-Output 'Версия 0.16.02 установлена. Откройте обычный ярлык RFI.'
