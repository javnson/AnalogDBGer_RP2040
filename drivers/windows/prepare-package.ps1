[CmdletBinding()]
param(
    [string]$VendorSys = "$env:SystemRoot\System32\drivers\anlocyusb.sys",
    [string]$Inf2Cat = 'Inf2Cat.exe',
    [string]$OutputDirectory = (Join-Path $PSScriptRoot '..\..\build\driver-package')
)

$ErrorActionPreference = 'Stop'
$catalogTool = (Get-Command $Inf2Cat -CommandType Application).Source
$expected = 'A55F820EC953E491779AF40CBD916E658AB547D061E434ADCDD94D8A7AF7C934'
if ((Get-FileHash -LiteralPath $VendorSys -Algorithm SHA256).Hash -ne $expected) {
    throw "Expected the validated x64 Anlogic 1.2.3.20 binary with SHA-256 $expected."
}
if ((Test-Path -LiteralPath $OutputDirectory) -and (Get-ChildItem -LiteralPath $OutputDirectory -Force)) {
    throw 'Choose an empty output directory to preserve existing packages and signatures.'
}
$outDir = (New-Item -ItemType Directory -Path $OutputDirectory -Force).FullName
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'pico-dual.inf') -Destination $outDir
Copy-Item -LiteralPath $VendorSys -Destination (Join-Path $outDir 'anlocyusb.sys')
& $catalogTool "/driver:$outDir" '/os:10_RS3_X64,10_VB_X64,10_GE_X64' /uselocaltime
if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath (Join-Path $outDir 'pico-dual.cat'))) {
    throw "Inf2Cat failed (exit $LASTEXITCODE)."
}
Write-Output "Prepared package in $outDir. The generated catalog still requires a suitable signature."
