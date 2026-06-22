$shortcutPath = Join-Path ([Environment]::GetFolderPath("Startup")) "Notion Weekly Widget.lnk"
if (Test-Path -LiteralPath $shortcutPath) {
    Remove-Item -LiteralPath $shortcutPath
    Write-Host "Startup shortcut removed."
} else {
    Write-Host "Startup shortcut was not installed."
}
