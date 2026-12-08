[CmdletBinding()]
param([Parameter(Mandatory)][ValidatePattern('^[0-9A-Fa-f]{8}$')][string]$Serial,
      [string]$Python = 'python', [int]$Port = 3240,
      [ValidatePattern('^[0-9A-Fa-f]{4}$')][string]$Revision = '7933',
      [string]$Dll = (Join-Path $PSScriptRoot '../../build/al-cyusb.dll'))
$ErrorActionPreference = 'Stop'
$parent = "USB\VID_0451&PID_BEF3\$Serial"
$hardware = (Get-PnpDeviceProperty -InstanceId $parent -KeyName DEVPKEY_Device_HardwareIds).Data
if ($hardware -notcontains "USB\VID_0451&PID_BEF3&REV_$Revision") { throw "Expected Pico revision $Revision" }
$children = @(Get-PnpDevice -PresentOnly | Where-Object InstanceId -like 'USB\VID_0451&PID_BEF3&MI_03\*' | Where-Object {
    (Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName DEVPKEY_Device_Parent).Data -eq $parent
})
if ($children.Count -ne 1) { throw "Expected one AL-Link child of $parent" }
$id = $children[0].InstanceId
$service = (Get-PnpDeviceProperty -InstanceId $id -KeyName DEVPKEY_Device_Service).Data
if ($service -notin 'ANLOCYUSB','AnalogDBGerALLink') { throw "AL-Link child uses $service" }
$guid = (Get-ItemProperty -LiteralPath "HKLM:\SYSTEM\CurrentControlSet\Enum\$id\Device Parameters").DriverGUID
if ($guid -notin '{AE18AA60-7F6A-11D4-97DD-00010229B959}','{D9BA0E74-AF63-49C3-A452-1BA74C74ED26}') { throw "Unexpected DriverGUID $guid" }
$path = '\\?\' + $id.Replace('\','#') + '#' + $guid
& $Python "$PSScriptRoot/al-link-loopback.py" --serial $Serial --path $path --port $Port --dll $Dll
exit $LASTEXITCODE
