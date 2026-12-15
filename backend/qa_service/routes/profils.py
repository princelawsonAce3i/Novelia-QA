"""Applications à tester."""
from fastapi import APIRouter, HTTPException

from ..models import profils
from ..validators import ProfilEntree

router = APIRouter()


def _donnees_profil(entree: ProfilEntree) -> dict:
    """Règle de sécurité : le verrou ne peut être levé que sur un environnement de test."""
    if not entree.verrou and not entree.environnement_test:
        raise HTTPException(400, "Le verrou ne peut être désactivé que si le profil est marqué « environnement de test ».")
    donnees = entree.model_dump(exclude={"mot_de_passe"})
    donnees["verrou"] = int(entree.verrou)
    donnees["environnement_test"] = int(entree.environnement_test)
    return donnees


@router.get("/api/profils")
def api_lister_profils():
    return profils.lister()


@router.get("/api/profils/{profil_id}")
def api_lire_profil(profil_id: int):
    p = profils.lire(profil_id)
    if not p:
        raise HTTPException(404, "Profil introuvable")
    return p


@router.post("/api/profils", status_code=201)
def api_creer_profil(entree: ProfilEntree):
    return profils.lire(profils.creer(_donnees_profil(entree), entree.mot_de_passe))


@router.put("/api/profils/{profil_id}")
def api_modifier_profil(profil_id: int, entree: ProfilEntree):
    if not profils.modifier(profil_id, _donnees_profil(entree), entree.mot_de_passe or None):
        raise HTTPException(404, "Profil introuvable")
    return profils.lire(profil_id)


@router.delete("/api/profils/{profil_id}", status_code=204)
def api_supprimer_profil(profil_id: int):
    if not profils.supprimer(profil_id):
        raise HTTPException(404, "Profil introuvable")
