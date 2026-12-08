param(
    [string]$Ware = 'C:/ti/c2000/C2000Ware_26_00_00_00',
    [string]$Cgt = 'C:/ti/ccs1281/ccs/tools/compiler/ti-cgt-c2000_22.6.1.LTS',
    [string]$SysConfig = 'C:/ti/ccs2100/ccs/utils/sysconfig_1.28.0/sysconfig_cli.bat'
)
$ErrorActionPreference = 'Stop'
$out = New-Item -Force -Type Directory "$PSScriptRoot/../../build/fir"
$dsp = "$Ware/driverlib/f28003x/examples/dsp"
$device = "$Ware/device_support/f28003x/common"
$driver = "$Ware/driverlib/f28003x/driverlib"
$name = 'dsp_fpu_fir_filter_fpu32_f28003x'
Push-Location $out
try {
    & $SysConfig --product "$Ware/.metadata/sdk.json" --compiler ccs --output syscfg "$dsp/$name.syscfg"
    if ($LASTEXITCODE) { throw "SysConfig failed" }
    $src = @("$dsp/$name.c", "$device/source/device.c", "$device/source/f28003x_codestartbranch.asm",
             'syscfg/board.c', 'syscfg/c2000ware_libraries.c')
    & "$Cgt/bin/cl2000.exe" -v28 -ml -mt -g --abi=eabi --cla_support=cla2 --float_support=fpu32 --gen_func_subsections=on --define=DEBUG --define=RAM --cmd_file=syscfg/board.opt --cmd_file=syscfg/c2000ware_libraries.opt "-I$Cgt/include" "-I$dsp" "-I$device/include" "-I$driver" "-I$Ware" -Isyscfg @src -z --rom_model --entry_point=code_start --stack_size=0x200 --heap_size=0x100 --define=RAM '--map_file=fir.map' '--output_file=fir.out' "-i$Cgt/lib" "-i$Ware" "$device/cmd/28003x_dsp_fpu_filter.cmd" "$driver/ccs/Debug/driverlib.lib" syscfg/c2000ware_libraries.cmd.genlibs '--library=libc.a'
    if ($LASTEXITCODE) { throw "C28x build failed" }
} finally { Pop-Location }
