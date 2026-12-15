"""Données acceptées par l'API, vérifiées avant tout traitement."""
from pydantic import BaseModel, Field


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
    regles_metier: str = Field(default="", max_length=8000)  # une règle par ligne, transmise à l'IA


class CasEntree(BaseModel):
    numero: str = Field(min_length=1, max_length=40, pattern=r"[A-Za-z0-9]")
    scenario: str = Field(min_length=1, max_length=2000)
    attendu: str = Field(min_length=1, max_length=2000)


class CahierEntree(BaseModel):
    donnees: str = Field(default="", max_length=8000)  # données de test utiles à l'IA
    cas: list[CasEntree] = Field(max_length=500)


class NumeroEntree(BaseModel):
    numero: str = Field(min_length=1, max_length=40)


class ChoixEntree(BaseModel):
    numeros: list[str] = Field(min_length=1, max_length=500)


class SecretEntree(BaseModel):
    cle: str
    valeur: str = ""  # vide = supprimer
