"""Vérifie que le verrou lecture seule bloque bien les écritures, avant tout autre test."""
import pytest

from conftest import LOGIN_URL, VERROU_ACTIF, attendre_chargement


@pytest.mark.skipif(not VERROU_ACTIF, reason="Verrou désactivé pour ce profil (environnement de test)")
@pytest.mark.parametrize("methode", ["POST", "PUT", "PATCH", "DELETE"])
def test_verrou_bloque_les_ecritures(page, verrou, methode):
    page.goto(LOGIN_URL)
    attendre_chargement(page)

    # Tentative d'écriture vers une adresse fictive : elle doit être stoppée dans le navigateur
    resultat = page.evaluate(
        """async (m) => {
            try { await fetch('/__verrou_qa__', {method: m, body: m === 'DELETE' ? null : '{}'}); return 'envoyee'; }
            catch (e) { return 'bloquee'; }
        }""",
        methode,
    )

    assert resultat == "bloquee"
    assert len(verrou.bloquees) == 1 and verrou.bloquees[0].startswith(methode)
