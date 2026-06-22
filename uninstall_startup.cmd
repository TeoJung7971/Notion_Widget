@echo off
setlocal
cscript.exe //nologo "%~dp0uninstall_startup.vbs"
if errorlevel 1 exit /b %errorlevel%
endlocal
