[CmdletBinding()]
param([string]$DestinationDirectory, [string]$LauncherDirectory, [switch]$NoMessage)
$ErrorActionPreference = 'Stop'
try {
    $root = $PSScriptRoot
    # Store a UNC target even when the installer was opened through a drive letter.
    if ($root -match '^([A-Za-z]):\\') {
        $drive = Get-PSDrive -Name $Matches[1] -ErrorAction SilentlyContinue
        if ($drive.DisplayRoot -and $drive.DisplayRoot.StartsWith('\\')) {
            $root = $drive.DisplayRoot.TrimEnd('\') + $root.Substring(2)
        }
    }
    $launcher = Join-Path $root 'RFI.exe'
    if (-not (Test-Path -LiteralPath $launcher -PathType Leaf)) {
        throw 'Рядом с установщиком отсутствует RFI.exe. Обратитесь к ответственному за программу.'
    }
    if (-not $DestinationDirectory) {
        $DestinationDirectory = [Environment]::GetFolderPath('DesktopDirectory')
    }
    if (-not $LauncherDirectory) {
        $LauncherDirectory = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'RFI Desktop\Launcher'
    }
    New-Item -ItemType Directory -Force -Path $LauncherDirectory | Out-Null
    $localLauncher = Join-Path $LauncherDirectory 'RFI.exe'
    Copy-Item -LiteralPath $launcher -Destination $localLauncher -Force
    [IO.File]::WriteAllText((Join-Path $LauncherDirectory 'server.txt'), $root, [Text.Encoding]::UTF8)
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut((Join-Path $DestinationDirectory 'Рабочая область RFI.lnk'))
    $shortcut.TargetPath = $localLauncher
    $shortcut.WorkingDirectory = $LauncherDirectory
    $shortcut.IconLocation = "$localLauncher,0"
    $shortcut.Description = 'Открыть последнюю версию RFI из общей папки'
    $shortcut.Save()
    if (-not $NoMessage) {
        Add-Type -AssemblyName System.Windows.Forms
        [System.Windows.Forms.MessageBox]::Show('Ярлык «Рабочая область RFI» создан на рабочем столе. При обновлениях программы менять его не нужно.', 'RFI') | Out-Null
    }
}
catch {
    if ($NoMessage) { throw }
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.MessageBox]::Show(('Не удалось создать ярлык. ' + $_.Exception.Message), 'RFI') | Out-Null
    exit 1
}
