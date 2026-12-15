# Lance les tests Novelia QA dans Google Chrome (visible).
# Exemples :
#   .\lancer_tests.ps1                      -> tous les tests
#   .\lancer_tests.ps1 -m "not connexion"   -> seulement ceux sans compte
#   .\lancer_tests.ps1 tests\generique\test_02_exploration.py --slowmo 800
$python = Join-Path $env:USERPROFILE ".venvs\novelia-qa\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "Environnement absent. Création..."
    uv venv (Join-Path $env:USERPROFILE ".venvs\novelia-qa")
    uv pip install --python $python -r (Join-Path $PSScriptRoot "requirements.txt")
}
Push-Location (Join-Path $PSScriptRoot "automation")
try {
    & $python -m pytest @args
} finally {
    Pop-Location
}
