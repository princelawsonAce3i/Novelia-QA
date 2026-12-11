"""Score de complétude de la découverte.

Quatre composantes, toutes mesurables, pour ne pas prétendre avoir « tout vu » :
  - couverture des actions sûres   (cliquées / détectées)       40 %
  - couverture des formulaires     (décrits / rencontrés)       20 %
  - stabilité                      (états sans erreur)          20 %
  - richesse des parcours          (parcours / écrans)          20 %
"""
from __future__ import annotations


def _borne(valeur: float) -> float:
    return max(0.0, min(1.0, valeur))


def calculer(graphe, parcours: list[dict], verrou, erreurs: list[str]) -> dict:
    stats = graphe.statistiques()

    actions_sures = {
        (n["id"], a["texte"], a["kind"])
        for n in graphe.noeuds.values()
        for a in n["actions"]
        if a.get("sure") and a.get("type") not in ("fermeture", "exclu")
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

    erreurs_http = [e for e in erreurs if "HTTP" in e or "JavaScript" in e]
    stabilite = 1.0 - _borne(len(erreurs_http) / max(1, stats["noeuds"] * 2))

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
            "erreurs": len(erreurs_http),
            "requetes_bloquees": len(verrou.bloquees) if verrou else 0,
        },
    }
