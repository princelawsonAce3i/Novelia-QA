"""
Ligne de commande de la découverte :

    python -m qa_service.services.decouverte --url https://exemple.test [--utilisateur ... --mot-de-passe ...]

Écrit carte.json, parcours.json, decouverte.json et verrou.json dans --sortie.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys

from .moteur import Decouvreur, Options


def _liste(texte: str) -> tuple[str, ...]:
    return tuple(t.strip() for t in (texte or "").split(",") if t.strip())


def construire_options(args) -> Options:
    return Options(
        url=args.url,
        login_url=args.login_url or "",
        utilisateur=args.utilisateur or "",
        mot_de_passe=args.mot_de_passe or "",
        sel_user=args.sel_user or "",
        sel_pass=args.sel_pass or "",
        sel_submit=args.sel_submit or "",
        post_lecture=_liste(args.post_lecture),
        ecritures_interdites=_liste(args.ecritures_interdites),
        erreurs_connues=_liste(args.erreurs_connues),
        texte_chargement=_liste(args.texte_chargement),
        verrou=not args.verrou_leve,
        profondeur_max=args.profondeur,
        pages_max=args.pages,
        actions_max=args.actions,
        lenteur=args.lenteur,
        headless=not args.visible,
        navigateur=args.navigateur,
        captures=not args.sans_captures,
    )


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Découverte automatique d'une application web (lecture seule).")
    p.add_argument("--url", required=True)
    p.add_argument("--login-url", default="")
    p.add_argument("--utilisateur", default="")
    p.add_argument("--mot-de-passe", default="")
    p.add_argument("--sel-user", default="")
    p.add_argument("--sel-pass", default="")
    p.add_argument("--sel-submit", default="")
    p.add_argument("--post-lecture", default="")
    p.add_argument("--ecritures-interdites", default="")
    p.add_argument("--erreurs-connues", default="")
    p.add_argument("--texte-chargement", default="")
    p.add_argument("--profondeur", type=int, default=3)
    p.add_argument("--pages", type=int, default=30)
    p.add_argument("--actions", type=int, default=12)
    p.add_argument("--lenteur", type=int, default=0)
    p.add_argument("--navigateur", default="chrome", help="canal Chrome (chrome, msedge) ou vide")
    p.add_argument("--visible", action="store_true", help="afficher Chrome (sinon sans fenêtre)")
    p.add_argument("--sans-captures", action="store_true")
    p.add_argument("--verrou-leve", action="store_true", help="réservé aux environnements de test")
    p.add_argument("--sortie", default="../automation/reports/decouverte")
    args = p.parse_args(argv)

    options = construire_options(args)
    resultat = Decouvreur(options, journal=print).executer(pathlib.Path(args.sortie))
    score = resultat["score"]
    print(json.dumps({"score": score["global"], "composantes": score["composantes"],
                      "compteurs": score["compteurs"], "sortie": args.sortie}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
