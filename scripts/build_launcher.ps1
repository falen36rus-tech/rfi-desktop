$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
& $compiler /nologo /target:winexe /optimize+ "/win32icon:$root\assets\app_icon.ico" /reference:System.Windows.Forms.dll /reference:System.Web.Extensions.dll "/out:$root\RFI.exe" "$PSScriptRoot\launcher\RfiLauncher.cs"
if ($LASTEXITCODE -ne 0) { throw 'Не удалось собрать запускатель RFI' }
