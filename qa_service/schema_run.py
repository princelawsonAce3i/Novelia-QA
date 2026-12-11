"""
Résumé d'exécution normalisé et versionné (`run.json`).

Tout consommateur (rapport HTML, futur export PDF, futur front, outils externes)
lit ce fichier au lieu de deviner les formats internes. Le schéma de référence est
`schemas/run-v1.schema.json`.
"""
from __future__ import annotations

import json
import pathlib

from . import profils

VERSION = "1.0"
NOM_FICHIER = "run.json"
SCHEMA = pathlib.Path(__file__).resolve().parent.parent / "schemas" / "run-v1.schema.json"

# Clé du résumé -> nom du fichier ou dossier produit dans le dossier d'exécution.
_ARTEFACTS = {
    "report": "rapport.html",
    "journal": "journal.txt",
    "read_only_lock": "verrou_lecture_seule.txt",
    "exploration": "exploration.json",
    "forms": "formulaires.json",
    "screenshots": "captures",
    "map": "carte.json",
    "journeys": "parcours.json",
    "discovery": "decouverte.json",
}


def _details(execution: dict) -> list[dict]:
    try:
        brut = json.loads(execution.get("details") or "[]")
    except ValueError:
        return []
    return [
        {"test": str(d.get("test", "")), "message": str(d.get("message", ""))}
        for d in brut
        if isinstance(d, dict)
    ]


def _artefacts(dossier: pathlib.Path) -> dict:
    return {cle: nom for cle, nom in _ARTEFACTS.items() if (dossier / nom).exists()}


def construire(execution: dict, profil: dict | None, dossier: pathlib.Path) -> dict:
    """Construit le résumé à partir d'une ligne d'exécution et de son dossier."""
    profil = profil or {}
    return {
        "schema_version": VERSION,
        "run_id": int(execution["id"]),
        "type": execution.get("type") or "tests",
        "status": execution.get("statut") or "en_attente",
        "profile": {
            "id": execution.get("profil_id"),
            "name": profil.get("nom") or execution.get("profil_nom") or "",
            "url": profil.get("url") or "",
            "pack": profil.get("pack") or "",
            "mode": profil.get("mode") or "",
        },
        "started_at": execution.get("debut"),
        "finished_at": execution.get("fin"),
        "counts": {
            "passed": int(execution.get("reussis") or 0),
            "failed": int(execution.get("echecs") or 0),
            "skipped": int(execution.get("ignores") or 0),
        },
        "escalation": execution.get("recommandation") or None,
        "artifacts": _artefacts(dossier),
        "details": _details(execution),
        "errors": [],
    }


def valider(donnees: dict) -> None:
    """Lève jsonschema.ValidationError si le résumé ne respecte pas le schéma."""
    import jsonschema

    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    jsonschema.validate(donnees, schema)


def ecrire(execution_id: int, dossier: pathlib.Path | None = None) -> dict | None:
    """Écrit `run.json` pour une exécution. Renvoie le résumé, ou None si inconnue."""
    execution = profils.lire_execution(execution_id)
    if not execution:
        return None
    dossier = dossier or (profils.DOSSIER_RUNS / str(execution_id))
    dossier.mkdir(parents=True, exist_ok=True)
    profil = profils.lire(execution["profil_id"]) if execution.get("profil_id") else None
    donnees = construire(execution, profil, dossier)
    valider(donnees)
    (dossier / NOM_FICHIER).write_text(
        json.dumps(donnees, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return donnees
