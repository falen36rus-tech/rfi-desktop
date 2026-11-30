$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$test = Join-Path $root ('output\qa\install-' + [guid]::NewGuid().ToString('N'))
$base = Join-Path $test 'release_01508\RFI_Desktop'
New-Item -ItemType Directory -Path (Join-Path $base '_internal'),(Join-Path $base 'reference') -Force | Out-Null
[IO.File]::WriteAllText((Join-Path $base '_internal\python312.dll'), 'test runtime sentinel')
[IO.File]::WriteAllText((Join-Path $base 'reference\custom.txt'), 'keep user references')
& (Join-Path $root 'scripts\install_latest_release.ps1') -ProgramRoot $test
$bundle = Join-Path $test 'release_01602\RFI_Desktop'
$info = Get-Content -LiteralPath (Join-Path $bundle 'BUILD_INFO.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if ($info.version -ne '0.16.02') { throw 'Wrong installed version' }
if ([IO.File]::ReadAllText((Join-Path $bundle 'reference\custom.txt')) -ne 'keep user references') { throw 'Reference lost' }
if ([IO.File]::ReadAllText((Join-Path $base 'reference\custom.txt')) -ne 'keep user references') { throw 'Original base modified' }
$blocked = $false
try { & (Join-Path $root 'scripts\install_latest_release.ps1') -ProgramRoot $test } catch { $blocked = $true }
if (-not $blocked) { throw 'Existing release was not protected' }
Write-Output 'PASS: latest release installed with verified hashes, base and references preserved, existing release protected'
