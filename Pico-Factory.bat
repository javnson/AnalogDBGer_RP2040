@echo off
setlocal
if not "%~1"=="" goto cli
python -X utf8 "%~dp0tools\editor.py"
if errorlevel 1 (
    pause
    exit /b 1
)
exit /b 0

:cli
python -X utf8 "%~dp0tools\build.py" %*
exit /b %errorlevel%
