[CmdletBinding()]
param(
    [string] $Dss = 'C:\ti\ccs1281\ccs\ccs_base\scripting\bin\dss.bat',
    [string] $ProbeSerial,
    [switch] $Operations
)

$ErrorActionPreference = 'Stop'
$config = Join-Path ([IO.Path]::GetTempPath()) ("f280039c-{0}.ccxml" -f [guid]::NewGuid())
try {
    [xml] $xml = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'reference.ccxml.in')
    $gel = $xml.SelectSingleNode("//cpu/property[@id='GEL File']")
    $gel.SetAttribute('Value', (Join-Path $PSScriptRoot 'reference.gel'))
    if ($ProbeSerial) {
        $connection = $xml.SelectSingleNode('//configuration/connection')
        $selection = $xml.CreateElement('property')
        $selection.SetAttribute('id', 'Debug Probe Selection')
        $selection.SetAttribute('Type', 'choicelist')
        $selection.SetAttribute('Value', '1')
        $choice = $xml.CreateElement('choice')
        $choice.SetAttribute('Name', 'Select by serial number')
        $choice.SetAttribute('value', '0')
        $number = $xml.CreateElement('property')
        $number.SetAttribute('id', '-- Enter the serial number')
        $number.SetAttribute('Type', 'stringfield')
        $number.SetAttribute('Value', $ProbeSerial)
        [void]$choice.AppendChild($number)
        [void]$selection.AppendChild($choice)
        [void]$connection.InsertBefore($selection, $connection.SelectSingleNode('platform'))
    }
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
