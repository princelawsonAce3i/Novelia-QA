"""Tests du moteur de découverte : règles pures + exploration réelle d'un site local."""
from __future__ import annotations

import copy
import functools
import http.server
import json
import pathlib
import threading

import pytest

from qa_service.services.decouverte import actions, empreinte, moteur, parcours

SITE = pathlib.Path(__file__).parent / "fixtures" / "site"


# --------------------------------------------------------------- règles pures
@pytest.mark.parametrize("libelle", [
    "Supprimer", "Supprimer la ligne", "Payer la facture", "Réinitialiser le filtre",
    "Annuler le virement", "Delete account",
])
def test_les_actions_destructives_ne_sont_jamais_cliquables(libelle):
    type_, sure, raison = actions.classifier({"texte": libelle, "kind": "bouton"})
    assert type_ in ("destructif", "exclu")
    assert sure is False
    assert raison


@pytest.mark.parametrize("libelle", ["Déconnexion", "Se déconnecter", "Logout"])
def test_la_deconnexion_est_exclue(libelle):
    type_, sure, _ = actions.classifier({"texte": libelle, "kind": "lien"})
    assert type_ == "exclu"
    assert sure is False


@pytest.mark.parametrize("libelle", ["Enregistrer", "Valider", "Créer le client", "Envoyer"])
def test_un_bouton_d_envoi_dans_un_formulaire_est_refuse(libelle):
    type_, sure, _ = actions.classifier({"texte": libelle, "kind": "soumission", "dans_formulaire": True})
    assert type_ == "soumission"
    assert sure is False


@pytest.mark.parametrize("libelle,attendu", [
    ("Nouvelle facture", "ouverture"),
    ("+ Nouveau client", "ouverture"),
    ("Suivant", "etape"),
    ("Rechercher", "recherche"),
    ("Fermer", "fermeture"),
])
def test_les_actions_sans_risque_sont_classees(libelle, attendu):
    type_, sure, _ = actions.classifier({"texte": libelle, "kind": "bouton"})
    assert type_ == attendu
    assert sure is True


def test_un_lien_externe_n_est_pas_explore():
    assert actions.est_interne("https://autre.test/page", "https://app.test") is False
    assert actions.est_interne("https://app.test/page", "https://app.test") is True
    assert actions.est_interne("mailto:x@app.test", "https://app.test") is False


def test_l_empreinte_ignore_les_donnees_qui_changent():
    base = {"url": "https://app.test/factures", "titres": ["Factures"],
            "formulaires": [], "tableaux": [{"colonnes": ["Numéro", "Montant"]}],
            "actions": [{"texte": "Nouvelle facture"}], "dialogues": []}
    autre = copy.deepcopy(base)
    autre["texte"] = "solde 1 200,00 € au 11/12/2026"
    autre["tableaux"] = [{"colonnes": ["Numéro", "Montant"], "lignes": 42}]
    assert empreinte.signature(base) == empreinte.signature(autre)


def test_un_widget_qui_apparait_selon_les_donnees_ne_cree_pas_de_doublon():
    base = {
        "url": "https://app.test/home",
        "titres": ["Tableau de bord", "Montant total des paiements",
                   "Balance des paiements", "Liste des 10 dernières transactions"],
        "formulaires": [], "tableaux": [{"colonnes": ["Produit", "Montant"]}],
        "actions": [{"texte": "Rafraîchir"}], "dialogues": [],
    }
    autre = copy.deepcopy(base)
    autre["titres"] = ["Tableau de bord", "Nombre de factures payées",
                       "Statistiques par mode de paiement",
                       "Montant total des paiements", "Balance des paiements",
                       "Liste des 10 dernières transactions"]
    assert empreinte.signature(base) == empreinte.signature(autre)


def test_deux_ecrans_differents_ont_des_empreintes_differentes():
    a = {"url": "https://app.test/a", "titres": ["A"], "formulaires": [], "tableaux": [],
         "actions": [], "dialogues": []}
    b = {"url": "https://app.test/b", "titres": ["B"], "formulaires": [], "tableaux": [],
         "actions": [], "dialogues": []}
    assert empreinte.signature(a) != empreinte.signature(b)


# --------------------------------------------------------- exploration locale
class _Silencieux(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):  # pragma: no cover - bruit
        pass


@pytest.fixture(scope="module")
def site_local():
    gestionnaire = functools.partial(_Silencieux, directory=str(SITE))
    serveur = http.server.ThreadingHTTPServer(("127.0.0.1", 0), gestionnaire)
    fil = threading.Thread(target=serveur.serve_forever, daemon=True)
    fil.start()
    try:
        yield f"http://127.0.0.1:{serveur.server_port}"
    finally:
        serveur.shutdown()
        serveur.server_close()


@pytest.fixture(scope="module")
def exploration(site_local, tmp_path_factory):
    dossier = tmp_path_factory.mktemp("decouverte")
    options = moteur.Options(
        url=site_local,
        profondeur_max=2,
        pages_max=10,
        actions_max=5,
        headless=True,
        navigateur="chrome",
        captures=False,
    )
    return moteur.Decouvreur(options).executer(dossier), dossier


def test_la_decouverte_voit_plus_loin_que_les_liens(exploration):
    resultat, _ = exploration
    titres = {n["titre"] for n in resultat["carte"]["noeuds"]}
    # « Nouvelle facture » et « Nouveau client » n'existent qu'après un clic :
    # ce sont des écrans, pas des URL présentes dans la page d'accueil.
    assert any("Nouvelle facture" in t for t in titres)
    assert any("Nouveau client" in t for t in titres)
    assert len(resultat["carte"]["noeuds"]) >= 5


def test_aucune_ecriture_n_a_ete_tentee(exploration):
    resultat, _ = exploration
    types_cliques = {a["action"]["type"] for a in resultat["carte"]["aretes"]}
    assert not (types_cliques & {"soumission", "destructif", "exclu"})
    assert resultat["verrou"]["bloquees"] == []


def test_les_parcours_candidats_sont_exploitables(exploration):
    resultat, _ = exploration
    liste = resultat["parcours"]
    assert liste, "aucun parcours candidat"
    for p in liste:
        assert 0 < p["confiance"] <= 1
        assert p["oracle"]
        assert p["criticite"] in ("basse", "moyenne", "haute")
        assert p["noeuds"]
    assert resultat["score"]["global"] > 0


def test_les_artefacts_sont_ecrits_et_relus(exploration):
    resultat, dossier = exploration
    for nom in ("carte.json", "parcours.json", "decouverte.json", "verrou.json"):
        chemin = dossier / nom
        assert chemin.exists(), nom
        json.loads(chemin.read_text(encoding="utf-8"))
    carte = json.loads((dossier / "carte.json").read_text(encoding="utf-8"))
    assert carte["noeuds"] == resultat["carte"]["noeuds"]


# --------------------------------------------------------- stabilité du score
class _GrapheMinimal:
    def __init__(self):
        self.noeuds = {
            "n1": {"id": "n1", "titre": "Accueil", "profondeur": 0, "actions": [],
                   "formulaires": [], "tableaux": [], "dialogues": []},
        }
        self.aretes = []

    def statistiques(self):
        return {"noeuds": len(self.noeuds), "aretes": 0, "actions_detectees": 0,
                "actions_sures": 0, "formulaires": 0, "tableaux": 0, "dialogues": 0}


def test_les_erreurs_de_fond_ne_font_pas_chuter_la_stabilite():
    from qa_service.services.decouverte import score as notation

    detail = [{"message": "HTTP 403 : POST /chart", "methode": "POST", "url": "/chart",
               "statut": 403, "document": False, "occurrences": 323}]
    resultat = notation.calculer(_GrapheMinimal(), [], None, ["HTTP 403 : POST /chart"], detail)
    assert resultat["composantes"]["stabilite"] == 100
    assert resultat["compteurs"]["erreurs"] == 1
    assert resultat["compteurs"]["erreurs_occurrences"] == 323


def test_une_erreur_de_document_fait_chuter_la_stabilite():
    from qa_service.services.decouverte import score as notation

    detail = [{"message": "HTTP 500 : GET /page", "methode": "GET", "url": "/page",
               "statut": 500, "document": True, "occurrences": 1}]
    resultat = notation.calculer(_GrapheMinimal(), [], None, ["HTTP 500 : GET /page"], detail)
    assert resultat["composantes"]["stabilite"] == 0
    assert resultat["compteurs"]["erreurs_document"] == 1


def test_le_minage_ne_produit_pas_de_doublons():
    class FauxGraphe:
        noeuds = {
            "n1": {"id": "n1", "titre": "Accueil", "profondeur": 0, "actions": []},
            "n2": {"id": "n2", "titre": "Factures", "profondeur": 1, "actions": [],
                   "formulaires": [], "tableaux": [], "dialogues": []},
        }
        aretes = [
            {"source": "n1", "cible": "n2", "action": {"texte": "Factures", "type": "navigation", "kind": "lien"}},
            {"source": "n1", "cible": "n2", "action": {"texte": "Factures", "type": "navigation", "kind": "lien"}},
        ]

    liste = parcours.extraire(FauxGraphe())
    cles = [(p["type"], tuple(p["noeuds"])) for p in liste]
    assert len(cles) == len(set(cles))
