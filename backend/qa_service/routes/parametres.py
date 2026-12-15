"""Réglages : clés d'API (jamais renvoyées)."""
from fastapi import APIRouter, HTTPException

from ..models import profils
from ..validators import SecretEntree

router = APIRouter()


@router.get("/api/parametres")
def api_parametres():
    return {"secrets": profils.etat_secrets()}


@router.put("/api/parametres")
def api_definir_parametre(entree: SecretEntree):
    if entree.cle not in profils.SECRETS_CONNUS:
        raise HTTPException(400, "Clé inconnue")
    profils.definir_secret(entree.cle, entree.valeur)
    return {"secrets": profils.etat_secrets()}
