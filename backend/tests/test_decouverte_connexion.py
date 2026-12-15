"""Découverte derrière une connexion : le seul POST autorisé est celui du formulaire de connexion."""
from __future__ import annotations

import functools
import http.server
import pathlib
from urllib.parse import parse_qs

import pytest

from qa_service.services.decouverte import moteur

SITE = pathlib.Path(__file__).parent / "fixtures" / "site_auth"


class _Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(SITE), **kwargs)

    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path != "/login":
            self.send_response(403)
            self.end_headers()
            return
        longueur = int(self.headers.get("Content-Length", 0))
        donnees = parse_qs(self.rfile.read(longueur).decode("utf-8"))
        if donnees.get("user") == ["qa"] and donnees.get("pass") == ["secret"]:
            self.send_response(303)
            self.send_header("Set-Cookie", "session=ok; Path=/")
            self.send_header("Location", "/app.html")
            self.end_headers()
        else:
            self.send_response(401)
            self.end_headers()


@pytest.fixture(scope="module")
def exploration_connectee(tmp_path_factory):
    serveur = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    import threading

    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{serveur.server_port}"
    try:
        dossier = tmp_path_factory.mktemp("decouverte_auth")
        options = moteur.Options(
            url=f"{base}/app.html",
            login_url=f"{base}/login.html",
            utilisateur="qa",
            mot_de_passe="secret",
            profondeur_max=2,
            pages_max=8,
            actions_max=5,
            headless=True,
            navigateur="chrome",
            captures=False,
        )
        yield moteur.Decouvreur(options).executer(dossier)
    finally:
        serveur.shutdown()
        serveur.server_close()


def test_la_connexion_est_faite_et_l_espace_prive_est_atteint(exploration_connectee):
    titres = {n["titre"] for n in exploration_connectee["carte"]["noeuds"]}
    assert any("Espace client" in t for t in titres)
    assert any("Projets" in t for t in titres)
    assert not any("Connexion" == t for t in titres)


def test_seul_le_post_de_connexion_est_autorise(exploration_connectee):
    verrou = exploration_connectee["verrou"]
    assert verrou["bloquees"] == []
    posts = [e for e in verrou["autorisees"] if e["methode"] == "POST"]
    assert posts, "aucun POST de connexion autorisé"
    assert all(e["url"].endswith("/login") for e in posts)


def test_la_decouverte_ne_soumet_aucun_formulaire_metier(exploration_connectee):
    types = {a["action"]["type"] for a in exploration_connectee["carte"]["aretes"]}
    assert not (types & {"soumission", "destructif", "exclu"})


def test_le_formulaire_de_projet_est_explore_sans_etre_envoye(exploration_connectee):
    titres = {n["titre"] for n in exploration_connectee["carte"]["noeuds"]}
    assert any("Nouveau projet" in t for t in titres)
