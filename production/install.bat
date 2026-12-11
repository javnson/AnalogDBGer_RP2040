@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0"
fltmc >nul 2>&1 || (echo Run install.bat as administrator. & exit /b 1)
if not exist "product.ini" exit /b 2
if not exist "engine\ProbeMapper.exe" exit /b 2
set "dest=%ProgramFiles%\AnalogDBGer"
"engine\ProbeMapper.exe" --check-policy "%~dp0product.ini" "%dest%\policies" || goto :fail
if not exist "%ProgramFiles%\USBip\usbip.exe" (
  start "" /wait "dependencies\usbip-certified.exe" /VERYSILENT /NORESTART /TYPE=compact
  if errorlevel 1 goto :fail
)
for %%I in ("dependencies\anlogic\anlocyusb.inf" "dependencies\ti\xds110_debug.inf") do (
  call :driver "%%~I"
  if errorlevel 1 goto :fail
)
sc.exe query AnalogDBGer >nul 2>&1
if not errorlevel 1 (
  sc.exe stop AnalogDBGer >nul 2>&1
  call :waitstop
  if errorlevel 1 goto :fail
)
if not exist "%dest%\policies" mkdir "%dest%\policies" || goto :fail
xcopy /e /i /q /y "engine" "%dest%\engine" >nul || goto :fail
copy /y "ProbeService.exe" "%dest%\" >nul || goto :fail
copy /y "ProbeService.xml" "%dest%\" >nul || goto :fail
if exist "ProbePanel.exe" copy /y "ProbePanel.exe" "%dest%\" >nul || goto :fail
"%dest%\engine\ProbeMapper.exe" --install-policy "%~dp0product.ini" "%dest%\policies" || goto :fail
sc.exe query AnalogDBGer >nul 2>&1
if errorlevel 1 (
  sc.exe create AnalogDBGer binPath= "\"%dest%\ProbeService.exe\"" start= auto DisplayName= "AnalogDBGer Probe Mapping" || goto :fail
)
sc.exe failure AnalogDBGer reset= 120 actions= restart/5000/restart/15000/restart/30000 >nul || goto :fail
sc.exe start AnalogDBGer || goto :fail
echo Installed. The service starts automatically.
exit /b 0

:driver
"%SystemRoot%\System32\pnputil.exe" /add-driver "%~1" /install
set "rc=%errorlevel%"
if "%rc%"=="0" exit /b 0
if "%rc%"=="259" exit /b 0
if "%rc%"=="3010" exit /b 0
exit /b 1

:waitstop
for /l %%N in (1,1,30) do (
  sc.exe query AnalogDBGer | findstr /R /C:": *1  " >nul && exit /b 0
  ping -n 2 127.0.0.1 >nul
)
exit /b 1

:fail
echo Installation failed. See the preceding command output.
exit /b 1
