[CmdletBinding()]
param(
    [string] $Dss = 'C:\ti\ccs1281\ccs\ccs_base\scripting\bin\dss.bat',
    [switch] $Operations
)

$ErrorActionPreference = 'Stop'
$config = Join-Path ([IO.Path]::GetTempPath()) ("f280039c-{0}.ccxml" -f [guid]::NewGuid())
try {
    [xml] $xml = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'reference.ccxml.in')
    $gel = $xml.SelectSingleNode("//cpu/property[@id='GEL File']")
    $gel.SetAttribute('Value', (Join-Path $PSScriptRoot 'reference.gel'))
    $xml.Save($config)

    $script = if ($Operations) { 'operations-dss.js' } else { 'read-dss.js' }
    $result = & $Dss (Join-Path $PSScriptRoot $script) $config
    $result | Out-Host
    if ($LASTEXITCODE -ne 0 -or -not ($result -match 'Completed reference read')) {
        throw 'CCS did not complete the reference read.'
    }
} finally {
    if (Test-Path -LiteralPath $config) { Remove-Item -LiteralPath $config }
}
