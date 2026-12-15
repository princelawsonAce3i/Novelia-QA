"""
Écrit un test à partir d'un cas joué une fois par l'utilisateur dans Chrome. Aucune IA, rien ne sort du PC.

  enregistrer()  ouvre Chrome connecté et attend la fin (automation/helpers/enregistreur.py) ;
  en_test()      transforme les actions enregistrées en fichier test_cas_<numéro>.py.
"""
import ast
import json
import pathlib
import subprocess
import sys

from ..config import AUTOMATION
from . import cahier

ATTENTE = 15_000  # ms laissées à l'application pour afficher le résultat


class EnregistrementVide(RuntimeError):
    """Message destiné à l'utilisateur."""


class _Messages(ast.NodeTransformer):
    """Ajoute « ATTENDU : … » à chaque vérification : le rapport distingue ainsi une anomalie d'un test qui n'a pas abouti."""

    def visit_Call(self, noeud):
        self.generic_visit(noeud)
        f = noeud.func
        if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Call) and getattr(f.value.func, "id", "") == "expect":
            voulu = next((a.value for a in noeud.args if isinstance(a, ast.Constant)), None) or ast.unparse(f.value.args[0])
            message = "ATTENDU : " + " ".join(str(voulu).split())[:200]
            if "'body'" in ast.unparse(f.value.args[0]):  # texte écrit à la main : l'application était déjà en erreur
                message += ". LU : ce texte n'est pas affiché"
            f.value.args.append(ast.Constant(message))
            noeud.keywords.append(ast.keyword("timeout", ast.Constant(ATTENTE)))
        return noeud


def _lignes(actions: list[dict], mot_de_passe: str) -> list[str]:
    lignes = []
    for action in actions:
        if action["nom"] in ("openPage", "closePage"):
            continue
        if len(mot_de_passe) >= 4 and mot_de_passe in action["code"]:
            continue  # un mot de passe ne s'écrit jamais dans un fichier
        code = "\n".join(l.strip("\r") for l in action["code"].splitlines())
        arbre = ast.parse("if True:\n" + code if code[:1].isspace() else code)
        corps = arbre.body[0].body if code[:1].isspace() else arbre.body
        for instruction in corps:
            # Les boîtes de dialogue sont déjà annulées par le verrou (conftest.py)
            if '.once("dialog"' in ast.unparse(instruction).replace("'", '"'):
                continue
            lignes += ast.unparse(_Messages().visit(instruction)).splitlines()
    return lignes


def en_test(cas: dict, actions: list[dict], mot_de_passe: str = "") -> str:
    if not any(a["nom"].startswith("assert") for a in actions):
        raise EnregistrementVide("Aucun résultat montré : le test n'aurait rien vérifié. Recommence, puis clique sur "
                                 "« Montrer le résultat attendu » et sur le texte à vérifier avant « Terminer ».")
    cle = cahier.cle(cas["numero"])
    texte = repr(f"{cas['numero']} : {cas['scenario']} Résultat attendu : {cas['attendu']}")
    corps = "\n    ".join(_lignes(actions, mot_de_passe))
    return f'''# Enregistré avec Novelia QA, sans IA. Pour le corriger : l'enregistrer à nouveau.
import re

from conftest import capture
from playwright.sync_api import expect


def test_{cle}(page_connectee):
    {texte}
    page = page_connectee
    {corps}
    capture(page, {cle!r})
'''


def enregistrer(dossier: pathlib.Path, cas: dict, mot_de_passe: str, env: dict, pack: pathlib.Path, noter) -> pathlib.Path:
    """Enregistre le cas et range le test dans le pack de l'application. Renvoie le fichier écrit."""
    noter(f"Enregistrement de {cas['numero']} : {cas['scenario']}")
    noter("Chrome s'ouvre et se connecte. Joue le cas, montre le résultat attendu, puis clique sur « Terminer ».")
    proc = subprocess.Popen(
        [sys.executable, "-m", "pytest", "helpers/enregistreur.py", "-p", "no:cacheprovider", "-q", "-s", "--color=no",
         "--tb=line", "--slowmo", "0", "--screenshot", "off"],
        cwd=AUTOMATION, env={**env, "QA_ENREGISTREMENT": str(dossier)}, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for ligne in proc.stdout:
        if ligne.strip():
            noter(ligne.rstrip("\n"))
    code, brut = proc.wait(), dossier / "enregistrement.json"
    if code or not brut.exists():
        raise EnregistrementVide("Chrome n'a pas pu se connecter ou s'est arrêté. Vérifie que le site répond et le compte de test.")
    actions = json.loads(brut.read_text(encoding="utf-8"))
    brut.unlink()  # peut contenir des saisies : seul le test est gardé
    test = en_test(cas, actions, mot_de_passe)
    compile(test, "test", "exec")
    pack.mkdir(parents=True, exist_ok=True)
    fichier = pack / cahier.nom_fichier(cas["numero"])
    fichier.write_text(test, encoding="utf-8")
    cahier.ecrire_json(pack, cahier.fusionner(cahier.lire_json(pack), [cas]))
    noter(f"Test écrit : {fichier.name}. Il est rejoué tout de suite pour contrôle.")
    return fichier
