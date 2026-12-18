# Fabrique dist\NoveliaQA.zip, à donner à un collègue : page déjà construite, aucun mot de passe ni rapport.
$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    Push-Location frontend
    try {
        if (-not (Test-Path node_modules)) { npm ci --no-fund --no-audit }
        npm run build
        if ($LASTEXITCODE -ne 0) { throw "La construction de la page a échoué." }
    } finally { Pop-Location }

    $dist = Join-Path $PSScriptRoot "dist"
    $paquet = Join-Path $dist "NoveliaQA"
    if (Test-Path $paquet) { Remove-Item $paquet -Recurse -Force }
    # Seuls les fichiers suivis par Git partent : jamais .env, qa-runs ni les tests enregistrés
    $fichiers = git -c core.quotepath=off ls-files backend/qa_service automation shared frontend/src frontend/public frontend/package.json frontend/package-lock.json frontend/next.config.ts frontend/tsconfig.json requirements.txt lancer_serveur.ps1 installer.ps1 "Installer Novelia QA.cmd" LISEZMOI.txt
    if (-not $fichiers) { throw "Git ne renvoie aucun fichier." }
    foreach ($f in $fichiers) {
        $cible = Join-Path $paquet $f
        New-Item -ItemType Directory -Force (Split-Path $cible) | Out-Null
        Copy-Item $f $cible
    }
    Copy-Item frontend\out (Join-Path $paquet "frontend\out") -Recurse
    $zip = Join-Path $dist "NoveliaQA.zip"
    if (Test-Path $zip) { Remove-Item $zip }
    & "$env:SystemRoot\System32\tar.exe" -a -c -f $zip -C $dist NoveliaQA
    if ($LASTEXITCODE -ne 0) { throw "Le zip n'a pas pu être créé." }
    Write-Host "Paquet prêt : $zip"
} finally { Pop-Location }
