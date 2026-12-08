param(
    [string]$Ware = 'C:/ti/c2000/C2000Ware_26_00_00_00',
    [string]$Cgt = 'C:/ti/ccs1281/ccs/tools/compiler/ti-cgt-c2000_22.6.1.LTS',
    [string]$SysConfig = 'C:/ti/ccs2100/ccs/utils/sysconfig_1.28.0/sysconfig_cli.bat'
)
& "$PSScriptRoot/build-examples.ps1" -Example fir @PSBoundParameters
