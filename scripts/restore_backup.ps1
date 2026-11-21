[CmdletBinding()]
param(
    [string]$Destination,
    [switch]$VerifyOnly
)
$ErrorActionPreference = 'Stop'
$repository = Split-Path $PSScriptRoot -Parent
$payload = Join-Path $repository 'payload'
if (-not $Destination) { $Destination = $repository }
$manifest = Get-Content -LiteralPath (Join-Path $payload 'manifest.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$destinationRoot = [IO.Path]::GetFullPath($Destination).TrimEnd('\') + '\'
$output = Join-Path $repository 'output\recovery'
New-Item -ItemType Directory -Force -Path $output | Out-Null
$archivePath = Join-Path $output $manifest.archive

foreach ($part in $manifest.parts) {
    $file = Join-Path $payload $part.name
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing recovery part: $($part.name)" }
    if ((Get-Item -LiteralPath $file).Length -ne $part.size -or
        (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant() -ne $part.sha256) {
        throw "Recovery part is damaged: $($part.name)"
    }
}
$joined = [IO.File]::Create($archivePath)
try {
    foreach ($part in $manifest.parts) {
        $stream = [IO.File]::OpenRead((Join-Path $payload $part.name))
        try { $stream.CopyTo($joined) } finally { $stream.Dispose() }
    }
}
finally { $joined.Dispose() }
if ((Get-FileHash -LiteralPath $archivePath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $manifest.archive_sha256) {
    throw 'Recovery archive hash does not match'
}

Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = [IO.Compression.ZipFile]::OpenRead($archivePath)
try {
    $expected = @{}
    foreach ($file in $manifest.files) { $expected[$file.path] = $file }
    if ($archive.Entries.Count -ne $expected.Count) { throw 'Archive file count does not match' }

    foreach ($entry in $archive.Entries) {
        $file = $expected[$entry.FullName]
        if ($null -eq $file) { throw "Unexpected archive entry: $($entry.FullName)" }
        $target = [IO.Path]::GetFullPath((Join-Path $destinationRoot $entry.FullName))
        if (-not $target.StartsWith($destinationRoot, [StringComparison]::OrdinalIgnoreCase)) {
            throw 'Archive entry is outside the restoration directory'
        }
        $hash = [Security.Cryptography.SHA256]::Create()
        $stream = $entry.Open()
        try { $digest = [BitConverter]::ToString($hash.ComputeHash($stream)).Replace('-', '').ToLowerInvariant() }
        finally { $stream.Dispose(); $hash.Dispose() }
        if ($digest -ne $file.sha256 -or $entry.Length -ne $file.size) {
            throw "Archive entry is damaged: $($entry.FullName)"
        }
        if (-not $VerifyOnly -and (Test-Path -LiteralPath $target) -and
            (Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash.ToLowerInvariant() -ne $file.sha256) {
            throw "Destination contains a different file: $target. Choose an empty destination."
        }
    }
    if (-not $VerifyOnly) {
        foreach ($entry in $archive.Entries) {
            $target = [IO.Path]::GetFullPath((Join-Path $destinationRoot $entry.FullName))
            if (Test-Path -LiteralPath $target -PathType Leaf) { continue }
            New-Item -ItemType Directory -Force -Path (Split-Path $target -Parent) | Out-Null
            $stream = $entry.Open()
            $file = [IO.File]::Create($target)
            try { $stream.CopyTo($file) } finally { $file.Dispose(); $stream.Dispose() }
        }
    }
}
finally { $archive.Dispose() }
if ($VerifyOnly) { Write-Host "Verified recovery version $($manifest.version): $($manifest.files.Count) files." }
else { Write-Host "Restored version $($manifest.version) to $destinationRoot" }
