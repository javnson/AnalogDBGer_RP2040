[CmdletBinding()]
param(
    [Parameter(Mandatory)] [string] $Port,
    [switch] $Diagnostics,
    [switch] $ReturnToFlash
)

$ErrorActionPreference = 'Stop'
$device = [IO.Ports.SerialPort]::new($Port, 115200)
$device.DtrEnable = $true
$device.ReadTimeout = 3000
$checked = $false
try {
    $device.Open()
    $device.Write('?')
    $banner = $device.ReadLine().Trim()
    if ($banner -notin @('C2000_SCAN GP14=TCK GP15=TMS GP12=TDI GP13=TDO',
                         'C2000_SCAN GP10=TCK GP11=TMS GP12=TDI GP13=TDO')) {
        throw "Unexpected firmware on $Port."
    }
    $checked = $true
    $banner
    $commands = @('i')
    if ($Diagnostics) { $commands += 'd' }
    $matchesFamily = 0
    $markers = 0
    $explicitId = $false
    $bypass = $false
    foreach ($command in $commands) {
        $device.Write($command)
        do {
            $line = $device.ReadLine().Trim()
            $line
            if ($command -eq 'i' -and $line -match '^half_us=\d+ marker=([0-9a-f]{8}) dr=([0-9a-f]{8}) ([0-9a-f]{8}) ') {
                $code = [convert]::ToUInt32($Matches[2],16)
                if ($Matches[1] -eq $Matches[3]) { $markers++ }
                if (($code -band 0x0fffffff) -eq 0x0bb7902f) { $matchesFamily++ }
            }
            if ($line -match '^mode=explicit-ID .*marker=596ac3e1 dr=0bb7902f 596ac3e1 ') { $explicitId = $true }
            if ($line -match '^mode=BYPASS .*marker=596ac3e1 dr=b2d587c2 00000000 ') { $bypass = $true }
        } until ($line -eq 'END')
    }
    if ($matchesFamily -ne 3) { throw "Expected three F28003x family IDCODE responses, got $matchesFamily." }
    if ($Diagnostics -and ($markers -ne 3 -or !$explicitId -or !$bypass)) {
        throw "Four-wire test failed: markers=$markers/3, explicit ID=$explicitId, BYPASS=$bypass."
    }
} finally {
    try {
        if ($ReturnToFlash -and $checked) { $device.Write('r') }
    } finally { $device.Dispose() }
}
