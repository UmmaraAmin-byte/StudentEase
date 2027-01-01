@echo off
rem Double-click: opens ExamReady on this computer to phones anywhere, through the free Tailscale.
rem "online.cmd off" closes it again.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0online.ps1" %*
pause
