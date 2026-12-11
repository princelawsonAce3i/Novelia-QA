"""
Coffre de secrets (mots de passe de profils, clés d'API).

Aujourd'hui : DPAPI Windows. Le compte Windows qui a chiffré est le seul à pouvoir
déchiffrer, et rien n'est écrit en clair sur disque.

Demain (serveur Linux, produit commercial) : ajouter une autre implémentation de
SecretStore et la sélectionner avec QA_SECRET_STORE, sans toucher au reste du code.
Les imports Windows sont faits à l'intérieur des méthodes : le module reste
importable sur une machine qui n'a pas pywin32.
"""
from __future__ import annotations

import os
from abc import ABC, abstractmethod

NOM_DEFAUT = "dpapi"


class SecretStore(ABC):
    """Interface minimale : protéger un texte, le restituer."""

    @abstractmethod
    def proteger(self, texte: str) -> bytes: ...

    @abstractmethod
    def deproteger(self, donnees: bytes) -> str: ...


class DpapiSecretStore(SecretStore):
    """Chiffrement lié au compte Windows courant (win32crypt)."""

    def __init__(self, description: str = "qa-auto"):
        self.description = description

    def proteger(self, texte: str) -> bytes:
        import win32crypt

        return win32crypt.CryptProtectData(
            texte.encode("utf-8"), self.description, None, None, None, 0
        )

    def deproteger(self, donnees: bytes) -> str:
        import win32crypt

        return win32crypt.CryptUnprotectData(donnees, None, None, None, 0)[1].decode("utf-8")


_FABRIQUES = {"dpapi": DpapiSecretStore}
_CACHE: dict[str, SecretStore] = {}


def obtenir() -> SecretStore:
    nom = (os.getenv("QA_SECRET_STORE") or NOM_DEFAUT).strip().lower()
    if nom not in _FABRIQUES:
        raise ValueError(
            f"SecretStore inconnu : {nom!r} (disponibles : {', '.join(sorted(_FABRIQUES))})"
        )
    if nom not in _CACHE:
        _CACHE[nom] = _FABRIQUES[nom]()
    return _CACHE[nom]


def proteger(texte: str) -> bytes:
    return obtenir().proteger(texte)


def deproteger(donnees: bytes) -> str:
    return obtenir().deproteger(donnees)
