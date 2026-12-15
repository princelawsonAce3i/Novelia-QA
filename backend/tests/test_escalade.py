"""L'IA n'est recommandée que pour une vraie raison."""
import pytest

from qa_service.services import escalade

CONNEXION = "generique.test_01_connexion::test_connexion_reussie[chromium]"


@pytest.mark.parametrize("test, message, attendu", [
    (CONNEXION, "Failed: Connexion échouée (toujours sur la page de connexion après 20 s)", True),
    (CONNEXION, "Failed: Aucun champ mot de passe trouvé", True),
    (CONNEXION, "AssertionError: Erreurs serveur après connexion :\n  HTTP 401 : GET /actuator/info", False),
    (CONNEXION, "Error: Page.goto: net::ERR_CONNECTION_TIMED_OUT at https://x.test", False),
    ("generique.test_01_connexion::test_page_connexion_s_affiche[chromium]", "HTTP 401", False),
])
def test_seule_une_connexion_echouee_recommande_l_ia(tmp_path, test, message, attendu):
    texte, generer = escalade.decision({"mode": "auto"}, tmp_path, [{"test": test, "message": message}], False)
    assert generer is attendu
    assert ("connexion automatique a échoué" in texte) is attendu
