"""
Exploration automatique (toute application) : après connexion, ouvre chaque page trouvée
dans les liens du menu, attend la fin du chargement, vérifie qu'on est bien sur la page
demandée, prend une capture et relève les erreurs.
Aucun bouton n'est cliqué : on ouvre seulement les adresses des pages.

Gère les applications à routes « #/ » (Angular, Vue…) et les routes classiques (/chemin).

Classement de chaque page :
  OK     : page affichée, aucune erreur
  KO     : erreur serveur (4xx/5xx), erreur JavaScript, chargement bloqué ou redirection
  VERROU : la page a voulu envoyer des écritures (bloquées) ; ses erreurs JS en découlent
           probablement. À revoir : ces POST servent-ils seulement à lire ?
"""
from urllib.parse import urlsplit

import pytest

from conftest import BASE_URL, DOSSIER_RAPPORTS, LOGIN_URL, attendre_chargement, capture, ecrire_json

# Liens à ne jamais ouvrir automatiquement
MOTS_EXCLUS = ("login", "logout", "deconnexion", "déconnexion", "signout", "sign-out",
               "password-reset", "mot-de-passe", "delete", "supprimer", "remove")
EXTENSIONS_EXCLUES = (".pdf", ".xls", ".xlsx", ".csv", ".doc", ".docx", ".zip", ".png", ".jpg", ".jpeg", ".xml", ".txt")
ORIGINE = "{0.scheme}://{0.netloc}".format(urlsplit(BASE_URL))


def nom_route(url: str) -> str:
    if "#/" in url:
        return url.split("#/", 1)[1]
    parts = urlsplit(url)
    return (parts.path.lstrip("/") + (f"?{parts.query}" if parts.query else "")) or "/"


def meme_page(demandee: str, actuelle: str) -> bool:
    """Vraie si l'URL actuelle est la page demandée ou une de ses sous-pages (ex. x -> x/list)."""
    d, a = demandee.split("#")[0].rstrip("/"), actuelle.split("#")[0].rstrip("/")
    if "#/" in demandee:
        rd, ra = nom_route(demandee), nom_route(actuelle) if "#/" in actuelle else ""
        return d == a and (ra == rd or ra.startswith(rd + "/"))
    return a == d or a.startswith(d + "/")


def liens_internes(page) -> list[str]:
    hrefs = page.evaluate("""() => [...document.querySelectorAll('a[href]')].map(a => a.href)""")
    pages, vus = [], set()
    for href in hrefs:
        if not href.startswith(ORIGINE) or href.lower().startswith(("mailto:", "tel:", "javascript:")):
            continue
        sans_ancre = href if "#/" in href else href.split("#")[0]
        bas = sans_ancre.lower()
        if any(m in bas for m in MOTS_EXCLUS) or bas.split("?")[0].endswith(EXTENSIONS_EXCLUES):
            continue
        if sans_ancre.rstrip("/") in (LOGIN_URL.rstrip("/"), page.url.rstrip("/")) and "#/" not in sans_ancre:
            continue
        if sans_ancre not in vus:
            vus.add(sans_ancre)
            pages.append(sans_ancre)
    return pages


def titre_page(page) -> str:
    return page.evaluate(
        """() => { const h = document.querySelector('.breadcrumb, h1, h2, h3, h4') ;
                   const t = h ? h.innerText : document.title;
                   return (t || '').replace(/\\s+/g, ' ').trim().slice(0, 80) }"""
    )


@pytest.mark.connexion
def test_toutes_les_pages_du_menu(page_connectee, surveillance, verrou):
    page = page_connectee
    attendre_chargement(page)
    a_visiter = liens_internes(page)
    assert a_visiter, "Aucun lien interne trouvé après connexion (le menu est peut-être fait de boutons)"
    print(f"\n{len(a_visiter)} pages trouvées dans le menu")

    lignes_rapport, resultats = [], []
    ko = {}

    for i, url in enumerate(a_visiter, start=1):
        route = nom_route(url)
        surveillance.reinitialiser()
        nb_bloquees_avant = len(verrou.bloquees)

        page.goto(url)
        charge = attendre_chargement(page)
        page.wait_for_timeout(500)
        fichier_capture = capture(page, f"02_{i:02d}_{route}")

        bloquees = sorted({l.split("  [")[0] for l in verrou.bloquees[nb_bloquees_avant:]})
        problemes = list(surveillance.erreurs_http)
        avertissements = []
        if not charge:
            problemes.append("Écran de chargement encore affiché après 30 s")
        if LOGIN_URL.rstrip("/") == page.url.rstrip("/") or "login" in nom_route(page.url).lower():
            problemes.append("Renvoyé vers la page de connexion (session perdue ou accès refusé)")
        elif not meme_page(url, page.url):
            problemes.append(f"Redirigé vers {page.url}")

        if bloquees:
            avertissements = bloquees + [f"(conséquence probable) {e}" for e in surveillance.erreurs_js]
        else:
            problemes += surveillance.erreurs_js

        etat = "KO" if problemes else ("VERROU" if avertissements else "OK")
        if problemes:
            ko[route] = problemes
        titre = titre_page(page)
        print(f"  [{etat:6}] {route}  —  {titre}")
        lignes_rapport.append(f"[{etat}] {route}  —  {titre}")
        lignes_rapport += [f"        - {d}" for d in problemes + avertissements]
        resultats.append({
            "route": route, "url": url, "etat": etat, "titre": titre,
            "problemes": problemes, "avertissements": avertissements,
            "capture": str(fichier_capture.relative_to(DOSSIER_RAPPORTS)).replace("\\", "/"),
        })

    ecrire_json("exploration.json", resultats)
    (DOSSIER_RAPPORTS / "exploration_pages.txt").write_text("\n".join(lignes_rapport), encoding="utf-8")

    if ko:
        detail = "\n\n".join(f"{r}\n  - " + "\n  - ".join(e) for r, e in ko.items())
        pytest.fail(f"{len(ko)} page(s) sur {len(a_visiter)} en erreur :\n\n{detail}")
