"""Résumé d'exécution : construction et conformité au schéma versionné."""
import pathlib

import pytest
from jsonschema import ValidationError

from qa_service.services import schema_run


def _execution(**extra) -> dict:
    donnees = {
        "id": 7,
        "type": "tests",
        "statut": "termine",
        "profil_id": 2,
        "profil_nom": "Novelia",
        "debut": "2026-12-11T10:00:00",
        "fin": "2026-12-11T10:05:00",
        "reussis": 12,
        "echecs": 1,
        "ignores": 3,
        "details": '[{"test": "tests.x::y", "message": "boom"}]',
        "recommandation": "IA recommandée : connexion en échec",
    }
    donnees.update(extra)
    return donnees


_PROFIL = {"nom": "Novelia", "url": "https://exemple.test", "pack": "novelia", "mode": "auto"}


def test_resume_conforme_au_schema():
    resume = schema_run.construire(_execution(), _PROFIL, pathlib.Path("dossier-inexistant"))
    schema_run.valider(resume)  # ne lève pas
    assert resume["schema_version"] == schema_run.VERSION
    assert resume["counts"] == {"passed": 12, "failed": 1, "skipped": 3}
    assert resume["details"] == [{"test": "tests.x::y", "message": "boom"}]
    assert resume["artifacts"] == {}
    assert resume["profile"]["name"] == "Novelia"


def test_details_invalides_ne_font_pas_echouer():
    resume = schema_run.construire(_execution(details="pas du json"), _PROFIL, pathlib.Path("."))
    assert resume["details"] == []
    schema_run.valider(resume)


def test_champ_obligatoire_manquant_est_refuse():
    resume = schema_run.construire(_execution(), _PROFIL, pathlib.Path("."))
    resume.pop("counts")
    with pytest.raises(ValidationError):
        schema_run.valider(resume)


def test_valeur_hors_enumeration_est_refusee():
    resume = schema_run.construire(_execution(), _PROFIL, pathlib.Path("."))
    resume["status"] = "peut-etre"
    with pytest.raises(ValidationError):
        schema_run.valider(resume)
