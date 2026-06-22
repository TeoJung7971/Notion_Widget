Option Explicit

Dim shell, fso, scriptDir, startupDir, shortcutPath, shortcut

Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
startupDir = shell.SpecialFolders("Startup")
shortcutPath = fso.BuildPath(startupDir, "Notion Weekly Widget.lnk")

Set shortcut = shell.CreateShortcut(shortcutPath)
shortcut.TargetPath = fso.BuildPath(shell.ExpandEnvironmentStrings("%SystemRoot%"), "System32\wscript.exe")
shortcut.Arguments = Chr(34) & fso.BuildPath(scriptDir, "run_widget.vbs") & Chr(34)
shortcut.WorkingDirectory = scriptDir
shortcut.Description = "Notion Weekly Journal desktop widget"
shortcut.Save

WScript.Echo "Startup shortcut created: " & shortcutPath
