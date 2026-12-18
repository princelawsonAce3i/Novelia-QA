"""Déduplication des écrans : les données qui changent ne créent pas de faux écrans."""
from __future__ import annotations

import functools
import http.server
import pathlib
import threading
from urllib.parse import urlsplit

import pytest

from qa_service.services.decouverte import empreinte, moteur

SITE = pathlib.Path(__file__).parent / "fixtures" / "site_dedup"


class _Silencieux(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):  # pragma: no cover - bruit
        pass


@pytest.fixture(scope="module")
def exploration_dedup(tmp_path_factory):
    gestionnaire = functools.partial(_Silencieux, directory=str(SITE))
    serveur = http.server.ThreadingHTTPServer(("127.0.0.1", 0), gestionnaire)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{serveur.server_port}"
    try:
        dossier = tmp_path_factory.mktemp("decouverte_dedup")
        options = moteur.Options(
            url=base,
            profondeur_max=2,
            pages_max=6,
            actions_max=6,
            headless=True,
            navigateur="chrome",
            captures=False,
        )
        yield moteur.Decouvreur(options).executer(dossier)
    finally:
        serveur.shutdown()
        serveur.server_close()


def _noeuds_vers(resultat, nom_fichier):
    return [n for n in resultat["carte"]["noeuds"]
            if urlsplit(n["url"]).path.endswith(nom_fichier)]


def test_un_titre_de_donnees_ne_change_pas_l_empreinte():
    base = {
        "url": "https://app.test/home",
        "titres": ["Tableau de bord", "0.00 XOF", "0 notification(s)",
                   "Liste des 10 dernières transactions"],
        "formulaires": [], "tableaux": [{"colonnes": ["N°", "Montant"]}],
        "actions": [{"texte": "Nouvelle facture"}], "dialogues": [],
    }
    autre = {
        **base,
        "titres": ["Tableau de bord", "322.00 XOF", "3 notification(s)",
                   "Liste des 10 dernières transactions"],
    }
    assert empreinte.signature(base) == empreinte.signature(autre)


def test_deux_liens_vers_le_meme_ecran_ne_font_qu_un_noeud(exploration_dedup):
    rapports = _noeuds_vers(exploration_dedup, "rapport.html")
    assert len(rapports) == 1, [n["titre"] for n in rapports]
    # « Rapport A » et « Rapport B » mènent à la même adresse : elle n'est ouverte qu'une fois.
    libelles = {a["action"]["texte"] for a in exploration_dedup["carte"]["aretes"]}
    assert len({"Rapport A", "Rapport B"} & libelles) == 1


def test_un_ecran_totalement_vide_n_est_pas_compte(exploration_dedup):
    assert _noeuds_vers(exploration_dedup, "vide.html") == []
