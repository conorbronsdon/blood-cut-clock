# Exercise the wrapper with the real compiler and disposable package copies.
param([Parameter(Mandatory)][string]$Compiler)
$ErrorActionPreference = 'Stop'
$compilerPath = (Get-Item -LiteralPath $Compiler).FullName
$fixture = Join-Path ([IO.Path]::GetTempPath()) ('blood fixture ' + [guid]::NewGuid().ToString('N'))
$hostPath = (Get-Process -Id $PID).Path
$repo = Join-Path $PSScriptRoot '..\..'
New-Item -ItemType Directory -Path $fixture | Out-Null
function Assert-Probe([string]$Match, [bool]$Success) {
    $ErrorActionPreference = "Continue"
    $output = & $hostPath -NoProfile -NonInteractive -File "$PSScriptRoot\smoke.ps1" -Root $fixture -Compiler $compilerPath -CheckOnly 2>&1
    $ErrorActionPreference = "Stop"
    if (($LASTEXITCODE -eq 0) -ne $Success -or ($output | Out-String) -notmatch $Match) {
        throw "Expected $Match, got $output"
    }
}
try {
    foreach ($file in 'main.blood','package.blood') {
        Copy-Item -LiteralPath (Join-Path $repo $file) -Destination $fixture
    }
    Assert-Probe 'Passed 1 package' $true
    if (@(Get-ChildItem -LiteralPath $fixture -Force).Count -ne 2) { throw 'Modified source' }
    New-Item -ItemType Directory -Path (Join-Path $fixture 'tools\validators\caption') -Force | Out-Null
    Assert-Probe 'caption missing main.blood' $false
    Set-Content -LiteralPath (Join-Path $fixture 'main.blood') -Value 'this is invalid' -Encoding ASCII
    Assert-Probe 'cut-clock failed check' $false
} finally {
    $actual = (Get-Item -LiteralPath $fixture).FullName
    if ($actual -ne [IO.Path]::GetFullPath($fixture)) { throw 'Unexpected test directory' }
    Remove-Item -LiteralPath $actual -Recurse -Force
}

# The last child deliberately fails. Do not leak its exit code to the CI shell.
Write-Host 'All harness controls passed'
exit 0
