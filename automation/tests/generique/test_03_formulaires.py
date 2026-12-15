"""
Mode « règles » : tests générés automatiquement, sans IA, pour toute application.

Pour chaque page du menu :
  R5  Recherche   : un texte du tableau doit être trouvé, un texte bidon doit vider la liste.
  R6  Compteurs   : « N au total » / « a–b sur N » cohérents avec les lignes affichées.
Pour chaque formulaire (boutons « Nouveau / Ajouter / Créer », ou formulaire dans la page) :
  R1  Champ obligatoire vide            -> ne doit pas être envoyé au serveur      (KO sinon)
  R2  Saisie invalide (e-mail, négatif, longueur, lettres) -> ne doit pas partir  (AVERTISSEMENT sinon)
  R3  Bouton Annuler                    -> n'envoie rien                          (KO sinon)
  R4  Création valide QA-AUTO-…         -> seulement si le verrou du profil est levé
                                           (environnement de test) ; doit apparaître dans la liste
  R7  Même libellé obligatoire ici, facultatif ailleurs -> AVERTISSEMENT

Les cas R1 à R3 sont joués avec un blocage forcé des écritures : rien n'est jamais
enregistré par un test négatif, même quand le verrou du profil est levé.

« Rien n'est parti » ne prouve un refus que si une saisie correcte, elle, serait partie. Chaque
formulaire est donc d'abord joué avec des valeurs correctes (envoi bloqué lui aussi). Si rien ne
part, le formulaire est classé « non vérifié » au lieu d'être déclaré conforme.
"""
import os
import re
import time
from collections import defaultdict

import pytest
from test_02_exploration import liens_internes, nom_route

from conftest import VERROU_ACTIF, attendre_chargement, capture, ecrire_json
from helpers.decouverte import (
    MOTIF_ANNULER, MOTIF_ETAPE, MOTIF_OUVRIR, MOTIF_VALIDER, bouton_parmi, cle_champ, cliquer_texte, decrire_page,
    libelle_normalise, locator_bouton, locator_champ, ouvreurs, tampon, valeur_valide, valeurs_invalides,
)

MAX_CAS_PAR_FORMULAIRE = 15
TEXTE_INTROUVABLE = "zzqa-introuvable-4271"
# Au-delà, les pages restantes sont listées comme non vérifiées
DUREE_MAX = float(os.getenv("QA_FORMULAIRES_MINUTES") or 20) * 60


class NonVerifiable(Exception):
    """L'outil ne peut pas conclure : ni conforme, ni anomalie."""


def est_recherche(c: dict) -> bool:
    return c["type"] == "search" or "recherch" in (c["placeholder"] + c["label"]).lower()


class Formulaire:
    """Ouvre un formulaire et retrouve ses champs et ses boutons."""

    def __init__(self, page, url, ouvreur, cles_globales, accueil):
        self.page, self.url, self.ouvreur, self.cles_globales = page, url, ouvreur, cles_globales
        self.accueil = accueil

    def ouvrir(self) -> bool:
        p = self.page
        if p.url == self.url and self.url != self.accueil:
            # Même adresse « #/ » : le navigateur ne recharge rien et garderait la saisie précédente
            p.goto(self.accueil)
            attendre_chargement(p)
        p.goto(self.url)
        attendre_chargement(p)
        avant = decrire_page(p)
        if self.ouvreur:
            cliquer_texte(p, self.ouvreur)
            p.wait_for_timeout(1000)
            attendre_chargement(p)
        apres = decrire_page(p)
        navigue = apres["url"].split("?")[0] != avant["url"].split("?")[0]
        cles_avant = {cle_champ(c) for c in avant["champs"]}
        textes_avant = {b["texte"] for b in avant["boutons"]}

        self.champs = [
            c for c in apres["champs"]
            if c["modifiable"] and not est_recherche(c) and cle_champ(c) not in self.cles_globales
            and (navigue or not self.ouvreur or cle_champ(c) not in cles_avant)
        ]
        nouveaux = apres if (navigue or not self.ouvreur) else {
            "boutons": [b for b in apres["boutons"] if b["texte"] not in textes_avant]}
        # Sans ouvreur, « Ajouter » hors formulaire ouvre un autre écran : il ne valide pas celui-ci
        exclure = {self.ouvreur} if self.ouvreur else {
            b["texte"] for b in apres["boutons"] if MOTIF_OUVRIR.search(b["texte"]) and not b["dans_form"]}
        self.valider = bouton_parmi(nouveaux, MOTIF_VALIDER, exclure)
        self.etape = bouton_parmi(nouveaux, MOTIF_ETAPE, exclure)
        self.annuler = bouton_parmi(nouveaux, MOTIF_ANNULER, exclure)
        self.description = apres
        return bool(self.champs and (self.valider or self.etape))

    def remplir(self, valeurs: dict):
        for c in self.champs:
            cle = cle_champ(c)
            loc = locator_champ(self.page, c)
            if c["tag"] == "select":
                if len(c["options"] or []) > 1:
                    loc.select_option(index=1)
            elif valeurs.get(cle) is not None:
                loc.fill(valeurs[cle])
                loc.blur()  # beaucoup de pages ne contrôlent le champ qu'à la sortie

    def bouton(self, texte):
        """(bouton, actif ?) relu à l'instant : il a pu être redessiné ou activé par la saisie."""
        trouves = [b for b in decrire_page(self.page)["boutons"] if b["texte"] == texte]
        if not trouves:
            raise NonVerifiable(f"bouton « {texte} » introuvable après la saisie")
        return locator_bouton(self.page, trouves[-1]), trouves[-1]["actif"]


@pytest.mark.connexion
def test_formulaires_et_recherches(page_connectee, surveillance, verrou):
    page = page_connectee
    page.set_default_timeout(10000)
    page.set_default_navigation_timeout(30000)
    attendre_chargement(page)
    url_accueil = page.url
    accueil = decrire_page(page)
    cles_globales = {cle_champ(c) for c in accueil["champs"] if est_recherche(c)}
    urls = liens_internes(page)

    cas, assistants, creations, non_verifies = [], [], [], []
    debut = time.monotonic()
    libelles = defaultdict(dict)

    def noter(route, regle, etat, detail, formulaire="", champ="", valeur=""):
        nom_capture = ""
        if etat != "OK":
            nom_capture = capture(page, f"03_{route}_{regle}_{champ or formulaire}").name
        cas.append({"route": route, "formulaire": formulaire, "regle": regle, "champ": champ,
                    "valeur": valeur, "etat": etat, "detail": detail, "capture": nom_capture})
        print(f"  [{etat:13}] {route} {formulaire} {regle} {champ} {valeur} — {detail}")

    def jouer_negatif(f: Formulaire, valeurs: dict, bouton: str | None) -> tuple[bool, str]:
        """Joue un cas sans rien enregistrer. Renvoie (envoyé au serveur ?, comment c'est refusé)."""
        nb_bloquees, nb_effectuees = len(verrou.bloquees), len(verrou.effectuees)
        if not f.ouvrir():
            raise NonVerifiable("formulaire non retrouvé à la réouverture")
        verrou.forcer_blocage = True
        try:
            f.remplir(valeurs)
            b, actif = f.bouton(bouton)
            if not actif:
                return False, "bouton désactivé"
            # Demandes que la page envoie d'elle-même (statistiques…) : ce n'est pas le formulaire
            avant = len(verrou.bloquees)
            de_fond = {r.split("  [")[0] for r in verrou.bloquees[nb_bloquees:] + verrou.effectuees[nb_effectuees:]}
            b.click(timeout=5000)
            page.wait_for_timeout(1200)
            return any(r.split("  [")[0] not in de_fond for r in verrou.bloquees[avant:]), "aucune requête envoyée"
        finally:
            verrou.forcer_blocage = False

    def renoncer(route, formulaire, raison):
        non_verifies.append({"route": route, "formulaire": formulaire, "raison": raison})
        print(f"  [NON VÉRIFIÉ  ] {route} {formulaire} — {raison}")

    def enregistrer():
        ecrire_json("formulaires.json", {"cas": cas, "assistants": assistants, "creations": creations,
                                          "non_verifies": non_verifies, "verrou_actif": VERROU_ACTIF})

    def tester_page(url, route):
        page.goto(url)
        attendre_chargement(page)
        base = decrire_page(page)

        # --- R6 : compteurs -----------------------------------------------------
        lignes = base["tableaux"][0]["lignes"] if base["tableaux"] else None
        m_plage = re.search(r"(\d+)\s*[–-]\s*(\d+)\s+sur\s+(\d+)", base["texte"])
        m_total = re.search(r"(\d+)\s+\w+\s+au total", base["texte"])
        if lignes is not None and m_plage:
            a, b, total = map(int, m_plage.groups())
            if b - a + 1 != lignes:
                noter(route, "R6", "KO", f"« {a}–{b} sur {total} » mais {lignes} ligne(s) affichée(s)")
            elif m_total and int(m_total.group(1)) != total:
                noter(route, "R6", "KO", f"« {m_total.group(1)} au total » mais « sur {total} »")
            else:
                noter(route, "R6", "OK", f"compteur cohérent ({lignes} ligne(s))")

        # --- R5 : recherche locale ------------------------------------------------
        recherches = [c for c in base["champs"] if est_recherche(c) and cle_champ(c) not in cles_globales]
        if recherches and base["tableaux"] and base["tableaux"][0]["lignes"] > 0:
            termes = [t for t in base["tableaux"][0]["premiere_ligne"] if len(t) >= 3]
            if termes:
                terme = termes[min(1, len(termes) - 1)]
                champ = locator_champ(page, recherches[0])
                champ.fill(terme)
                page.wait_for_timeout(1500)
                attendre_chargement(page)
                apres = decrire_page(page)
                n = apres["tableaux"][0]["lignes"] if apres["tableaux"] else 0
                noter(route, "R5", "OK" if n >= 1 and terme in apres["texte"] else "KO",
                      f"recherche de « {terme} » : {n} ligne(s)", valeur=terme)
                champ = locator_champ(page, recherches[0])
                champ.fill(TEXTE_INTROUVABLE)
                page.wait_for_timeout(1500)
                attendre_chargement(page)
                apres = decrire_page(page)
                n = apres["tableaux"][0]["lignes"] if apres["tableaux"] else 0
                if n == 0 or "aucun" in apres["texte"].lower():
                    noter(route, "R5", "OK", "texte introuvable : liste vide", valeur=TEXTE_INTROUVABLE)
                else:
                    noter(route, "R5", "KO", f"texte introuvable mais {n} ligne(s) toujours affichée(s)",
                          valeur=TEXTE_INTROUVABLE)

        # --- Formulaires ----------------------------------------------------------
        a_tester = ouvreurs(base) + [None]  # None = formulaire directement dans la page
        for ouvreur in a_tester:
            nom_f = ouvreur or "formulaire de la page"
            try:
                tester_formulaire(url, route, ouvreur, nom_f)
            except NonVerifiable as e:
                renoncer(route, nom_f, str(e))
            except Exception as e:
                renoncer(route, nom_f, f"manipulation impossible ({type(e).__name__})")

    def tester_formulaire(url, route, ouvreur, nom_f):
        f = Formulaire(page, url, ouvreur, cles_globales, url_accueil)
        if not f.ouvrir():
            return
        bouton = f.valider or f.etape
        if f.etape and not f.valider:
            assistants.append({"route": route, "formulaire": nom_f, "bouton": f.etape})
        for c in f.champs:
            libelles[libelle_normalise(c)][f"{route} / {nom_f}"] = c["requis"]

        tp = tampon()
        valides = {cle_champ(c): valeur_valide(c, tp) for c in f.champs}
        nb = 0

        envoye, comment = jouer_negatif(f, valides, bouton)
        if not envoye:
            raise NonVerifiable(f"rien ne part même avec des valeurs correctes ({comment})")

        # R1 : chaque champ obligatoire vide
        for c in [c for c in f.champs if c["requis"] and c["tag"] != "select"][:6]:
            envoye, comment = jouer_negatif(f, {**valides, cle_champ(c): ""}, bouton)
            noter(route, "R1", "KO" if envoye else "OK",
                  "champ obligatoire vide envoyé au serveur" if envoye else f"refusé ({comment})",
                  nom_f, c["label"] or cle_champ(c))
            nb += 1

        # R2 : saisies invalides
        for c in f.champs:
            for desc, val in valeurs_invalides(c):
                if nb >= MAX_CAS_PAR_FORMULAIRE:
                    break
                envoye, comment = jouer_negatif(f, {**valides, cle_champ(c): val}, bouton)
                noter(route, "R2", "AVERTISSEMENT" if envoye else "OK",
                      f"{desc} accepté côté page (serveur non consulté)" if envoye else f"{desc} refusé ({comment})",
                      nom_f, c["label"] or cle_champ(c), val)
                nb += 1

        # R3 : Annuler n'envoie rien
        if f.annuler:
            envoye, _ = jouer_negatif(f, valides, f.annuler)
            noter(route, "R3", "KO" if envoye else "OK",
                  "« Annuler » a envoyé une requête" if envoye else "« Annuler » n'envoie rien", nom_f)

        # R4 : création valide (verrou levé = environnement de test uniquement)
        if not VERROU_ACTIF and ouvreur and f.valider:
            tp = tampon()
            valides = {cle_champ(c): valeur_valide(c, tp) for c in f.champs}
            if f.ouvrir():
                statuts = []
                ecouteur = lambda r: statuts.append(r.status) if r.request.method in ("POST", "PUT", "PATCH") else None
                page.on("response", ecouteur)
                f.remplir(valides)
                f.bouton(f.valider)[0].click(timeout=5000)
                page.wait_for_timeout(2500)
                page.remove_listener("response", ecouteur)
                marque = next((v for v in valides.values() if v and "QA" in v), None)
                page.goto(url)
                attendre_chargement(page)
                trouve = bool(marque) and marque in decrire_page(page)["texte"]
                if any(s >= 400 for s in statuts):
                    noter(route, "R4", "KO", f"création refusée par le serveur (HTTP {statuts})", nom_f, valeur=marque or "")
                elif not trouve:
                    noter(route, "R4", "KO", "création envoyée mais introuvable dans la liste", nom_f, valeur=marque or "")
                else:
                    noter(route, "R4", "OK", "créé et retrouvé dans la liste", nom_f, valeur=marque)
                    creations.append({"route": route, "formulaire": nom_f, "marque": marque})

    for url in urls:
        route = nom_route(url)
        if time.monotonic() - debut > DUREE_MAX:
            renoncer(route, "page entière", "temps maximum atteint")
            continue
        surveillance.reinitialiser()
        try:
            tester_page(url, route)
        except Exception as e:
            renoncer(route, "page entière", f"lecture impossible ({type(e).__name__})")

        # Erreurs serveur pendant les cas de la page
        for e in surveillance.erreurs_http:
            if " 5" in e[:9]:
                noter(route, "serveur", "KO", e)
        enregistrer()  # au fil de l'eau : une coupure ne perd pas les pages déjà contrôlées

    # --- R7 : incohérences de libellés obligatoires ----------------------------------
    for lib, contextes in libelles.items():
        if lib and len(set(contextes.values())) > 1:
            oblig = [k for k, v in contextes.items() if v]
            facult = [k for k, v in contextes.items() if not v]
            noter("global", "R7", "AVERTISSEMENT",
                  f"« {lib} » obligatoire dans {oblig} mais facultatif dans {facult}", champ=lib)

    enregistrer()
    ko = [c for c in cas if c["etat"] == "KO"]
    avert = [c for c in cas if c["etat"] == "AVERTISSEMENT"]
    print(f"\n{len(cas)} cas joués : {len(ko)} KO, {len(avert)} avertissement(s), "
          f"{len(assistants)} assistant(s) en plusieurs étapes, {len(creations)} création(s), "
          f"{len(non_verifies)} formulaire(s) ou page(s) non vérifié(s)")
    if ko:
        pytest.fail(f"{len(ko)} cas en échec :\n" + "\n".join(
            f"- [{c['regle']}] {c['route']} {c['formulaire']} {c['champ']} : {c['detail']}" for c in ko))
