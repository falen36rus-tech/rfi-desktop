@echo off
setlocal
set "RFI_LAUNCHER_ROOT=%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -Command "& ([scriptblock]::Create(([IO.File]::ReadAllText((Join-Path $env:RFI_LAUNCHER_ROOT 'start.bat'), [Text.Encoding]::UTF8) -split '(?m)^# POWERSHELL\r?$', 2)[1]))"
if errorlevel 1 (
  pause
  exit /b 1
)
exit /b 0
# POWERSHELL
$ErrorActionPreference = 'Stop'
$root = $env:RFI_LAUNCHER_ROOT

try {
    $releases = foreach ($folder in Get-ChildItem -LiteralPath $root -Directory -Filter 'release_*') {
        $executable = Join-Path $folder.FullName 'RFI_Desktop\RFI_Desktop.exe'
        if (-not (Test-Path -LiteralPath $executable -PathType Leaf)) {
            continue
        }

        $version = $null
        $metadata = Join-Path $folder.FullName 'RFI_Desktop\BUILD_INFO.json'
        if (Test-Path -LiteralPath $metadata -PathType Leaf) {
            try {
                $info = Get-Content -LiteralPath $metadata -Raw -Encoding UTF8 | ConvertFrom-Json
                if ($info.version -match '^\d+\.\d+(?:\.\d+){0,2}$') {
                    $version = [version]$info.version
                }
            }
            catch {
                $version = $null
            }
        }
        if ($null -eq $version) {
            if ($folder.Name -match '^release_(\d)(\d{2})(\d{2,})$') {
                $version = [version]::new([int]$Matches[1], [int]$Matches[2], [int]$Matches[3])
            }
            elseif ($folder.Name -match '^release_(\d+\.\d+(?:\.\d+){0,2})$') {
                $version = [version]$Matches[1]
            }
            elseif ($folder.Name -match '^release_(\d{1,2})$') {
                $version = [version]::new(0, [int]$Matches[1], 0)
            }
        }
        if ($null -ne $version) {
            [pscustomobject]@{ Version = $version; Path = $executable }
        }
    }

    $latest = $releases | Sort-Object -Property Version, Path -Descending | Select-Object -First 1
    if ($latest) {
        Start-Process -FilePath $latest.Path -WorkingDirectory $root -WindowStyle Hidden
    }
    else {
        $fallback = @('release\RFI_Desktop\RFI_Desktop.exe', 'dist\RFI_Desktop\RFI_Desktop.exe') |
            ForEach-Object { Join-Path $root $_ } |
            Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } |
            Select-Object -First 1
        if ($fallback) {
            Start-Process -FilePath $fallback -WorkingDirectory $root -WindowStyle Hidden
        }
        else {
            $python = Join-Path $root '.venv\Scripts\python.exe'
            $source = Join-Path $root 'run_app.py'
            if (-not (Test-Path -LiteralPath $python -PathType Leaf) -or
                -not (Test-Path -LiteralPath $source -PathType Leaf)) {
                throw 'Релиз RFI не найден. Поместите папку release_... рядом со start.bat.'
            }
            Start-Process -FilePath $python -ArgumentList '"run_app.py"' -WorkingDirectory $root -WindowStyle Hidden
        }
    }
}
catch {
    [Console]::Error.WriteLine('Не удалось запустить RFI. ' + $_.Exception.Message)
    exit 1
}
