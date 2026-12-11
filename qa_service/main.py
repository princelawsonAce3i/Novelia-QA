"""
Service QA Auto : API + page web pour lancer les tests lecture seule sur une application.
À lancer UNIQUEMENT sur 127.0.0.1 (voir lancer_serveur.ps1).
"""
import asyncio
import json
import pathlib
import shutil
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import executions, profils
from .ia import generation

STATIQUE = pathlib.Path(__file__).parent / "static"


@asynccontextmanager
async def cycle_de_vie(app: FastAPI):
    profils.initialiser()
    executions.demarrer()
    yield


app = FastAPI(title="QA Auto", lifespan=cycle_de_vie)
profils.DOSSIER_RUNS.mkdir(parents=True, exist_ok=True)
app.mount("/rapports", StaticFiles(directory=profils.DOSSIER_RUNS), name="rapports")


class ProfilEntree(BaseModel):
    nom: str = Field(min_length=1)
    url: str = Field(pattern=r"^https?://")
    login_url: str = ""
    utilisateur: str = ""
    mot_de_passe: str = ""  # vide en modification = conserver l'actuel
    sel_user: str = ""
    sel_pass: str = ""
    sel_submit: str = ""
    post_lecture: str = ""
    texte_chargement: str = ""
    erreurs_connues: str = ""
    pack: str = Field(default="generique", pattern=r"^(generique|novelia)$")
    lenteur: int = Field(default=300, ge=0, le=5000)
    verrou: bool = True
    environnement_test: bool = False
    ecritures_interdites: str = ""
    mode: str = Field(default="auto", pattern=r"^(regles|ia|auto)$")
    agent_ia: str = Field(default="opencode", pattern=r"^(opencode|claude)$")
    modele_ia: str = ""


def _donnees_profil(entree: ProfilEntree) -> dict:
    """Règle de sécurité : le verrou ne peut être levé que sur un environnement de test."""
    if not entree.verrou and not entree.environnement_test:
        raise HTTPException(400, "Le verrou ne peut être désactivé que si le profil est marqué « environnement de test ».")
    donnees = entree.model_dump(exclude={"mot_de_passe"})
    donnees["verrou"] = int(entree.verrou)
    donnees["environnement_test"] = int(entree.environnement_test)
    return donnees


@app.get("/")
def accueil():
    return FileResponse(STATIQUE / "index.html")


# --- Profils ----------------------------------------------------------------
@app.get("/api/profils")
def api_lister_profils():
    return profils.lister()


@app.get("/api/profils/{profil_id}")
def api_lire_profil(profil_id: int):
    p = profils.lire(profil_id)
    if not p:
        raise HTTPException(404, "Profil introuvable")
    return p


@app.post("/api/profils", status_code=201)
def api_creer_profil(entree: ProfilEntree):
    return profils.lire(profils.creer(_donnees_profil(entree), entree.mot_de_passe))


@app.put("/api/profils/{profil_id}")
def api_modifier_profil(profil_id: int, entree: ProfilEntree):
    if not profils.modifier(profil_id, _donnees_profil(entree), entree.mot_de_passe or None):
        raise HTTPException(404, "Profil introuvable")
    return profils.lire(profil_id)


@app.delete("/api/profils/{profil_id}", status_code=204)
def api_supprimer_profil(profil_id: int):
    if not profils.supprimer(profil_id):
        raise HTTPException(404, "Profil introuvable")


# --- Réglages : clés d'API (jamais renvoyées) -------------------------------
class SecretEntree(BaseModel):
    cle: str
    valeur: str = ""  # vide = supprimer


@app.get("/api/parametres")
def api_parametres():
    return {"secrets": profils.etat_secrets()}


@app.put("/api/parametres")
def api_definir_parametre(entree: SecretEntree):
    if entree.cle not in profils.SECRETS_CONNUS:
        raise HTTPException(400, "Clé inconnue")
    profils.definir_secret(entree.cle, entree.valeur)
    return {"secrets": profils.etat_secrets()}


# --- Exécutions -------------------------------------------------------------
def _avec_liens(e: dict) -> dict:
    base = f"/rapports/{e['id']}"
    dossier = executions.dossier_execution(e["id"])
    e["details"] = json.loads(e.get("details") or "[]")
    e["liens"] = {
        nom: f"{base}/{fichier}"
        for nom, fichier in [("rapport", "rapport.html"), ("exploration", "exploration.json"),
                             ("verrou", "verrou.json"), ("formulaires", "formulaires.json"),
                             ("proxy", "proxy.json"), ("journal", "journal.txt"),
                             ("carte", "carte.json"), ("parcours", "parcours.json"),
                             ("decouverte", "decouverte.json")]
        if (dossier / fichier).exists()
    }
    return e


@app.post("/api/profils/{profil_id}/lancer", status_code=202)
def api_lancer(profil_id: int):
    try:
        execution_id = executions.lancer(profil_id)
    except KeyError:
        raise HTTPException(404, "Profil introuvable")
    return _avec_liens(profils.lire_execution(execution_id))


@app.post("/api/profils/{profil_id}/decouvrir", status_code=202)
def api_decouvrir(profil_id: int):
    """Découverte automatique : carte des écrans, parcours candidats, score."""
    try:
        execution_id = executions.lancer(profil_id, "decouverte")
    except KeyError:
        raise HTTPException(404, "Profil introuvable")
    return _avec_liens(profils.lire_execution(execution_id))


@app.get("/api/executions")
def api_lister_executions():
    return [_avec_liens(e) for e in profils.lister_executions()]


@app.get("/api/executions/{execution_id}")
def api_lire_execution(execution_id: int):
    e = profils.lire_execution(execution_id)
    if not e:
        raise HTTPException(404, "Exécution introuvable")
    return _avec_liens(e)


# --- Mode IA : propositions de tests (validées par un humain) ----------------
def _proposition_detaillee(p: dict) -> dict:
    d = generation.dossier_proposition(p["id"])
    fichiers = {}
    if d.is_dir():
        for f in sorted(d.iterdir()):
            if f.is_file() and f.suffix in (".py", ".md") and f.name != "mission.md":
                fichiers[f.name] = f.read_text(encoding="utf-8", errors="replace")
    proxy = d / "proxy.json"
    p["fichiers"] = fichiers
    p["proxy"] = json.loads(proxy.read_text(encoding="utf-8")) if proxy.exists() else None
    return p


def _proposition(proposition_id: int) -> dict:
    p = profils.lire_proposition(proposition_id)
    if not p:
        raise HTTPException(404, "Proposition introuvable")
    return p


@app.post("/api/profils/{profil_id}/generer", status_code=202)
def api_generer(profil_id: int):
    try:
        prop_id, _ = executions.generer(profil_id, "demande manuelle")
    except KeyError:
        raise HTTPException(404, "Profil introuvable")
    return profils.lire_proposition(prop_id)


@app.get("/api/propositions")
def api_lister_propositions():
    return profils.lister_propositions()


@app.get("/api/propositions/{proposition_id}")
def api_lire_proposition(proposition_id: int):
    return _proposition_detaillee(_proposition(proposition_id))


@app.post("/api/propositions/{proposition_id}/essayer", status_code=202)
def api_essayer(proposition_id: int):
    p = _proposition(proposition_id)
    if p["statut"] not in ("a_valider", "acceptee"):
        raise HTTPException(409, "Seule une proposition terminée peut être essayée")
    return _avec_liens(profils.lire_execution(executions.lancer(p["profil_id"], "essai", proposition_id)))


@app.post("/api/propositions/{proposition_id}/accepter")
def api_accepter(proposition_id: int):
    p = _proposition(proposition_id)
    if p["statut"] != "a_valider":
        raise HTTPException(409, "Seule une proposition « à valider » peut être acceptée")
    source = generation.dossier_proposition(proposition_id)
    pack = executions.PROJET / executions.dossier_pack(p["profil_id"])
    pack.mkdir(parents=True, exist_ok=True)
    copies = []
    for f in sorted(source.glob("test_*.py")):
        place = max(8, generation.LONGUEUR_MAX - len(str(pack)) - 4)
        cible = pack / (f"test_p{proposition_id}_{f.stem[5:]}"[:place] + ".py")
        shutil.copy(f, cible)
        copies.append(cible.name)
    profils.maj_proposition(proposition_id, statut="acceptee")
    return {"statut": "acceptee", "pack": executions.dossier_pack(p["profil_id"]), "fichiers": copies}


@app.post("/api/propositions/{proposition_id}/rejeter")
def api_rejeter(proposition_id: int):
    p = _proposition(proposition_id)
    if p["statut"] == "acceptee":
        raise HTTPException(409, "Proposition déjà acceptée : retirer les fichiers du pack à la main")
    profils.maj_proposition(proposition_id, statut="rejetee")
    return {"statut": "rejetee"}


@app.get("/api/executions/{execution_id}/flux")
async def api_flux(execution_id: int):
    """Journal en direct (Server-Sent Events). Événement « fin » quand l'exécution est terminée."""
    if not profils.lire_execution(execution_id):
        raise HTTPException(404, "Exécution introuvable")

    async def generer():
        envoye = 0
        while True:
            lignes, fini = executions.journal(execution_id)
            for ligne in lignes[envoye:]:
                yield f"data: {json.dumps(ligne, ensure_ascii=False)}\n\n"
            envoye = len(lignes)
            if fini:
                yield "event: fin\ndata: {}\n\n"
                return
            await asyncio.sleep(0.5)

    return StreamingResponse(generer(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache"})
