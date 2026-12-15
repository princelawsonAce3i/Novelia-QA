"""Contrôle des formulaires (mode règles) joué en entier sur un petit site local."""
import http.server
import json
import os
import pathlib
import subprocess
import sys
import threading

import pytest

from qa_service.services import rapport_direction as rd

RACINE = pathlib.Path(__file__).resolve().parents[2] / "automation"
SITE = pathlib.Path(__file__).parent / "fixtures" / "site_formulaires"


@pytest.fixture(scope="module")
def resultat(tmp_path_factory):
    ecritures = []

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(SITE), **kwargs)

        def log_message(self, *args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if self.path != "/login":
                ecritures.append(self.path)
            self.send_response(303)
            self.send_header("Location", "/app.html")
            self.end_headers()

    serveur = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{serveur.server_port}"
    dossier = tmp_path_factory.mktemp("formulaires")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("QA_", "PYTEST_"))}
    env.update(QA_URL=base, QA_LOGIN_URL=f"{base}/login.html", QA_USER="qa", QA_PASSWORD="secret",
               QA_RAPPORTS=str(dossier), PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "tests/generique/test_03_formulaires.py", "-c", "pytest.ini", "-o", "addopts=",
             "--browser", "chromium", "--browser-channel", "chrome", "-p", "no:cacheprovider", "--tb=short"],
            cwd=RACINE, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    finally:
        serveur.shutdown()
        serveur.server_close()
    fichier = dossier / "formulaires.json"
    assert fichier.exists(), proc.stdout[-3000:] + proc.stderr[-1000:]
    return json.loads(fichier.read_text(encoding="utf-8")), ecritures, dossier


def _cas(resultat, route, regle):
    return [c for c in resultat[0]["cas"] if c["route"] == route and c["regle"] == regle]


def test_bouton_sans_role_est_retrouve_et_le_refus_constate(resultat):
    cas = _cas(resultat, "banques.html", "R1")
    assert len(cas) == 2 and {c["etat"] for c in cas} == {"OK"}
    assert [c["etat"] for c in _cas(resultat, "banques.html", "R3")] == ["OK"]


def test_champ_obligatoire_vide_envoye_est_une_anomalie(resultat):
    assert [c["etat"] for c in _cas(resultat, "laxiste.html", "R1")] == ["KO"]


def test_formulaire_impossible_a_remplir_n_est_pas_declare_conforme(resultat):
    assert not [c for c in resultat[0]["cas"] if c["route"] == "bloque.html"]
    assert [n["route"] for n in resultat[0]["non_verifies"]] == ["bloque.html"]


def test_aucune_ecriture_n_atteint_le_site(resultat):
    assert resultat[1] == []


def test_le_rapport_separe_anomalie_et_non_verifie(resultat):
    execution = {"id": 1, "type": "tests", "statut": "termine", "profil_nom": "Demo"}
    a = rd.analyser(execution, None, resultat[2])
    assert "Champ obligatoire non contrôlé" in [p["titre"] for p in a["problemes"]]
    assert any("bloque.html" in t for t in a["non_verifies"])


def test_etiquette_non_reliee_et_noms_en_double(resultat):
    obligatoires = [c["champ"] for c in _cas(resultat, "etiquettes.html", "R1")]
    assert [c.rstrip(" *:") for c in obligatoires] == ["Montant max", "Plafond journalier"]
    assert {c["champ"] for c in _cas(resultat, "etiquettes.html", "R2")} >= {"Part fixe", "Pourcentage"}


def test_un_seul_probleme_par_regle_et_par_formulaire(resultat):
    a = rd.analyser({"id": 1, "type": "tests", "statut": "termine", "profil_nom": "Demo"}, None, resultat[2])
    p = [p for p in a["problemes"] if "champs obligatoires" in p["titre"]]
    assert len(p) == 1 and "« Montant max » et « Plafond journalier »" in p[0]["explication"]
