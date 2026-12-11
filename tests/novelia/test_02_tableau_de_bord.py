"""
Tableau de bord : statistiques et changement de période.
Les POST /ordres-virements/chart/ et /stats/ sont autorisés via NOVELIA_POST_LECTURE (.env) :
ce sont des lectures (le corps contient seulement dates, statuts et produits).
Toute autre écriture reste bloquée.
"""
import pytest

from conftest import POST_LECTURE, attendre_chargement, capture, se_connecter

# "Cette semaine" est la période active à l'arrivée (bouton désactivé) : on la teste en dernier
PERIODES = ["Ce mois", "Cette année", "Cette semaine"]
STATS = "/backend/ordres-virements/"


def stats_autorisees():
    if not any("chart" in p for p in POST_LECTURE):
        pytest.skip("Statistiques non autorisées : ajoute /backend/ordres-virements/chart/ dans NOVELIA_POST_LECTURE")


def compteurs(page) -> list[str]:
    """Textes des cartes : « N opération(s) … XOF », « N notification(s) »."""
    return page.evaluate(
        """() => [...document.querySelectorAll('body *')]
              .filter(e => e.children.length === 0 && /(opération|notification)\\(s\\)/.test(e.innerText || ''))
              .map(e => (e.parentElement.innerText || '').replace(/\\s+/g, ' ').trim())"""
    )


@pytest.mark.connexion
def test_premier_chargement_apres_connexion(page, verrou):
    """
    BUG CONNU (10/12/2026) : juste après la connexion (et après un F5), le premier lot de
    requêtes de statistiques est refusé (403 « Invalid CSRF Token ») → compteurs à 0.
    Ce test restera en échec tant que le bug n'est pas corrigé.
    """
    stats_autorisees()
    reponses = []
    page.on("response", lambda r: reponses.append(r) if STATS in r.url else None)

    se_connecter(page, verrou)
    attendre_chargement(page)
    page.wait_for_timeout(2000)
    capture(page, "04_tableau_de_bord_arrivee")

    refusees = sorted({f"HTTP {r.status} : {r.url.split(STATS)[1]}" for r in reponses if r.status >= 400})
    assert reponses, "Aucune requête de statistiques envoyée"
    assert not refusees, (
        f"{len([r for r in reponses if r.status >= 400])} requête(s) de statistiques sur {len(reponses)} refusées "
        "à l'arrivée sur le tableau de bord (jeton CSRF invalide) :\n" + "\n".join(refusees)
    )


@pytest.mark.connexion
def test_tableau_de_bord_par_periode(page_connectee, surveillance, verrou):
    stats_autorisees()
    page = page_connectee
    attendre_chargement(page)
    page.wait_for_timeout(2000)

    problemes = []
    for periode in PERIODES:
        surveillance.reinitialiser()
        nb_bloquees = len(verrou.bloquees)

        page.get_by_role("button", name=periode, exact=True).click()
        if not attendre_chargement(page):
            problemes.append(f"{periode} : chargement bloqué après 30 s")
        page.wait_for_timeout(1000)
        capture(page, f"04_tableau_de_bord_{periode}")

        valeurs = compteurs(page)
        print(f"\n[{periode}]")
        for v in valeurs:
            print(f"   {v}")

        if not valeurs:
            problemes.append(f"{periode} : aucun compteur trouvé")
        if verrou.bloquees[nb_bloquees:]:
            problemes.append(f"{periode} : requêtes d'écriture bloquées : {verrou.bloquees[nb_bloquees:]}")
        problemes += [f"{periode} : {e}" for e in surveillance.erreurs]

    assert not problemes, "\n".join(problemes)
