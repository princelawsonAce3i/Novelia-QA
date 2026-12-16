"""Profils : création, masquage, conservation du mot de passe, suppression."""
import uuid

import pytest

from qa_service.models import profils


def _donnees(nom: str) -> dict:
    donnees = {champ: "" for champ in profils.CHAMPS_PROFIL}
    donnees.update({"nom": nom, "url": "https://exemple.test", "pack": "generique", "mode": "auto"})
    return donnees


@pytest.fixture()
def profil():
    identifiant = profils.creer(_donnees(f"Profil test {uuid.uuid4().hex[:8]}"), "mot-de-passe")
    yield identifiant
    profils.supprimer(identifiant)


def test_le_mot_de_passe_n_est_jamais_renvoye(profil):
    public = profils.lire(profil)
    assert public["mot_de_passe"] == "••••"
    assert profils.mot_de_passe(profil) == "mot-de-passe"


def test_modification_sans_mot_de_passe_le_conserve(profil):
    donnees = _donnees("Profil renommé")
    assert profils.modifier(profil, donnees, None)
    assert profils.lire(profil)["nom"] == "Profil renommé"
    assert profils.mot_de_passe(profil) == "mot-de-passe"


def test_modification_avec_mot_de_passe_le_remplace(profil):
    assert profils.modifier(profil, _donnees("Profil renommé"), "nouveau")
    assert profils.mot_de_passe(profil) == "nouveau"


def test_suppression():
    identifiant = profils.creer(_donnees("Profil jetable"), "")
    assert profils.supprimer(identifiant)
    assert profils.lire(identifiant) is None


def test_tenant_par_defaut(profil):
    # Multi-tenant prévu dès le schéma, même avec un seul client aujourd'hui.
    assert profils.lire(profil)["tenant_id"] == 1


def test_les_regles_metier_sont_conservees(profil):
    assert profils.modifier(profil, {**_donnees("Profil"), "regles_metier": "Total = somme"}, None)
    assert profils.lire(profil)["regles_metier"] == "Total = somme"


def test_cle_opencode_va_dans_sa_case():
    assert profils.case_du_secret("OPENAI_API_KEY", " oc_sk_abc ") == "OPENCODE_API_KEY"
    assert profils.case_du_secret("OPENAI_API_KEY", "sk-abc") == "OPENAI_API_KEY"
