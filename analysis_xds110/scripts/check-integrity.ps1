[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-zA-Z0-9]{8}$')][string]$Serial,
    [string]$BoardData = "$env:LOCALAPPDATA/Texas Instruments/CCS/ccs1281/0/0/BrdDat/testBoard.dat",
    [string]$Dbgjtag = 'C:/ti/ccs1281/ccs/ccs_base/common/uscif/dbgjtag.exe'
)
# Derive a serial-pinned copy from CCS's configured four-wire Test Connection.
$ErrorActionPreference = 'Stop'
$config = [IO.File]::ReadAllText((Resolve-Path -LiteralPath $BoardData))
if (([regex]::Matches($config,'(?m)^\s*pod_serial=[^\r\n]+')).Count -ne 1) {
    throw 'Select a probe by serial in the CCS configuration and generate board data first'
}
$tempFile = [IO.Path]::GetTempFileName()
try {
    $config = [regex]::Replace($config,'(?m)^(\s*pod_serial=)[^\r\n]+',('${1}' + $Serial))
    [IO.File]::WriteAllText($tempFile,$config,[Text.Encoding]::ASCII)
    "Probe serial $Serial"
    foreach ($name in 'integrity','pathlength','brokenpath') {
        "## -S $name"
        $lines = & $Dbgjtag -f $tempFile -rv -o -S $name
        $code = $LASTEXITCODE
        $lines
        $passed = @($lines | Select-String 'succeeded')
        if ($name -eq 'pathlength' -and
            (!($lines -match 'IR instruction path-length is 6 bits') -or
             !($lines -match 'DR bypass path-length is 1 bits'))) {
            throw "Unexpected F280039C scan chain on $Serial"
        }
        if ($code -ne 0 -or $passed.Count -lt 2 -or ($lines -match 'An error has occurred')) {
            throw "dbgjtag $name failed on $Serial (exit $code)"
        }
    }
} finally {
    Remove-Item -LiteralPath $tempFile
}
