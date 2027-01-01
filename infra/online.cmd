@echo off
rem Double-click: opens ExamReady on this computer to phones anywhere, through a free Cloudflare account.
rem "online.cmd off" closes it again.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0online.ps1" %*
pause
