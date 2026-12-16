@echo off
setlocal
set "action=start"
if /I "%~1"=="stop" set "action=stop"
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0scripts\radmin.ps1" %action%
if errorlevel 1 pause
