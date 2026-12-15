"""Tests de l'outil (service Novelia QA), sans navigateur ni connexion."""
import os
import pathlib
import sys
import tempfile

RACINE = pathlib.Path(__file__).resolve().parents[1]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

# Base SQLite isolée : ces tests ne touchent jamais le vrai %USERPROFILE%\\qa-runs
os.environ.setdefault("QA_DONNEES", tempfile.mkdtemp(prefix="qa-service-tests-"))

import pytest  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def base_isolee():
    from qa_service.models import profils

    profils.initialiser()
    return profils.DOSSIER_DONNEES
