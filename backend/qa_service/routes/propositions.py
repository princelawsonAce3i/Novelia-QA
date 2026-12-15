"""Mode IA : propositions de tests, validées par un humain."""
import json
import shutil

from fastapi import APIRouter, HTTPException

from ..config import AUTOMATION
from ..models import profils
from ..services import cahier, executions
from ..services.ia import generation
from .executions import avec_liens

router = APIRouter()


def _proposition_detaillee(p: dict) -> dict:
    d = generation.dossier_proposition(p["id"])
    fichiers = {}
    if d.is_dir():
        for f in sorted(d.iterdir()):
            if f.is_file() and f.suffix in (".py", ".md") and f.name != "mission.md":
                fichiers[f.name] = f.read_text(encoding="utf-8", errors="replace")
    proxy = d / "proxy.json"
    p["fichiers"] = fichiers
    p["cahier"] = [{**c, "ecrit": cahier.nom_fichier(c["numero"]) in fichiers} for c in cahier.lire_json(d)]
    p["proxy"] = json.loads(proxy.read_text(encoding="utf-8")) if proxy.exists() else None
    return p


def _proposition(proposition_id: int) -> dict:
    p = profils.lire_proposition(proposition_id)
    if not p:
        raise HTTPException(404, "Proposition introuvable")
    return p


@router.post("/api/profils/{profil_id}/generer", status_code=202)
def api_generer(profil_id: int):
    try:
        prop_id, _ = executions.generer(profil_id, "demande manuelle")
    except KeyError:
        raise HTTPException(404, "Profil introuvable")
    return profils.lire_proposition(prop_id)


@router.get("/api/propositions")
def api_lister_propositions():
    return profils.lister_propositions()


@router.get("/api/propositions/{proposition_id}")
def api_lire_proposition(proposition_id: int):
    return _proposition_detaillee(_proposition(proposition_id))


@router.post("/api/propositions/{proposition_id}/essayer", status_code=202)
def api_essayer(proposition_id: int):
    p = _proposition(proposition_id)
    if p["statut"] not in ("a_valider", "acceptee"):
        raise HTTPException(409, "Seule une proposition terminée peut être essayée")
    return avec_liens(profils.lire_execution(executions.lancer(p["profil_id"], "essai", proposition_id)))


@router.post("/api/propositions/{proposition_id}/accepter")
def api_accepter(proposition_id: int):
    p = _proposition(proposition_id)
    if p["statut"] != "a_valider":
        raise HTTPException(409, "Seule une proposition « à valider » peut être acceptée")
    source = generation.dossier_proposition(proposition_id)
    pack = AUTOMATION / executions.dossier_pack(p["profil_id"])
    pack.mkdir(parents=True, exist_ok=True)
    suivis = cahier.lire_json(source)
    copies = []
    for f in sorted(source.glob("test_*.py")):
        if suivis and f.name.startswith("test_cas_"):  # un fichier par cas : la nouvelle version remplace l'ancienne
            shutil.copy(f, pack / f.name)
            copies.append(f.name)
            continue
        place = max(8, generation.LONGUEUR_MAX - len(str(pack)) - 4)
        cible = pack / (f"test_p{proposition_id}_{f.stem[5:]}"[:place] + ".py")
        shutil.copy(f, cible)
        copies.append(cible.name)
    if suivis:
        cahier.ecrire_json(pack, cahier.fusionner(cahier.lire_json(pack), [
            c for c in suivis if (pack / cahier.nom_fichier(c["numero"])).exists() or c.get("raison")]))
    profils.maj_proposition(proposition_id, statut="acceptee")
    return {"statut": "acceptee", "pack": executions.dossier_pack(p["profil_id"]), "fichiers": copies}


@router.post("/api/propositions/{proposition_id}/rejeter")
def api_rejeter(proposition_id: int):
    p = _proposition(proposition_id)
    if p["statut"] == "acceptee":
        raise HTTPException(409, "Proposition déjà acceptée : retirer les fichiers du pack à la main")
    profils.maj_proposition(proposition_id, statut="rejetee")
    return {"statut": "rejetee"}
