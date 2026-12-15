"""Emplacements du projet : seul fichier à changer si un dossier bouge."""
import pathlib

PROJET = pathlib.Path(__file__).resolve().parents[2]
FRONTEND = PROJET / "frontend"
PAGE = FRONTEND / "out"  # page construite par « npm run build »
AUTOMATION = PROJET / "automation"
SCHEMAS = PROJET / "shared" / "schemas"
LOGO = FRONTEND / "public" / "logo-ace3i.png"
