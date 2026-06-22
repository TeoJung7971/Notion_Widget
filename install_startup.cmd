@echo off
setlocal
cscript.exe //nologo "%~dp0install_startup.vbs"
if errorlevel 1 exit /b %errorlevel%
endlocal
