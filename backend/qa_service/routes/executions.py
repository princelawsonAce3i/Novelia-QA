"""Lancements, journal en direct et rapports."""
import asyncio
import json
import re

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse

from ..models import profils
from ..services import executions, rapport_direction

router = APIRouter()


def avec_liens(e: dict) -> dict:
    base = f"/rapports/{e['id']}"
    dossier = executions.dossier_execution(e["id"])
    e["details"] = json.loads(e.get("details") or "[]")
    # Rapport présentable : produit à la demande s'il manque (anciennes exécutions)
    e["rapport"] = None
    if rapport_direction.disponible(e):
        e["rapport"] = {"page": f"/api/executions/{e['id']}/rapport", "pdf": f"/api/executions/{e['id']}/rapport.pdf"}
    e["verdict"] = rapport_direction.verdict(e)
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


@router.post("/api/profils/{profil_id}/lancer", status_code=202)
def api_lancer(profil_id: int):
    try:
        execution_id = executions.lancer(profil_id)
    except KeyError:
        raise HTTPException(404, "Profil introuvable")
    return avec_liens(profils.lire_execution(execution_id))


@router.post("/api/profils/{profil_id}/decouvrir", status_code=202)
def api_decouvrir(profil_id: int):
    """Découverte automatique : carte des écrans, parcours candidats, score."""
    try:
        execution_id = executions.lancer(profil_id, "decouverte")
    except KeyError:
        raise HTTPException(404, "Profil introuvable")
    return avec_liens(profils.lire_execution(execution_id))


@router.get("/api/executions")
def api_lister_executions():
    return [avec_liens(e) for e in profils.lister_executions()]


@router.get("/api/executions/{execution_id}")
def api_lire_execution(execution_id: int):
    e = profils.lire_execution(execution_id)
    if not e:
        raise HTTPException(404, "Exécution introuvable")
    e = avec_liens(e)
    e["cahier"] = rapport_direction.resultats_cahier(executions.dossier_execution(execution_id)) if e["rapport"] else []
    e["chiffres"] = rapport_direction.chiffres(e)
    return e


@router.get("/api/executions/{execution_id}/rapport")
def api_rapport(execution_id: int):
    if not rapport_direction.produire(execution_id, pdf=False):
        raise HTTPException(404, "Pas de rapport pour cette exécution")
    return RedirectResponse(f"/rapports/{execution_id}/{rapport_direction.NOM_HTML}")


@router.get("/api/executions/{execution_id}/rapport.pdf")
def api_rapport_pdf(execution_id: int):
    fichier = rapport_direction.produire(execution_id)
    if not fichier:
        raise HTTPException(404, "Pas de rapport pour cette exécution")
    e = profils.lire_execution(execution_id)
    nom = re.sub(r"[^\w-]+", "-", e["profil_nom"] or "application").strip("-")
    return FileResponse(fichier, media_type="application/pdf",
                        filename=f"Rapport-{nom}-{(e['debut'] or '')[:10]}-n{execution_id}.pdf")


@router.get("/api/executions/{execution_id}/flux")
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
