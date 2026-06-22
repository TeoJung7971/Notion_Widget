Option Explicit

Dim shell, fso, startupDir, shortcutPath

Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

startupDir = shell.SpecialFolders("Startup")
shortcutPath = fso.BuildPath(startupDir, "Notion Weekly Widget.lnk")

If fso.FileExists(shortcutPath) Then
    fso.DeleteFile shortcutPath, True
    WScript.Echo "Startup shortcut removed: " & shortcutPath
Else
    WScript.Echo "Startup shortcut was not installed."
End If
