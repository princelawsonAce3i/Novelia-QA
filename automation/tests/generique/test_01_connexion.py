"""Page de connexion et connexion avec le compte du profil (toute application)."""
import pytest
from playwright.sync_api import expect

from conftest import LOGIN_URL, POST_LECTURE, attendre_chargement, capture, se_connecter


def test_page_connexion_s_affiche(page, surveillance):
    page.goto(LOGIN_URL)
    attendre_chargement(page)
    capture(page, "01_page_connexion")

    expect(page.locator("input[type=password]").filter(visible=True).first).to_be_visible()
    assert not surveillance.erreurs, "Erreurs au chargement :\n" + "\n".join(surveillance.erreurs)


@pytest.mark.connexion
def test_connexion_reussie(page, verrou, surveillance):
    se_connecter(page, verrou)
    capture(page, "01_accueil_apres_connexion")
    print(f"\nPage d'arrivée après connexion : {page.url}")

    # Les erreurs des POST de lecture déclarés sont vérifiées par les tests dédiés (pack de l'application)
    autres = [e for e in surveillance.erreurs_http if not any(p in e for p in POST_LECTURE)]
    assert not autres, "Erreurs serveur après connexion :\n" + "\n".join(autres)


# Volontairement absent : le test "mauvais mot de passe".
# Il peut verrouiller le compte après plusieurs essais.
