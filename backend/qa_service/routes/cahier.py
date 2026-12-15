"""Cahier de test d'une application : import, modification, écriture des tests par l'IA."""
from typing import Annotated

from fastapi import APIRouter, Body, HTTPException

from ..config import AUTOMATION
from ..models import profils
from ..services import cahier, executions
from ..validators import CahierEntree, ChoixEntree, NumeroEntree

router = APIRouter(prefix="/api/profils/{profil_id}/cahier")


def _avec_etat(profil_id: int) -> dict:
    if not profils.lire(profil_id):
        raise HTTPException(404, "Profil introuvable")
    contenu = profils.lire_cahier(profil_id)
    pack = AUTOMATION / executions.dossier_pack(profil_id)
    for c in contenu["cas"]:
        c["en_place"] = (pack / cahier.nom_fichier(c["numero"])).exists()  # un test accepté est rejoué à chaque lancement
    return contenu


@router.get("")
def api_lire_cahier(profil_id: int):
    return _avec_etat(profil_id)


@router.post("/lire")
def api_lire_fichier(profil_id: int, nom: str, contenu: Annotated[bytes, Body(media_type="application/octet-stream")]):
    """Lit un fichier ou un texte collé et renvoie les cas trouvés. Rien n'est encore enregistré."""
    existants = {cahier.cle(c["numero"]) for c in _avec_etat(profil_id)["cas"]}
    try:
        trouves = cahier.lire(nom, contenu)
    except cahier.CahierIllisible as e:
        raise HTTPException(400, str(e))
    # Les numéros inventés par l'outil ne doivent pas écraser ceux déjà présents
    sans_numero = [c for c in trouves if not cahier.cle(c["numero"])]
    avec_numero = cahier.numeroter([c for c in trouves if cahier.cle(c["numero"])])
    pris = existants | {cahier.cle(c["numero"]) for c in avec_numero}
    return {"cas": avec_numero + cahier.numeroter(sans_numero, pris)}


@router.put("")
def api_enregistrer_cahier(profil_id: int, entree: CahierEntree):
    _avec_etat(profil_id)
    cles = [cahier.cle(c.numero) for c in entree.cas]
    doublons = sorted({c.numero for c in entree.cas if cles.count(cahier.cle(c.numero)) > 1})
    if doublons:
        raise HTTPException(400, f"Numéro utilisé deux fois : {', '.join(doublons[:5])}")
    profils.enregistrer_cahier(profil_id, entree.donnees, [c.model_dump() for c in entree.cas])
    return _avec_etat(profil_id)


@router.post("/generer", status_code=202)
def api_generer_cahier(profil_id: int, entree: ChoixEntree):
    choisis = [{k: c[k] for k in ("numero", "scenario", "attendu")}
               for c in _avec_etat(profil_id)["cas"] if c["numero"] in set(entree.numeros)]
    if not choisis:
        raise HTTPException(400, "Aucun de ces cas n'est dans le cahier enregistré")
    prop_id, _ = executions.generer(profil_id, f"Cahier de test, {len(choisis)} cas", choisis)
    return profils.lire_proposition(prop_id)


@router.post("/enregistrer", status_code=202)
def api_enregistrer_cas(profil_id: int, entree: NumeroEntree):
    """Ouvre Chrome : l'utilisateur joue le cas une fois, l'outil en fait un test. Sans IA."""
    cas = next((c for c in _avec_etat(profil_id)["cas"] if c["numero"] == entree.numero), None)
    if not cas:
        raise HTTPException(404, "Ce cas n'est pas dans le cahier enregistré")
    cas.pop("en_place")
    return profils.lire_execution(executions.lancer(profil_id, "enregistrement", cas=cas))
