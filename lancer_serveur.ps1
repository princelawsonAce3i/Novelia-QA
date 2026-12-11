# Démarre le service QA Auto sur CE PC uniquement (127.0.0.1), puis ouvre la page.
# Arrêt : Ctrl+C dans cette fenêtre.
$venv = Join-Path $env:USERPROFILE ".venvs\novelia-qa"
$python = Join-Path $venv "Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "Environnement absent. Création..."
    uv venv $venv
}
uv pip install --python $python -q -r (Join-Path $PSScriptRoot "requirements.txt")

$port = 8800
Push-Location $PSScriptRoot
try {
    Start-Job -ScriptBlock { param($p) Start-Sleep 3; Start-Process "http://127.0.0.1:$p" } -ArgumentList $port | Out-Null
    Write-Host "QA Auto : http://127.0.0.1:$port  (Ctrl+C pour arrêter)"
    & $python -m uvicorn qa_service.main:app --host 127.0.0.1 --port $port
} finally {
    Pop-Location
}
