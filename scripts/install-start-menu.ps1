# À relancer si le dossier du projet est déplacé. Aucun droit administrateur requis.
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonPath = Join-Path $projectRoot '.venv\Scripts\pythonw.exe'
$iconPath = Join-Path $projectRoot 'rloverlay\assets\rloverlay.ico'
if (!(Test-Path -LiteralPath $pythonPath)) {
    throw 'Lance run.bat une première fois pour créer le venv, puis relance ce script.'
}
if (!(Test-Path -LiteralPath $iconPath)) { throw "Icône introuvable : $iconPath" }
$programsPath = [Environment]::GetFolderPath('Programs')
$shortcutPath = Join-Path $programsPath 'RLOverlay.lnk'
if (Test-Path -LiteralPath $shortcutPath) {
    Copy-Item -LiteralPath $shortcutPath -Destination "$shortcutPath.backup-$(Get-Date -Format yyyyMMddHHmmssfff)"
}
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $pythonPath
$shortcut.Arguments = '-m rloverlay --settings'
$shortcut.WorkingDirectory = $projectRoot
$shortcut.IconLocation = "$iconPath,0"
$shortcut.Description = 'RLOverlay - overlay Rocket League'
$shortcut.Save()
Write-Output "Raccourci installé : $shortcutPath"
