"""
Passage automatique règles -> IA. Lu à la fin d'une exécution « tests » :
recommande l'IA quand le site dépasse ce que les règles savent tester.
"""
import json
import pathlib

MIN_PAGES = 3


def _json(fichier: pathlib.Path):
    try:
        return json.loads(fichier.read_text(encoding="utf-8")) if fichier.exists() else None
    except ValueError:
        return None


def connexion_echouee(details: list[dict]) -> bool:
    """Vrai seulement si l'outil n'a pas réussi à se connecter.

    Ne comptent pas : une erreur du serveur relevée après une connexion réussie, ni un site injoignable
    (l'IA n'y accéderait pas mieux).
    """
    return any("test_connexion_reussie" in d["test"]
               and "Erreurs serveur après connexion" not in d["message"]
               and "net::ERR_" not in d["message"] for d in details)


def raisons(dossier: pathlib.Path, details: list[dict]) -> list[str]:
    r = []
    if connexion_echouee(details):
        r.append("la connexion automatique a échoué")
    pages = _json(dossier / "exploration.json")
    if isinstance(pages, list) and len(pages) < MIN_PAGES:
        r.append(f"seulement {len(pages)} page(s) découverte(s) par les liens")
    form = _json(dossier / "formulaires.json") or {}
    for a in form.get("assistants", []):
        r.append(f"parcours en plusieurs étapes non couvert : {a['route']} / {a['formulaire']}")
    return r


def decision(profil: dict, dossier: pathlib.Path, details: list[dict], propositions_ouvertes: bool) -> tuple[str, bool]:
    """Renvoie (texte de recommandation, faut-il lancer la génération IA maintenant ?)."""
    mode = profil.get("mode") or "auto"
    liste = raisons(dossier, details)
    if mode == "ia":
        liste = liste or ["mode IA choisi pour ce profil"]
    if not liste:
        return "", False
    texte = "IA recommandée : " + " ; ".join(liste)
    if mode == "regles":
        return texte + " (mode « règles » : suggestion seulement)", False
    if propositions_ouvertes:
        return texte + " (une proposition est déjà en cours ou à valider)", False
    return texte + " → génération IA mise en file", True
