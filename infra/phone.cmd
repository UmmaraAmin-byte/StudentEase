@echo off
rem Double-click: starts ExamReady for phones on the same Wi-Fi and shows the address to type.
rem "phone.cmd off" closes it to phones again.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0phone.ps1" %*
pause
