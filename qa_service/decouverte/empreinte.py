"""
Empreinte d'un état d'écran.

Deux visites du même écran doivent produire la même empreinte, même si les
données affichées changent (dates, montants, compteurs). On ne hachse donc pas
le texte complet, mais la structure : URL normalisée, titres, formulaires,
colonnes de tableaux et libellés d'actions.
"""
from __future__ import annotations

import hashlib
import re
from urllib.parse import urlsplit, urlunsplit


def normaliser_url(url: str) -> str:
    """URL comparable : sans paramètres de suivi, sans ancre vide, sans slash final."""
    parties = urlsplit(url or "")
    chemin = re.sub(r"/+", "/", parties.path)
    chemin = re.sub(r"/index\.(?:html?|php|aspx?)$", "/", chemin)
    chemin = re.sub(r"/+$", "", chemin) or "/"
    fragment = parties.fragment
    if fragment:
        fragment = "/" + fragment.lstrip("/")
        fragment = re.sub(r"/+$", "", fragment)
    return urlunsplit((parties.scheme.lower(), parties.netloc.lower(), chemin, parties.query, fragment))


def _cle_formulaire(formulaire: dict) -> str:
    champs = "|".join(
        sorted(
            (
                (c.get("name") or c.get("id") or c.get("label") or "")
                + ":"
                + (c.get("type") or "")
                for c in formulaire.get("champs", [])
            )
        )
    )
    return f"{formulaire.get('nom', '')}[{champs}]"


def signature(description: dict) -> str:
    """Empreinte courte et stable d'un état d'écran."""
    morceaux = [
        normaliser_url(description.get("url", "")),
        "|".join(description.get("titres", [])[:8]),
        "|".join(sorted(_cle_formulaire(f) for f in description.get("formulaires", []))),
        "|".join(";".join(t.get("colonnes", [])[:8]) for t in description.get("tableaux", [])),
        "|".join(sorted({a.get("texte", "") for a in description.get("actions", [])})),
        f"dialogues={len(description.get('dialogues', []))}",
    ]
    brut = "\n".join(morceaux).lower()
    return hashlib.sha1(brut.encode("utf-8")).hexdigest()[:16]


def est_meme_etat(a: dict, b: dict) -> bool:
    return signature(a) == signature(b)
