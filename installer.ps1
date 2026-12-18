# Installe Novelia QA sur ce PC : copie, Python et dépendances, raccourci sur le bureau. Aucun droit administrateur.
param(
    [string]$Dossier = (Join-Path $env:USERPROFILE "NoveliaQA"),
    [string]$Venv = (Join-Path $env:USERPROFILE ".venvs\novelia-qa"),
    [switch]$SansRaccourci
)
$ErrorActionPreference = "Stop"

Write-Host "1/4 Vérification du PC"
$chrome = @("$env:ProgramFiles", "${env:ProgramFiles(x86)}", "$env:LOCALAPPDATA") |
    ForEach-Object { Join-Path $_ "Google\Chrome\Application\chrome.exe" } | Where-Object { Test-Path $_ }
if (-not $chrome) { throw "Google Chrome est nécessaire : installe-le (https://www.google.com/chrome), puis relance." }
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { throw "Installe uv (https://docs.astral.sh/uv), puis relance." }
    Write-Host "    Installation de uv (il fournit Python)"
    winget install --id astral-sh.uv -e --source winget
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" + [Environment]::GetEnvironmentVariable("Path", "Machine")
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw "uv est installé, mais pas encore visible : ferme cette fenêtre, puis relance." }
}

Write-Host "2/4 Copie dans $Dossier"
if ((Resolve-Path $PSScriptRoot).Path -ne $Dossier) {
    New-Item -ItemType Directory -Force $Dossier | Out-Null
    Copy-Item (Join-Path $PSScriptRoot "*") $Dossier -Recurse -Force
}

Write-Host "3/4 Python et dépendances (quelques minutes la première fois)"
$python = Join-Path $Venv "Scripts\python.exe"
if (-not (Test-Path $python)) {
    uv venv $Venv --python 3.14
    if ($LASTEXITCODE -ne 0) { throw "Python n'a pas pu être installé." }
}
uv pip install --python $python -q -r (Join-Path $Dossier "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Les dépendances n'ont pas pu être installées : vérifie la connexion internet." }

Write-Host "4/4 Raccourci"
if (-not $SansRaccourci) {
    $r = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "Novelia QA.lnk"))
    $r.TargetPath = "powershell.exe"
    $r.Arguments = "-ExecutionPolicy Bypass -File `"$(Join-Path $Dossier 'lancer_serveur.ps1')`""
    $r.WorkingDirectory = $Dossier
    $r.Save()
}
Write-Host "Installation terminée. Double-clique sur « Novelia QA » sur le bureau."
if (-not (Get-Command opencode -ErrorAction SilentlyContinue)) {
    Write-Host "L'écriture de tests par l'IA demande en plus Node.js et OpenCode (npm install -g opencode-ai). Le reste marche sans."
}
