# Démarre Novelia QA sur CE PC uniquement (127.0.0.1), puis ouvre la page.
# Arrêt : Ctrl+C dans cette fenêtre.
$venv = Join-Path $env:USERPROFILE ".venvs\novelia-qa"
$python = Join-Path $venv "Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "Environnement absent. Création..."
    uv venv $venv
}
uv pip install --python $python -q -r (Join-Path $PSScriptRoot "requirements.txt")

# La page n'est reconstruite que si son code a changé (Node.js 20.9 ou plus, seulement pour cette étape)
$front = Join-Path $PSScriptRoot "frontend"
$page = Join-Path $front "out\index.html"
$code = @(Get-ChildItem (Join-Path $front "src"), (Join-Path $front "public") -Recurse -File) + @(Get-Item (Join-Path $front "package.json"), (Join-Path $front "next.config.ts"))
$dernier = ($code | Measure-Object LastWriteTime -Maximum).Maximum
if (-not (Test-Path $page) -or (Get-Item $page).LastWriteTime -lt $dernier) {
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw "Node.js est nécessaire pour construire la page : https://nodejs.org" }
    Write-Host "Construction de la page..."
    Push-Location $front
    try {
        if (-not (Test-Path "node_modules")) { npm ci --no-fund --no-audit }
        npm run build
        if ($LASTEXITCODE -ne 0) { throw "La construction de la page a échoué." }
    } finally { Pop-Location }
}

$port = 8800
Push-Location $PSScriptRoot
try {
    Start-Job -ScriptBlock { param($p) Start-Sleep 3; Start-Process "http://127.0.0.1:$p" } -ArgumentList $port | Out-Null
    Write-Host "Novelia QA : http://127.0.0.1:$port  (Ctrl+C pour arrêter)"
    & $python -m uvicorn qa_service.main:app --app-dir backend --host 127.0.0.1 --port $port
} finally {
    Pop-Location
}
