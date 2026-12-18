"""Menus repliés, routes « #/ » et chargement tardif : toutes les pages sont trouvées, sans doublon."""
import functools
import http.server
import pathlib
import threading

import pytest

from qa_service.services.decouverte import actions, moteur

SITE = pathlib.Path(__file__).parent / "fixtures" / "site_menu"
PAGES = {"home", "profils", "droits", "utilisateurs", "etats/1", "etats/2", "impression", "banques", "agences", "journaux",
         "exports", "imports", "banque/1"}


class _Lent(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if "lent=" in self.path:
            threading.Event().wait(0.4)
        super().do_GET()


def _explorer(dossier, **options):
    serveur = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Lent, directory=str(SITE)))
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    try:
        return moteur.Decouvreur(moteur.Options(**{
            "url": f"http://127.0.0.1:{serveur.server_port}/index.html#/app/home", "profondeur_max": 2, "pages_max": 50,
            "actions_max": 8, "captures": False, **options})).executer(dossier)
    finally:
        serveur.shutdown()
        serveur.server_close()


@pytest.fixture(scope="module")
def visite(tmp_path_factory):
    return _explorer(tmp_path_factory.mktemp("menu"))


def test_toutes_les_pages_des_menus_replies_sont_trouvees_une_seule_fois(visite):
    noeuds = visite["carte"]["noeuds"]
    pages = [n["url"].split("#/app/")[1] for n in noeuds if not any("Création" in t for t in n["titres"])]
    assert sorted(pages) == sorted(PAGES)
    assert visite["visite"]["limite"] == "" and visite["visite"]["non_ouvertes"] == []


def test_chaque_ecran_est_lu_apres_son_chargement(visite):
    for n in visite["carte"]["noeuds"]:
        page = n["url"].split("#/app/")[1].replace("/1", " un").replace("/2", " deux")
        assert n["titres"][0] == f"Page {page}"


def test_le_formulaire_est_ouvert_et_rien_n_est_envoye(visite):
    assert any("Création de banque" in n["titre"] for n in visite["carte"]["noeuds"])
    assert visite["verrou"]["bloquees"] == []
    assert not any("Valider" in a["action"]["texte"] for a in visite["carte"]["aretes"])


def test_la_limite_est_annoncee(tmp_path):
    assert "écrans" in _explorer(tmp_path, pages_max=4)["visite"]["limite"]


def test_adresses_jamais_ouvertes():
    o = "https://app.test"
    assert actions.adresse_ouvrable(f"{o}/#/app/paiements", "Paiements", o)
    for href, texte in [(f"{o}/logout", "Quitter"), (f"{o}/factures/3", "Supprimer"), (f"{o}/x.pdf", "Notice"),
                        ("https://autre.test/a", "Autre"), (f"{o}/quitter", "Déconnexion")]:
        assert not actions.adresse_ouvrable(href, texte, o), href
