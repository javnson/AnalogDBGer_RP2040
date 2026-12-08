param(
    [ValidateSet('fir','timer')][string]$Example = 'fir',
    [string]$Ware = 'C:/ti/c2000/C2000Ware_26_00_00_00',
    [string]$Cgt = 'C:/ti/ccs1281/ccs/tools/compiler/ti-cgt-c2000_22.6.1.LTS',
    [string]$SysConfig = 'C:/ti/ccs2100/ccs/utils/sysconfig_1.28.0/sysconfig_cli.bat'
)
$ErrorActionPreference = 'Stop'
$out = New-Item -Force -Type Directory "$PSScriptRoot/../../build/$Example"
$examples = "$Ware/driverlib/f28003x/examples"
$device = "$Ware/device_support/f28003x/common"
$driver = "$Ware/driverlib/f28003x/driverlib"
$src = @("$device/source/device.c", "$device/source/f28003x_codestartbranch.asm")
$flags = @('-v28','-ml','-mt','-g','--abi=eabi','--cla_support=cla2','--float_support=fpu32',
           '--gen_func_subsections=on','--define=DEBUG','--define=RAM',"-I$Cgt/include",
           "-I$device/include","-I$driver","-I$Ware")
$libs = @("$driver/ccs/Debug/driverlib.lib")
Push-Location $out
try {
    if ($Example -eq 'fir') {
        $base = "$examples/dsp/dsp_fpu_fir_filter_fpu32_f28003x"
        & $SysConfig --product "$Ware/.metadata/sdk.json" --compiler ccs --output syscfg "$base.syscfg"
        if ($LASTEXITCODE) { throw "SysConfig failed" }
        $flags += @("-I$examples/dsp",'-Isyscfg','--cmd_file=syscfg/board.opt','--cmd_file=syscfg/c2000ware_libraries.opt')
        $src += @("$base.c",'syscfg/board.c','syscfg/c2000ware_libraries.c')
        $libs += 'syscfg/c2000ware_libraries.cmd.genlibs'
        $linker = "$device/cmd/28003x_dsp_fpu_filter.cmd"
    } else {
        $src += "$examples/timer/timer_ex1_cputimers.c"
        $linker = "$device/cmd/28003x_generic_ram_lnk.cmd"
    }
    & "$Cgt/bin/cl2000.exe" @flags @src -z --rom_model --entry_point=code_start --stack_size=0x200 --heap_size=0x100 --define=RAM "--map_file=$Example.map" "--output_file=$Example.out" "-i$Cgt/lib" "-i$Ware" $linker @libs '--library=libc.a'
    if ($LASTEXITCODE) { throw "C28x build failed" }
} finally { Pop-Location }
