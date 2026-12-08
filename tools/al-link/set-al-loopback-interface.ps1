# Run elevated to give the physical backend a separate CyUSB interface GUID.
[CmdletBinding()]
param([Parameter(Mandatory)][ValidatePattern('^[0-9A-Fa-f]{8}$')][string]$Serial,
      [switch]$Restore)
$ErrorActionPreference = 'Stop'
$parent = "USB\VID_0451&PID_BEF3\$Serial"
$ids = (Get-PnpDeviceProperty -InstanceId $parent -KeyName DEVPKEY_Device_HardwareIds).Data
if ($ids -notcontains 'USB\VID_0451&PID_BEF3&REV_7933') { throw 'Expected the TRIPLE Pico' }
$children = @(Get-PnpDevice -PresentOnly | Where-Object InstanceId -like 'USB\VID_0451&PID_BEF3&MI_03\*' | Where-Object {
    (Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName DEVPKEY_Device_Parent).Data -eq $parent
})
if ($children.Count -ne 1) { throw 'AL-Link interface missing or ambiguous' }
$id = $children[0].InstanceId
$service = (Get-PnpDeviceProperty -InstanceId $id -KeyName DEVPKEY_Device_Service).Data
if ($service -notin 'ANLOCYUSB','AnalogDBGerALLink') { throw "Unexpected service $service" }
$path = "HKLM:\SYSTEM\CurrentControlSet\Enum\$id\Device Parameters"
$vendor = '{AE18AA60-7F6A-11D4-97DD-00010229B959}'
$backend = '{D9BA0E74-AF63-49C3-A452-1BA74C74ED26}'
$old = (Get-ItemProperty -LiteralPath $path).DriverGUID
if ($old -notin $vendor,$backend) { throw "Unexpected DriverGUID $old" }
$guid = if ($Restore) { $vendor } else { $backend }
if ($old -ne $guid) {
    Set-ItemProperty -LiteralPath $path -Name DriverGUID -Value $guid
    pnputil /restart-device "$id"
    if ($LASTEXITCODE) {
        Set-ItemProperty -LiteralPath $path -Name DriverGUID -Value $old
        throw 'Could not restart the physical AL-Link interface'
    }
}
Write-Output "$id $guid"
