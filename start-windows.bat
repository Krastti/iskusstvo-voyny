@echo off
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0scripts\local-launch.ps1" start
if errorlevel 1 pause
