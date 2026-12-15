@echo off
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0scripts\local-launch.ps1" stop
if errorlevel 1 pause
