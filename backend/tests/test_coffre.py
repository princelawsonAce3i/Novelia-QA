"""Coffre de secrets : aller-retour et sélection d'implémentation."""
import pytest

from qa_service.utils import coffre


def test_aller_retour():
    secret = "s3cr3t-é-42"
    chiffre = coffre.proteger(secret)
    assert isinstance(chiffre, bytes)
    assert chiffre != secret.encode("utf-8")
    assert coffre.deproteger(chiffre) == secret


def test_deux_chiffrements_donnent_des_octets_differents():
    # DPAPI ajoute un sel : rien ne doit être devinable par comparaison.
    a = coffre.proteger("meme-texte")
    b = coffre.proteger("meme-texte")
    assert a != b
    assert coffre.deproteger(a) == coffre.deproteger(b) == "meme-texte"


def test_store_inconnu(monkeypatch):
    monkeypatch.setenv("QA_SECRET_STORE", "inexistant")
    coffre._CACHE.clear()
    with pytest.raises(ValueError, match="SecretStore inconnu"):
        coffre.obtenir()
