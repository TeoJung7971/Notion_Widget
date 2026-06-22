$ErrorActionPreference = "Stop"
$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$startupDir = [Environment]::GetFolderPath("Startup")
$shortcutPath = Join-Path $startupDir "Notion Weekly Widget.lnk"
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = Join-Path $env:SystemRoot "System32\wscript.exe"
$shortcut.Arguments = '"' + (Join-Path $projectDir "run_widget.vbs") + '"'
$shortcut.WorkingDirectory = $projectDir
$shortcut.Description = "Notion Weekly Journal desktop widget"
$shortcut.Save()
Write-Host "Startup shortcut created: $shortcutPath"
