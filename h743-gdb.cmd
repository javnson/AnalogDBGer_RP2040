@echo off
setlocal
set "python=%~dp0.venv\Scripts\python.exe"
if not exist "%python%" (
    echo Install the Python environment as described in README.md.
    exit /b 1
)
"%python%" "%~dp0host\pico_pyocd.py" gdbserver -W -u picodual: -t stm32h743xx -M attach -f 1000000 -p 3333 %*
exit /b %errorlevel%
