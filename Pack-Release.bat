@echo off
setlocal
python -X utf8 "%~dp0tools\pack.py"
exit /b %errorlevel%
