$ErrorActionPreference = 'Stop'
$project = Split-Path $PSScriptRoot -Parent
[Reflection.Assembly]::LoadFrom((Join-Path $project 'RFI.exe')) | Out-Null
$folder = Join-Path $project ('output\qa\launcher-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $folder | Out-Null
function Add-Release($name, $version, $complete = $true) {
    $app = Join-Path $folder ($name + '\RFI_Desktop')
    New-Item -ItemType Directory -Path (Join-Path $app '_internal\PySide6\plugins\platforms') -Force | Out-Null
    [IO.File]::WriteAllText((Join-Path $app 'BUILD_INFO.json'), ('{"version":"' + $version + '"}'))
    [IO.File]::WriteAllText((Join-Path $app 'RFI_Desktop.exe'), 'test')
    if ($complete) {
        [IO.File]::WriteAllText((Join-Path $app '_internal\python312.dll'), 'test')
        [IO.File]::WriteAllText((Join-Path $app '_internal\PySide6\plugins\platforms\qwindows.dll'), 'test')
    }
}
Add-Release 'release_01509' '0.15.09'
Add-Release 'release_01510' '0.15.10'
Add-Release 'release_99999' '99.99.99' $false
Add-Release 'release_invalid' 'not-a-version'
$actual = [RfiLauncher]::SelectLatest($folder)
if ($actual -notlike '*release_01510\RFI_Desktop\RFI_Desktop.exe') { throw $actual }
Add-Release 'release_01601' '0.16.01'
if ([RfiLauncher]::SelectLatest($folder) -notlike '*release_01601\RFI_Desktop\RFI_Desktop.exe') { throw 'New release not selected' }
$empty = Join-Path $folder 'empty'
New-Item -ItemType Directory -Path $empty | Out-Null
$failed = $false
try { [RfiLauncher]::SelectLatest($empty) | Out-Null } catch { $failed = $true }
if (-not $failed) { throw 'Empty directory must report no release' }
$localLauncher = Join-Path $folder 'local-launcher'
& (Join-Path $project 'install_rfi_shortcut.ps1') -DestinationDirectory $folder -LauncherDirectory $localLauncher -NoMessage
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut((Join-Path $folder 'Рабочая область RFI.lnk'))
if ($link.TargetPath -ne (Join-Path $localLauncher 'RFI.exe')) { throw $link.TargetPath }
if ($link.IconLocation -ne ((Join-Path $localLauncher 'RFI.exe') + ',0')) { throw 'Shortcut icon differs' }
if ([IO.File]::ReadAllText((Join-Path $localLauncher 'server.txt')).Trim() -ne $project) { throw 'Server setting differs' }
if ([RfiLauncher]::SelectLatest($project) -notlike '*release_01510\RFI_Desktop\RFI_Desktop.exe') { throw 'Actual release selection failed' }
Write-Output 'PASS: numeric version order, newly added release, incomplete/invalid folders, empty folder, shortcut target and icon, actual current release'
