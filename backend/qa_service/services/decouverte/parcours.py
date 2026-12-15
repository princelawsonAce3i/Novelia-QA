"""
Minage des parcours métier à partir du graphe.

Ce n'est pas de l'IA : ce sont des règles lisibles, donc vérifiables. Chaque
parcours candidat porte sa confiance et la source qui l'a fait apparaître.
L'IA pourra ensuite enrichir (nom, oracle) sans inventer la structure.
"""
from __future__ import annotations

import re

MOTIF_ETAPE = re.compile(r"\b(suivant|continuer|next|étape|etape|step)\b", re.I)
MOTIF_OUVRIR = re.compile(r"^\s*(\+\s*)?(nouveau|nouvelle|ajouter|créer|creer|add|new|ouvrir)\b", re.I)

CRITICITE_HAUTE = re.compile(r"\b(paiement|virement|transfert|remboursement|débit|debit|crédit|credit|validation)\b", re.I)
CRITICITE_MOYENNE = re.compile(r"\b(facture|montant|solde|client|compte|transaction|contrat|budget)\b", re.I)

ORACLES = {
    "consultation": "L'écran s'affiche sans erreur HTTP/JS et son titre attendu est présent.",
    "formulaire": "Les champs obligatoires vides sont refusés ; aucune écriture n'est envoyée.",
    "assistant": "Chaque étape s'affiche, le retour conserve les données, aucun envoi final.",
    "gestion": "La liste s'affiche et l'ouverture du formulaire ne déclenche aucune écriture.",
}


def _criticite(noeud: dict) -> str:
    texte = " ".join([noeud.get("titre", "")] + [a.get("texte", "") for a in noeud.get("actions", [])])
    if CRITICITE_HAUTE.search(texte):
        return "haute"
    if CRITICITE_MOYENNE.search(texte):
        return "moyenne"
    return "basse"


def _parcours(identifiant: int, nom: str, type_: str, noeuds: list[str], etapes: list[dict],
              criticite: str, confiance: float, sources: list[str]) -> dict:
    return {
        "id": f"p{identifiant}",
        "nom": nom[:120],
        "type": type_,
        "noeuds": noeuds,
        "etapes": etapes,
        "oracle": ORACLES[type_],
        "criticite": criticite,
        "confiance": round(confiance, 2),
        "sources": sources,
    }


def extraire(graphe) -> list[dict]:
    noeuds = graphe.noeuds
    aretes = graphe.aretes
    entrantes: dict[str, list[dict]] = {}
    for arete in aretes:
        entrantes.setdefault(arete["cible"], []).append(arete)

    parcours: list[dict] = []
    vus: set[tuple[str, str]] = set()

    def ajouter(nom, type_, cibles, etapes, confiance, sources):
        cle = (type_, "|".join(cibles))
        if cle in vus:
            return
        vus.add(cle)
        noeud_principal = noeuds.get(cibles[-1], {})
        parcours.append(
            _parcours(len(parcours) + 1, nom, type_, cibles, etapes,
                      _criticite(noeud_principal), confiance, sorted(set(sources)))
        )

    for identifiant, noeud in noeuds.items():
        if noeud.get("profondeur", 0) == 0:
            continue
        arrivees = entrantes.get(identifiant, [])
        if not arrivees:
            continue

        # 1. Consultation : un écran atteint par navigation.
        navigations = [a for a in arrivees if a["action"].get("type") == "navigation"]
        if navigations:
            sources = [f"lien:{a['action']['texte']}" for a in navigations]
            confiance = 0.75 if len(navigations) > 1 else 0.6
            ajouter(f"Consulter — {noeud['titre']}", "consultation", [identifiant],
                    [{"noeud": identifiant, "action": a["action"]["texte"]} for a in navigations[:1]],
                    confiance, sources)

        # 2. Formulaire : l'écran contient des champs.
        if noeud.get("formulaires"):
            champs = sum(len(f.get("champs", [])) for f in noeud["formulaires"])
            confiance = 0.75 if champs >= 3 else 0.65
            ajouter(f"Renseigner — {noeud['titre']}", "formulaire", [identifiant],
                    [{"noeud": identifiant, "action": "saisie"}], confiance,
                    [f"formulaire:{len(noeud['formulaires'])}", f"champs:{champs}"])

        # 3. Assistant : enchaînement d'étapes.
        etapes = [a for a in aretes if a["source"] == identifiant and MOTIF_ETAPE.search(a["action"].get("texte", ""))]
        if etapes:
            chaine, courant = [identifiant], identifiant
            actions = []
            for _ in range(6):
                sortie = next((a for a in aretes if a["source"] == courant
                               and MOTIF_ETAPE.search(a["action"].get("texte", ""))), None)
                if not sortie or sortie["cible"] in chaine:
                    break
                chaine.append(sortie["cible"])
                actions.append({"noeud": sortie["cible"], "action": sortie["action"]["texte"]})
                courant = sortie["cible"]
            ajouter(f"Assistant — {noeud['titre']}", "assistant", chaine,
                    [{"noeud": identifiant, "action": "début"}] + actions, 0.8,
                    [f"étape:{a['action']['texte']}" for a in etapes])

        # 4. Gestion : une liste qui mène à un formulaire d'ouverture.
        if noeud.get("tableaux"):
            for arete in aretes:
                if arete["source"] != identifiant:
                    continue
                cible = noeuds.get(arete["cible"], {})
                if cible.get("formulaires") or MOTIF_OUVRIR.search(arete["action"].get("texte", "")):
                    ajouter(f"Gérer — {noeud['titre']}", "gestion", [identifiant, arete["cible"]],
                            [{"noeud": identifiant, "action": "liste"},
                             {"noeud": arete["cible"], "action": arete["action"]["texte"]}],
                            0.7, [f"tableau:{len(noeud['tableaux'])}", "ouverture"])

    return parcours


def statistiques(parcours: list[dict]) -> dict:
    par_type: dict[str, int] = {}
    for p in parcours:
        par_type[p["type"]] = par_type.get(p["type"], 0) + 1
    return {
        "total": len(parcours),
        "par_type": par_type,
        "confiance_moyenne": round(sum(p["confiance"] for p in parcours) / len(parcours), 2) if parcours else 0,
        "criticite_haute": len([p for p in parcours if p["criticite"] == "haute"]),
    }
