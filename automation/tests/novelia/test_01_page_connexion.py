"""Page de connexion : ces tests n'utilisent PAS le compte et n'envoient rien."""
from playwright.sync_api import expect

from conftest import BASE_URL, attendre_chargement, capture


def test_page_connexion_s_affiche(page, surveillance):
    page.goto(f"{BASE_URL}/#/login")
    attendre_chargement(page)

    expect(page).to_have_title("Epaiement online")
    expect(page.locator("#name")).to_be_visible()
    expect(page.locator("#pass")).to_be_visible()
    expect(page.locator("#pass")).to_have_attribute("type", "password")
    expect(page.locator("#signupb")).to_have_text("Connexion")
    capture(page, "01_page_connexion")

    assert not surveillance.erreurs, "Erreurs au chargement :\n" + "\n".join(surveillance.erreurs)


def test_bouton_connexion_desactive_si_formulaire_incomplet(page, verrou):
    """Le bouton Connexion doit rester désactivé tant que les deux champs ne sont pas remplis."""
    page.goto(f"{BASE_URL}/#/login")
    attendre_chargement(page)
    bouton = page.locator("#signupb")

    expect(bouton).to_be_disabled()
    capture(page, "01_formulaire_vide")

    # Nom d'utilisateur seul (valeur fictive, rien n'est envoyé)
    page.locator("#name").fill("test_qa")
    expect(bouton).to_be_disabled()

    # Mot de passe seul
    page.locator("#name").fill("")
    page.locator("#pass").fill("x")
    expect(bouton).to_be_disabled()
    capture(page, "01_formulaire_incomplet")

    assert "#/login" in page.url
    assert not verrou.bloquees, "Requête d'écriture tentée :\n" + "\n".join(verrou.bloquees)


def test_lien_mot_de_passe_oublie(page):
    """Ouvre la page 'Mot de passe oublié' sans rien soumettre."""
    page.goto(f"{BASE_URL}/#/login")
    attendre_chargement(page)

    page.locator("a[href='#/password-reset']").click()
    page.wait_for_url("**/#/password-reset")
    attendre_chargement(page)
    capture(page, "01_mot_de_passe_oublie")

    expect(page.locator("input").first).to_be_visible()
