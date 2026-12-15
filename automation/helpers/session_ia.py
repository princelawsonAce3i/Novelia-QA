"""
Ouvre une session avec le compte du profil et l'enregistre pour l'agent IA (storage_state).
Lancé uniquement par backend/qa_service/services/ia/session.py (variable QA_SESSION_SORTIE) : l'agent reçoit
la session ouverte, jamais le mot de passe.
"""
import os

import pytest

SORTIE = os.environ.get("QA_SESSION_SORTIE")


@pytest.mark.skipif(not SORTIE, reason="réservé au mode IA")
def test_enregistrer_session(page_connectee, context):
    context.storage_state(path=SORTIE)
