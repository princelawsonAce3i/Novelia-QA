"""Rapport direction : constats justes, textes échappés, réseau coupé jamais compté comme anomalie."""
import json

import pytest

from qa_service.services import rapport_direction as rd

PROFIL = {"nom": "Appli", "url": "https://exemple.test/#/login"}


def _execution(**extra):
    return {"id": 7, "type": "tests", "statut": "termine", "profil_nom": "Appli",
            "debut": "2026-12-14T08:00:00", "fin": "2026-12-14T08:04:12", **extra}


def _page(route, etat="OK", problemes=(), titre=None):
    return {"route": route, "titre": titre or route, "etat": etat, "problemes": list(problemes),
            "avertissements": [], "capture": ""}


def _junit(dossier, *cas):
    corps = "".join(f'<testcase classname="tests.generique.{m}" name="{n}">'
                    + (f'<failure message="{msg}"/>' if msg else "") + "</testcase>" for m, n, msg in cas)
    (dossier / "resultats.xml").write_text(f"<testsuites><testsuite>{corps}</testsuite></testsuites>", encoding="utf-8")


def _ecrire(dossier, nom, donnees):
    (dossier / nom).write_text(json.dumps(donnees), encoding="utf-8")


@pytest.mark.parametrize("brut, attendu", [
    ("AccueilSegucesInformations des factures", "Seguces › Informations des factures"),
    ("AccueilPI-SPISouscription Agence", "PI-SPI › Souscription Agence"),
    ("AccueilSegucesHistorique des DFUs traités", "Seguces › Historique des DFUs traités"),
    ("Gestion des clients", "Gestion des clients"),
    ("Accueil", "Accueil"),
    ("", "Page sans titre"),
])
def test_titres_lisibles(brut, attendu):
    assert rd.nettoyer_titre(brut) == attendu


def test_une_panne_sur_plusieurs_pages_fait_un_seul_probleme(tmp_path):
    ko = "HTTP 502 : GET https://exemple.test/seguce/{}?nom=SECRET"
    _ecrire(tmp_path, "exploration.json", [
        _page("a", "KO", [ko.format("x"), "Console : Failed to load resource"]),
        _page("b", "KO", [ko.format("y")]), _page("c")])
    a = rd.analyser(_execution(), PROFIL, tmp_path)
    assert len(a["problemes"]) == 1
    assert a["problemes"][0]["pages"] == ["A", "B"]
    assert a["verdict"]["couleur"] == "rouge"
    assert "SECRET" not in rd.en_html(a)


def test_site_injoignable_n_est_pas_une_anomalie(tmp_path):
    _junit(tmp_path, ("test_00_verrou", "test_verrou_bloque_les_ecritures[POST]", "Page.goto: net::ERR_CONNECTION_TIMED_OUT"))
    a = rd.analyser(_execution(), PROFIL, tmp_path)
    assert a["injoignable"] and not a["problemes"]
    assert "ne répondait pas" in a["verdict"]["titre"]


def test_controle_non_abouti_n_est_pas_une_anomalie(tmp_path):
    _ecrire(tmp_path, "exploration.json", [_page("a")])
    _junit(tmp_path, ("test_03_formulaires", "test_formulaires_et_recherches[chromium]", "TimeoutError: Timeout 30000ms exceeded."))
    a = rd.analyser(_execution(), PROFIL, tmp_path)
    assert not a["problemes"]
    assert any("formulaires" in t for t in a["non_verifies"])
    assert a["verdict"]["couleur"] == "orange"


def test_erreur_a_la_connexion_regroupee_et_mineure(tmp_path):
    _ecrire(tmp_path, "exploration.json", [_page("a")])
    msg = "HTTP 401 : GET https://exemple.test/backend/info"
    _junit(tmp_path, ("test_01_connexion", "test_page_connexion_s_affiche", msg + "#x1B[0m"),
           ("test_01_connexion", "test_connexion_reussie", msg + "']"))
    a = rd.analyser(_execution(), PROFIL, tmp_path)
    assert [p["gravite"] for p in a["problemes"]] == ["basse"]
    assert ("Connexion avec le compte de test", "ok", "Le compte accède à l'application") in a["controles"]


def test_decouverte_dedoublonne_et_ignore_l_ecran_en_chargement(tmp_path):
    noeud = {"formulaires": [], "tableaux": [], "actions": []}
    _ecrire(tmp_path, "carte.json", {"noeuds": [
        {"id": "n1", "titre": "Chargement", "url": "u/home", "profondeur": 0, **noeud},
        {"id": "n2", "titre": "Accueil", "url": "u/home", "profondeur": 1, **noeud},
        {"id": "n3", "titre": "Clients", "url": "u/clients", "profondeur": 1, **noeud},
        {"id": "n4", "titre": "Clients", "url": "u/clients", "profondeur": 2, **noeud}]})
    a = rd.analyser(_execution(type="decouverte"), PROFIL, tmp_path)
    assert [e["nom"] for e in a["ecrans"]] == ["Accueil", "Clients"]


def test_texte_du_site_echappe(tmp_path):
    _ecrire(tmp_path, "exploration.json", [_page("a", titre="<script>alert(1)</script>")])
    html = rd.en_html(rd.analyser(_execution(), PROFIL, tmp_path))
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_dossier_vide_ne_casse_pas(tmp_path):
    for type_ in ("tests", "essai", "decouverte"):
        assert "</html>" in rd.en_html(rd.analyser(_execution(type=type_, statut="erreur", fin=None), None, tmp_path))


def test_pas_de_rapport_pour_une_generation_ia():
    assert not rd.disponible(_execution(type="generation_ia"))
    assert not rd.disponible(_execution(statut="en_cours"))


def test_panne_revue_pendant_la_saisie_n_est_pas_comptee_deux_fois(tmp_path):
    ko = "HTTP 502 : GET https://exemple.test/seguce/{}"
    _ecrire(tmp_path, "exploration.json", [_page("a", "KO", [ko.format("x")]), _page("b")])
    _ecrire(tmp_path, "formulaires.json", {"cas": [
        {"route": r, "formulaire": "", "regle": "serveur", "champ": "", "valeur": "", "etat": "KO",
         "detail": ko.format(u), "capture": ""} for r, u in [("a", "x"), ("b", "y")]]})
    problemes = rd.analyser(_execution(), PROFIL, tmp_path)["problemes"]
    assert len(problemes) == 1
    assert problemes[0]["pages"] == ["A"] and len(problemes[0]["technique"]) == 2
