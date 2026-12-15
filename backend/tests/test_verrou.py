"""Verrou lecture seule : aucune écriture ne doit partir, même verrou levé si interdite."""
import importlib.util
import pathlib

import pytest

RACINE = pathlib.Path(__file__).resolve().parents[2] / "automation"


def _conftest():
    """Charge le conftest d'automation sans passer par pytest (module au nom dédié)."""
    spec = importlib.util.spec_from_file_location("qa_conftest", RACINE / "conftest.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FauxRoute:
    def __init__(self):
        self.action = None

    def abort(self, raison):
        self.action = ("abort", raison)

    def continue_(self):
        self.action = ("continue", None)


class FausseRequete:
    def __init__(self, methode: str, url: str):
        self.method = methode
        self.url = url


@pytest.fixture()
def module():
    return _conftest()


def _intercepter(module, methode: str, url: str):
    verrou = module.VerrouLectureSeule("test")
    route = FauxRoute()
    verrou.intercepter(route, FausseRequete(methode, url))
    return route


def test_lecture_laisse_passer(module):
    assert _intercepter(module, "GET", "https://x.test/page").action == ("continue", None)


def test_ecriture_est_bloquee(module):
    assert _intercepter(module, "POST", "https://x.test/api").action == ("abort", "blockedbyclient")
    assert _intercepter(module, "DELETE", "https://x.test/api/1").action[0] == "abort"
    assert _intercepter(module, "PATCH", "https://x.test/api/1").action[0] == "abort"
    assert _intercepter(module, "PUT", "https://x.test/api/1").action[0] == "abort"


def test_connexion_est_autorisee(module):
    verrou = module.VerrouLectureSeule("test")
    verrou.connexion_en_cours = True
    route = FauxRoute()
    verrou.intercepter(route, FausseRequete("POST", "https://x.test/login"))
    assert route.action == ("continue", None)


def test_ecriture_interdite_bloquee_meme_verrou_leve(module, monkeypatch):
    monkeypatch.setattr(module, "VERROU_ACTIF", False)
    monkeypatch.setattr(module, "ECRITURES_INTERDITES", ["/paiement"])
    route = _intercepter(module, "POST", "https://x.test/paiement/valider")
    assert route.action == ("abort", "blockedbyclient")


def test_post_de_lecture_declare_est_autorise(module, monkeypatch):
    monkeypatch.setattr(module, "POST_LECTURE", ["/api/recherche"])
    route = _intercepter(module, "POST", "https://x.test/api/recherche")
    assert route.action == ("continue", None)
