# Windows PowerShell 5.1 or PowerShell 7. Run as a script, not dot-sourced.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Compiler,
    [string]$Root = (Join-Path $PSScriptRoot '..\..'),
    [switch]$CheckOnly
)
Set-StrictMode -Version 2
$ErrorActionPreference = 'Stop'
$exe = (Get-Item -LiteralPath $Compiler).FullName
$rootDir = (Get-Item -LiteralPath $Root).FullName
$version = & $exe --version
if ($LASTEXITCODE -ne 0 -or "$version" -notmatch '^blood 0\.0\.26( |$)') { throw 'Expected Blood 0.0.26' }

$packages = [ordered]@{'cut-clock' = '.'}
foreach ($tool in 'chapters','timeline') {
    if (Test-Path -LiteralPath (Join-Path $rootDir "tools\$tool")) {
        $packages[$tool] = "tools\$tool"
    }
}
if (Test-Path -LiteralPath (Join-Path $rootDir 'tools\validators')) {
    foreach ($tool in 'caption','clip','audio','podcast','sponsor') {
        $packages[$tool] = "tools\validators\$tool"
    }
}
$scratch = Join-Path ([IO.Path]::GetTempPath()) ('blood-smoke-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $scratch | Out-Null
try {
    foreach ($tool in $packages.Keys) {
        Write-Host "Checking $tool"
        $src = Join-Path $rootDir $packages[$tool]
        $dest = Join-Path $scratch $tool
        New-Item -ItemType Directory -Path $dest | Out-Null
        foreach ($file in 'main.blood','package.blood') {
            if (-not (Test-Path -LiteralPath (Join-Path $src $file) -PathType Leaf)) {
                throw "$tool missing $file"
            }
        }
        Get-ChildItem -LiteralPath $src -Filter '*.blood' -File | Copy-Item -Destination $dest
        Push-Location -LiteralPath $dest
        try {
            foreach ($step in 'check','lint') {
                & $exe $step
                if ($LASTEXITCODE -ne 0) { throw "$tool failed $step" }
            }
            if (-not $CheckOnly) {
                & $exe build -o smoke.exe
                if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath '.\smoke.exe' -PathType Leaf)) {
                    throw "$tool build failed"
                }
            }
        } finally {
            Pop-Location
        }
    }
    Write-Host "Passed $($packages.Count) package(s)"
} finally {
    $actual = (Get-Item -LiteralPath $scratch).FullName
    if ($actual -ne [IO.Path]::GetFullPath($scratch)) { throw 'Unexpected temporary directory' }
    Remove-Item -LiteralPath $actual -Recurse -Force
}
