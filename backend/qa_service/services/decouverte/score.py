"""Score de complétude de la découverte.

Quatre composantes, toutes mesurables, pour ne pas prétendre avoir « tout vu » :
  - couverture des actions sûres   (cliquées / détectées)       40 %
  - couverture des formulaires     (décrits / rencontrés)       20 %
  - stabilité                      (écrans chargés sans erreur) 20 %
  - richesse des parcours          (parcours / écrans)          20 %

La stabilité ne compte que les erreurs du document lui-même. Les erreurs de
requêtes de fond (graphiques, compteurs) sont conservées dans le rapport, avec
leur nombre d'occurrences, mais elles ne font pas croire que l'exploration a échoué.
"""
from __future__ import annotations


def _borne(valeur: float) -> float:
    return max(0.0, min(1.0, valeur))


def calculer(graphe, parcours: list[dict], verrou, erreurs: list[str],
             erreurs_detail: list[dict] | None = None) -> dict:
    stats = graphe.statistiques()

    racine = next(iter(graphe.noeuds.values()), None)
    menu = {(a["texte"], a["kind"]) for a in (racine or {}).get("actions", [])}
    actions_sures = {
        (n["id"], a["texte"], a["kind"])
        for n in graphe.noeuds.values()
        for a in n["actions"]
        if a.get("sure") and a.get("type") not in ("fermeture", "exclu")
        and (n is racine or (a["texte"], a["kind"]) not in menu)  # le menu, présent partout, compte une fois
    }
    actions_cliquees = {
        (a["source"], a["action"]["texte"], a["action"]["kind"])
        for a in graphe.aretes
        if a["action"].get("type") not in ("fermeture", "exclu")
    }
    couverture_actions = len(actions_cliquees & actions_sures) / len(actions_sures) if actions_sures else 1.0

    formulaires = [f for n in graphe.noeuds.values() for f in n["formulaires"]]
    formulaires_decrits = [f for f in formulaires if f.get("champs")]
    couverture_formulaires = len(formulaires_decrits) / len(formulaires) if formulaires else 1.0

    if erreurs_detail is not None:
        erreurs_document = [e for e in erreurs_detail if e.get("document")]
        total_erreurs = len(erreurs_detail)
        occurrences = sum(int(e.get("occurrences") or 0) for e in erreurs_detail)
    else:
        erreurs_document = [e for e in erreurs if "HTTP" in e or "JavaScript" in e]
        total_erreurs = len(erreurs_document)
        occurrences = total_erreurs

    stabilite = 1.0 - _borne(len(erreurs_document) / max(1, stats["noeuds"]))
    richesse = _borne(len(parcours) / max(1, stats["noeuds"]))

    global_ = round(100 * (0.4 * couverture_actions + 0.2 * couverture_formulaires
                           + 0.2 * stabilite + 0.2 * richesse))

    return {
        "global": global_,
        "composantes": {
            "couverture_actions": round(100 * couverture_actions),
            "couverture_formulaires": round(100 * couverture_formulaires),
            "stabilite": round(100 * stabilite),
            "richesse_parcours": round(100 * richesse),
        },
        "compteurs": {
            **stats,
            "actions_cliquees": len(actions_cliquees),
            "actions_sures_detectees": len(actions_sures),
            "parcours": len(parcours),
            "erreurs": total_erreurs,
            "erreurs_occurrences": occurrences,
            "erreurs_document": len(erreurs_document),
            "requetes_bloquees": len(verrou.bloquees) if verrou else 0,
        },
    }
