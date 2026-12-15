"""Graphe d'états : nœuds = écrans, arêtes = actions explorées."""
from __future__ import annotations

from . import empreinte


class Graphe:
    def __init__(self):
        self.noeuds: dict[str, dict] = {}
        self.aretes: list[dict] = []
        self._par_empreinte: dict[str, str] = {}

    def __len__(self) -> int:
        return len(self.noeuds)

    def obtenir_ou_ajouter(self, description: dict, profondeur: int = 0,
                           chemin: list[dict] | None = None) -> tuple[str, bool]:
        """Renvoie (id du nœud, nouveau ?).

        `chemin` est la suite d'actions permettant de revenir à cet écran depuis
        la racine. C'est ce qui rend l'exploration rejouable, y compris pour les
        écrans qui n'ont pas d'URL propre (panneaux, formulaires dépliés).
        """
        cle = empreinte.signature(description)
        if cle in self._par_empreinte:
            return self._par_empreinte[cle], False
        identifiant = f"n{len(self.noeuds) + 1}"
        self._par_empreinte[cle] = identifiant
        self.noeuds[identifiant] = {
            "id": identifiant,
            "empreinte": cle,
            "url": description.get("url", ""),
            "titre": _titre(description),
            "profondeur": profondeur,
            "chemin": list(chemin or []),
            "titres": description.get("titres", []),
            "actions": description.get("actions", []),
            "formulaires": description.get("formulaires", []),
            "tableaux": description.get("tableaux", []),
            "dialogues": description.get("dialogues", []),
            "texte": description.get("texte", ""),
        }
        return identifiant, True

    def ajouter_arete(self, source: str, cible: str, action: dict, requetes: list[dict] | None = None) -> dict:
        for existante in self.aretes:
            if (existante["source"] == source and existante["cible"] == cible
                    and existante["action"].get("texte") == action.get("texte")
                    and existante["action"].get("kind") == action.get("kind")):
                return existante
        arete = {
            "source": source,
            "cible": cible,
            "action": {
                "texte": action.get("texte", ""),
                "type": action.get("type", ""),
                "kind": action.get("kind", ""),
            },
            "nouvel_etat": cible not in {a["cible"] for a in self.aretes},
            "requetes": requetes or [],
        }
        self.aretes.append(arete)
        return arete

    def vers_json(self) -> dict:
        return {"noeuds": list(self.noeuds.values()), "aretes": self.aretes}

    def statistiques(self) -> dict:
        actions = [a for n in self.noeuds.values() for a in n["actions"]]
        return {
            "noeuds": len(self.noeuds),
            "aretes": len(self.aretes),
            "actions_detectees": len(actions),
            "actions_sures": len([a for a in actions if a.get("sure")]),
            "formulaires": len([f for n in self.noeuds.values() for f in n["formulaires"]]),
            "tableaux": len([t for n in self.noeuds.values() for t in n["tableaux"]]),
            "dialogues": len([d for n in self.noeuds.values() for d in n["dialogues"]]),
        }


def _titre(description: dict) -> str:
    titres = [t for t in description.get("titres", []) if empreinte.titre_informatif(t)]
    if not titres:
        document = description.get("titre_document") or ""
        if empreinte.titre_informatif(document):
            return document[:100]
        return (document or description.get("url") or "")[:100]
    # Un panneau ou un formulaire déplié porte souvent son propre titre :
    # on garde le titre de page et on ajoute le titre le plus spécifique.
    if len(titres) > 1 and titres[-1] != titres[0] and len(titres[-1]) <= 60:
        return f"{titres[0]} — {titres[-1]}"[:100]
    return titres[0][:100]
