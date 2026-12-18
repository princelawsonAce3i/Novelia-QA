"""
Rapport lisible par la direction (page web + PDF A4), construit après chaque exécution.

    analyser()  lit les fichiers techniques (JSON, junit) et en tire des constats en français ;
    en_html()   met ces constats en page (charte ACE3I) ;
    produire()  écrit rapport_direction.html et rapport_direction.pdf dans le dossier d'exécution.

Trois règles :
  - ne rien affirmer que les fichiers ne montrent pas ;
  - séparer les anomalies de l'application des contrôles que l'outil n'a pas pu finir ;
  - échapper tout texte venu du site testé, et retirer les paramètres des URL.

Refaire les rapports d'anciennes exécutions : python -m qa_service.services.rapport_direction 19 22
"""
from __future__ import annotations

import base64
import datetime
import json
import pathlib
import re
import sys
import threading
import xml.etree.ElementTree as ET
from collections import OrderedDict
from html import escape
from urllib.parse import urlsplit

from ..config import LOGO
from ..models import profils
from . import cahier

NOM_HTML = "rapport_direction.html"
NOM_PDF = "rapport_direction.pdf"
GALERIE_MAX = 6

RESEAU = re.compile(r"ERR_(CONNECTION|NAME_NOT|INTERNET|ADDRESS|NETWORK|TIMED_OUT)")
HTTP = re.compile(r"HTTP (\d{3}) : (\w+) (\S+)")
MOIS = ("janvier février mars avril mai juin juillet août septembre octobre novembre décembre").split()
ORDRE = {"haute": 0, "moyenne": 1, "basse": 2}
GRAVITES = {"haute": "Importante", "moyenne": "Moyenne", "basse": "Mineure"}

REGLES = {
    "R1": "Champs obligatoires laissés vides",
    "R2": "Saisies invalides (e-mail, montant négatif, longueur, lettres)",
    "R3": "Bouton Annuler",
    "R4": "Création d'un élément de test",
    "R5": "Recherche dans les listes",
    "R6": "Compteurs des listes",
    "R7": "Cohérence entre formulaires",
    "ouverture": "Ouverture des formulaires",
    "serveur": "Réponse du serveur pendant la saisie",
}


# ------------------------------------------------------------------ petits outils
def _json(fichier: pathlib.Path, defaut):
    try:
        return json.loads(fichier.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return defaut


def _pluriel(n: int, mot: str, pluriel: str = "") -> str:
    return f"{n} {mot if n < 2 else pluriel or mot + 's'}"


def _sans_parametres(texte: str) -> str:
    """Retire ?a=b des URL : elles peuvent contenir des données personnelles."""
    return re.sub(r"(https?://[^\s?]+)\?\S*", r"\1", texte)


def _date(iso: str | None) -> str:
    try:
        d = datetime.datetime.fromisoformat(iso or "")
    except ValueError:
        return "date inconnue"
    return f"{d.day} {MOIS[d.month - 1]} {d.year} à {d:%H:%M}"


def _duree(debut: str | None, fin: str | None) -> str:
    try:
        s = int((datetime.datetime.fromisoformat(fin or "") - datetime.datetime.fromisoformat(debut or "")).total_seconds())
    except ValueError:
        return "—"
    return f"{s // 60} min {s % 60:02d} s" if s >= 60 else f"{s} s"


def nettoyer_titre(titre: str, repli: str = "") -> str:
    """« AccueilSegucesInformations des factures » -> « Seguces › Informations des factures »."""
    t = re.sub(r"\s+", " ", titre or "").strip()
    if re.match(r"Accueil\S", t):  # fil d'Ariane dont les morceaux sont collés
        coupe = len(t) >= 80
        t = t[len("Accueil"):]
        t = re.sub(r"(?<=[a-zà-ÿ])(?=[A-ZÀ-Ý])|(?<=[A-Z]{2})(?=[A-Z][a-zà-ÿ]{3})", " › ", t)
        t = t.rstrip(".") + ("…" if coupe else "")
    t = t or repli or "Page sans titre"
    return t[0].upper() + t[1:]


def _nom_test(nom: str) -> str:
    t = re.sub(r"\[.*\]$", "", nom).removeprefix("test_").replace("_", " ").strip()
    return t[:1].upper() + t[1:]


# --------------------------------------------------------------- explication des erreurs
def _expliquer_http(statut: int, service: str) -> dict:
    """Traduit un code HTTP. « impact » reste conditionnel : on ne voit pas le serveur."""
    if statut in (502, 503, 504):
        return {"gravite": "haute", "titre": f"Service indisponible (erreur {statut})",
                "explication": f"Le serveur signale que le service « {service} » ne répond pas.",
                "impact": "Les informations attendues peuvent manquer, ou la liste apparaître vide, sans message pour l'utilisateur.",
                "action": f"Vérifier que le service « {service} » est démarré et joignable."}
    if statut >= 500:
        return {"gravite": "haute", "titre": f"Erreur interne du serveur ({statut})",
                "explication": f"Le service « {service} » a échoué en traitant la demande.",
                "impact": "L'écran concerné peut être incomplet ou inutilisable.",
                "action": "Consulter les journaux du serveur à l'heure du test."}
    if statut in (401, 403):
        return {"gravite": "moyenne", "titre": f"Accès refusé par le serveur (erreur {statut})",
                "explication": f"Le service « {service} » refuse la demande envoyée par la page.",
                "impact": "Des données ou graphiques peuvent rester vides pour ce compte.",
                "action": "Vérifier les droits du compte de test et la configuration de sécurité du service."}
    if statut == 404:
        return {"gravite": "moyenne", "titre": "Ressource introuvable (erreur 404)",
                "explication": f"La page demande au service « {service} » un élément qui n'existe pas.",
                "impact": "Une partie de l'écran peut manquer.",
                "action": "Corriger l'adresse appelée ou rétablir la ressource."}
    return {"gravite": "moyenne", "titre": f"Demande rejetée par le serveur (erreur {statut})",
            "explication": f"Le service « {service} » a rejeté une demande de la page.",
            "impact": "Une partie de l'écran peut être incomplète.",
            "action": "Analyser la demande rejetée (voir l'annexe technique)."}


def _service(url: str) -> str:
    segments = [s for s in urlsplit(url).path.split("/") if s]
    return segments[0] if segments else (urlsplit(url).hostname or "application")


def _probleme(base: dict, **extra) -> dict:
    return {"pages": [], "capture": "", "technique": [], **base, **extra}


def _problemes_pages(pages: list[dict]) -> list[dict]:
    """Regroupe les pages par cause : une panne qui touche cinq pages = un seul problème."""
    groupes: "OrderedDict[tuple, dict]" = OrderedDict()
    for page in pages:
        if page["etat"] != "KO":
            continue
        appels = [HTTP.search(p) for p in page["problemes"]]
        appels = [a for a in appels if a]
        if appels:
            for a in appels:
                statut, service = int(a[1]), _service(a[3])
                cle = ("http", statut, service)
                if cle not in groupes:
                    groupes[cle] = _probleme(_expliquer_http(statut, service))
                _rattacher(groupes[cle], page, a[0])
            continue
        autres = [p for p in page["problemes"] if not p.startswith("Console")]
        if autres:
            cle = ("page", re.sub(r"\d+", "", autres[0])[:60])
            base = {"gravite": "haute", "titre": "Page inutilisable", "explication": autres[0][:200],
                    "impact": "L'utilisateur ne peut pas se servir normalement de cette page.",
                    "action": "Reproduire l'ouverture de la page et corriger l'affichage."}
        else:
            cle = ("js",)
            base = {"gravite": "moyenne", "titre": "Erreur d'affichage dans la page",
                    "explication": "Le navigateur a signalé une erreur de programme en ouvrant la page.",
                    "impact": "Certains éléments de l'écran peuvent ne pas fonctionner.",
                    "action": "Faire analyser l'erreur par l'équipe de développement."}
        groupe = groupes.setdefault(cle, _probleme(base))
        for texte in (autres or page["problemes"]):
            _rattacher(groupe, page, texte)
    return list(groupes.values())


def _rattacher(groupe: dict, page: dict, technique: str):
    if page["nom"] not in groupe["pages"]:
        groupe["pages"].append(page["nom"])
    groupe["capture"] = groupe["capture"] or page["capture"]
    technique = _sans_parametres(technique)
    if technique not in groupe["technique"]:
        groupe["technique"].append(technique)


# ------------------------------------------------------------------------- lecture
def _lire_tests(dossier: pathlib.Path) -> list[dict]:
    fichier = dossier / "resultats.xml"
    if not fichier.exists():
        return []
    try:
        racine = ET.parse(fichier).getroot()
    except ET.ParseError:
        return []
    tests = []
    for cas in racine.iter("testcase"):
        echec = cas.find("failure")
        echec = echec if echec is not None else cas.find("error")
        etat = "echec" if echec is not None else "ignore" if cas.find("skipped") is not None else "ok"
        message = ((echec.get("message") or "") + "\n" + (echec.text or "")) if echec is not None else ""
        tests.append({"module": cas.get("classname", "").split(".")[-1], "nom": cas.get("name", ""),
                      "etat": etat, "message": re.sub(r"(\x1b|#x1B)\[[\d;]*m", "", message).strip()})
    return tests


def _lire_pages(dossier: pathlib.Path) -> list[dict]:
    pages = []
    for p in _json(dossier / "exploration.json", []):
        capture = (p.get("capture") or "").replace("\\", "/")
        pages.append({"nom": nettoyer_titre(p.get("titre", ""), p.get("route", "")), "route": p.get("route", ""),
                      "etat": p.get("etat", ""), "problemes": p.get("problemes", []),
                      "capture": capture if capture and (dossier / capture).exists() else ""})
    return pages


def _non_abouti(message: str) -> bool:
    """L'outil n'a pas trouvé ou pas su manipuler un élément : ce n'est pas forcément une anomalie du site."""
    return bool(re.search(r"TimeoutError|Timeout \d+ms|strict mode violation|Locator|Execution context", message))


def _liste_champs(champs: list[str]) -> str:
    noms = [f"« {c} »" for c in champs]
    return noms[0] if len(noms) == 1 else ", ".join(noms[:-1]) + " et " + noms[-1]


def _propre(champ: str) -> str:
    return re.sub(r"\s*[*:]+\s*$", "", re.sub(r"\s*\*\s*:?\s*$", "", champ or "")).strip()


def _problemes_formulaires(cas: list[dict], dossier: pathlib.Path, pages: list[dict], deja: list[dict]) -> list[dict]:
    """Un problème par règle et par formulaire, avec la liste des champs : pas un problème par champ."""
    noms = {p["route"]: p["nom"] for p in pages}
    vus = {(p["titre"], p["explication"]): p for p in deja}
    groupes: "OrderedDict[tuple, dict]" = OrderedDict()
    for c in cas:
        regle, route = c.get("regle", ""), c.get("route", "")
        if c.get("etat") == "OK" or regle == "ouverture":
            continue
        page, formulaire = noms.get(route, route), c.get("formulaire", "")
        lieu = page if formulaire in ("", "formulaire de la page") else f"{page} ({formulaire})"
        fichier = next(dossier.glob(f"captures/*/{c['capture']}"), None) if c.get("capture") else None
        technique = _sans_parametres(f"[{regle}] {route} {c.get('champ', '')} : {c.get('detail', '')}")[:260]

        http = HTTP.search(c.get("detail", "")) if regle == "serveur" else None
        if http:
            base = _expliquer_http(int(http[1]), _service(http[3]))
            connu = vus.get((base["titre"], base["explication"]))
            if connu:  # panne déjà relevée en ouvrant les pages
                ligne = _sans_parametres(http[0])
                if ligne not in connu["technique"]:
                    connu["technique"].append(ligne)
                continue
            cle = (regle, base["titre"], base["explication"])
        elif regle == "R7":
            base, cle = {}, (regle,)
        elif regle in ("R1", "R2", "R3"):
            base, cle = {}, (regle, lieu, c.get("valeur", "") if regle == "R2" else "")
        else:
            base, cle = {"gravite": "haute" if c.get("etat") == "KO" else "moyenne",
                         "titre": REGLES.get(regle, "Contrôle de formulaire"),
                         "explication": _sans_parametres(c.get("detail", ""))[:220],
                         "impact": "Le comportement observé n'est pas celui attendu.",
                         "action": "Reproduire le cas et le corriger si besoin."}, (regle, lieu, c.get("detail", ""))
        g = groupes.setdefault(cle, {"base": base, "champs": [], "pages": [], "capture": "", "technique": []})
        champ = _propre(c.get("champ", ""))
        if champ and champ not in g["champs"]:
            g["champs"].append(champ)
        if regle != "R7" and lieu and lieu not in g["pages"]:
            g["pages"].append(lieu)
        if technique not in g["technique"]:
            g["technique"].append(technique)
        g["capture"] = g["capture"] or (fichier.relative_to(dossier).as_posix() if fichier else "")

    problemes = []
    for cle, g in groupes.items():
        regle, n, champs = cle[0], len(g["champs"]), _liste_champs(g["champs"] or ["un champ"])
        base = g["base"] or {
            "R1": {"gravite": "haute",
                   "titre": "Champ obligatoire non contrôlé" if n < 2 else f"{n} champs obligatoires non contrôlés",
                   "explication": f"{champs} {'peut être laissé vide' if n < 2 else 'peuvent être laissés vides, chacun à son tour'} : "
                                  "le formulaire est quand même envoyé.",
                   "impact": "Des fiches incomplètes peuvent partir vers le serveur, dont la réaction n'a pas été testée.",
                   "action": "Bloquer l'envoi tant qu'un champ obligatoire est vide."},
            "R2": {"gravite": "moyenne", "titre": "Saisie invalide acceptée par la page",
                   "explication": f"La page laisse saisir une valeur invalide ({cle[-1] or 'non précisée'}) dans {champs}, "
                                  "et envoie quand même le formulaire.",
                   "impact": "Le contrôle repose uniquement sur le serveur.", "action": "Ajouter un contrôle et un message dans la page."},
            "R3": {"gravite": "haute", "titre": "Le bouton Annuler envoie des données",
                   "explication": "Une demande d'enregistrement part alors que l'utilisateur annule.",
                   "impact": "Des données non voulues peuvent être enregistrées.", "action": "Corriger le bouton Annuler."},
            "R7": {"gravite": "basse", "titre": "Règles différentes selon le formulaire",
                   "explication": f"{champs} {'est obligatoire' if n < 2 else 'sont obligatoires'} dans certains formulaires "
                                  f"et {'facultatif' if n < 2 else 'facultatifs'} dans d'autres.",
                   "impact": "Les fiches peuvent être plus ou moins complètes selon l'écran utilisé.",
                   "action": "Décider de la règle et l'appliquer partout."},
        }[regle]
        problemes.append(_probleme(base, pages=g["pages"], capture="" if regle == "R7" else g["capture"], technique=g["technique"]))
    return problemes


# ------------------------------------------------------------------------ analyse
def analyser(execution: dict, profil: dict | None, dossier: pathlib.Path) -> dict:
    profil = profil or {}
    type_ = execution.get("type") or "tests"
    journal = ""
    if (dossier / "journal.txt").exists():
        journal = (dossier / "journal.txt").read_text(encoding="utf-8", errors="replace")
    verrou = _json(dossier / "verrou.json", None)

    a = {
        "numero": execution["id"], "type": type_,
        "application": profil.get("nom") or execution.get("profil_nom") or "Application",
        "url": (profil.get("url") or "").split("#")[0].split("?")[0],
        "date": _date(execution.get("debut")), "duree": _duree(execution.get("debut"), execution.get("fin")),
        "genre": {"decouverte": "Cartographie de l'application", "essai": "Essai de tests proposés par l'IA",
                  "enregistrement": "Contrôle d'un cas enregistré"}
                 .get(type_, "Rapport de test automatique"),
        "problemes": [], "non_verifies": [], "controles": [], "pages": [], "ecrans": [], "formulaires_non_verifies": {}, "cahier": [], "chiffres": [], "points": [],
        "verrou_actif": bool(verrou.get("verrou_actif", True)) if verrou else None,
        "ecritures": len(verrou.get("effectuees", [])) if verrou else None,
    }
    if type_ == "decouverte":
        _analyser_decouverte(a, dossier, journal)
    else:
        _analyser_tests(a, dossier, journal)

    a["problemes"].sort(key=lambda p: ORDRE[p["gravite"]])
    a["verdict"] = _verdict(a, execution)
    perimetre = _perimetre(a)
    if perimetre and a["verdict"]["couleur"] != "gris":
        a["verdict"]["texte"] = perimetre + " " + a["verdict"]["texte"]
    return a


def _perimetre(a: dict) -> str:
    """Ce que le test a fait, en une phrase : contrôles automatiques et cas du cahier."""
    if a["type"] == "decouverte" or not (a["controles"] or a["cahier"]):
        return ""
    parts = []
    if a["controles"]:
        parts.append(f"{_pluriel(len(a['controles']), 'contrôle automatique', 'contrôles automatiques')} "
                     "(connexion, pages, formulaires)")
    if a["cahier"]:
        parts.append(f"{_pluriel(len(a['cahier']), 'cas spécifique', 'cas spécifiques')} du cahier de test "
                     f"({', '.join(c['numero'] for c in a['cahier'][:5])}{', …' if len(a['cahier']) > 5 else ''})")
    return "Ce test a joué " + " et ".join(parts) + "."


def resultats_cahier(dossier: pathlib.Path) -> list[dict]:
    """Un résultat par cas du cahier : ok, ko (résultat attendu absent) ou nv (pas de test, ou test non abouti)."""
    suivis = cahier.lire_json(dossier)
    tests: dict[str, list[dict]] = {}
    for t in _lire_tests(dossier) if suivis else []:
        tests.setdefault(t["module"], []).append(t)
    resultats = []
    for c in suivis:
        joues = tests.get(cahier.nom_fichier(c["numero"]).removesuffix(".py"), [])
        echecs = [t["message"].split("\n")[0] for t in joues if t["etat"] == "echec"]
        prouves = [m for m in echecs if "ATTENDU" in m]  # message imposé à l'IA pour la vérification finale
        if prouves:
            detail = prouves[0][prouves[0].index("ATTENDU"):]
            if "LU : " not in detail:  # vérification de Playwright : la valeur lue est sur une autre ligne
                lu = next((m[1].strip() for t in joues if (m := re.search(r"^Actual value: (.*)$", t["message"], re.M))), "")
                detail += f". LU : {lu if lu and lu != 'None' else 'rien'}"
            etat, detail = "ko", _sans_parametres(detail)[:400]
        elif echecs:
            etat, detail = "nv", "Le test s'est arrêté avant la vérification. Cause à chercher dans le test ou l'application."
        elif joues and all(t["etat"] == "ok" for t in joues):
            etat, detail = "ok", ""
        else:
            etat, detail = "nv", c.get("raison") or "Test non exécuté."
        resultats.append({"numero": c["numero"], "scenario": c["scenario"], "attendu": c["attendu"],
                          "etat": etat, "detail": detail, "teste": bool(joues)})
    return resultats


def _analyser_cahier(a: dict, dossier: pathlib.Path):
    a["cahier"] = resultats_cahier(dossier)
    for c in a["cahier"]:
        if c["etat"] == "ko":
            a["problemes"].append(_probleme({
                # Tant que le test n'est pas accepté, l'erreur peut venir de lui
                "gravite": "haute" if a["type"] == "tests" else "moyenne",
                "titre": f"{c['numero']} : {c['scenario']}", "explication": f"Résultat attendu : {c['attendu']}",
                "impact": "Le cahier de test n'est pas respecté sur ce cas.",
                "action": "Rejouer le cas à la main, puis corriger l'application ou le cahier."}, technique=[c["detail"]]))


def _analyser_tests(a: dict, dossier: pathlib.Path, journal: str):
    tests, pages = _lire_tests(dossier), _lire_pages(dossier)
    formulaires = _json(dossier / "formulaires.json", {})
    cas = formulaires.get("cas", [])
    a["pages"] = pages
    a["injoignable"] = (not pages and a["type"] == "tests"
                        and bool(RESEAU.search(journal) or any(RESEAU.search(t["message"]) for t in tests)))
    if a["injoignable"]:
        return

    a["problemes"] += _problemes_pages(pages)
    a["problemes"] += _problemes_formulaires(cas, dossier, pages, a["problemes"])
    limitees = [p["nom"] for p in pages if p["etat"] == "VERROU"]
    if limitees:
        a["non_verifies"].append(
            f"{_pluriel(len(limitees), 'page')} en partie seulement ({', '.join(limitees[:4])}) : la protection "
            "contre les écritures a bloqué certaines demandes de chargement.")

    # --- un résultat par contrôle, dans l'ordre d'exécution
    def etat_de(prefixe):
        etats = [t["etat"] for t in tests if t["nom"].startswith(prefixe) and t["module"].startswith("test_0")]
        return None if not etats else "echec" if "echec" in etats else "ok" if "ok" in etats else "ignore"

    noms_generiques = ("test_verrou_bloque", "test_page_connexion", "test_connexion_reussie",
                       "test_toutes_les_pages", "test_formulaires_et_recherches")
    if etat_de("test_verrou_bloque"):
        bon = etat_de("test_verrou_bloque") == "ok"
        a["controles"].append(("Protection des données du site", "ok" if bon else "nv",
                               "Aucune écriture ne peut partir pendant le test" if bon else "Contrôle non terminé"))
    connecte = bool(pages) or etat_de("test_connexion_reussie") == "ok"
    if etat_de("test_connexion_reussie"):
        a["controles"].append(("Connexion avec le compte de test", "ok" if connecte else "ko",
                               "Le compte accède à l'application" if connecte else "Le compte n'a pas pu entrer dans l'application"))
        if not connecte and etat_de("test_connexion_reussie") == "echec":
            a["problemes"].append(_probleme({
                "gravite": "haute", "titre": "Connexion impossible",
                "explication": "Le compte de test n'a pas pu entrer dans l'application.",
                "impact": "Les pages internes n'ont pas pu être vérifiées.",
                "action": "Vérifier le compte, le mot de passe et la page de connexion."},
                technique=[_premiere_ligne(t["message"]) for t in tests if t["nom"].startswith("test_connexion_reussie")]))
    if pages:
        ko = sum(p["etat"] == "KO" for p in pages)
        a["controles"].append(("Ouverture de toutes les pages du menu", "ko" if ko else "ok",
                               f"{_pluriel(len(pages), 'page visitée', 'pages visitées')}, {ko} avec un problème" if ko
                               else f"{_pluriel(len(pages), 'page visitée', 'pages visitées')}, aucun problème"))

    # --- erreurs vues à la connexion, alors que la connexion fonctionne
    vus = {t for p in a["problemes"] for t in p["technique"]}
    connexion: dict[tuple, dict] = {}
    if connecte:
        for t in tests:
            if t["etat"] != "echec" or t["module"] != "test_01_connexion":
                continue
            for m in HTTP.finditer(t["message"]):
                ligne = _sans_parametres(m[0]).rstrip("',]")
                if ligne in vus:
                    continue
                vus.add(ligne)
                cle = (int(m[1]), _service(m[3]))
                if cle not in connexion:
                    base = _expliquer_http(*cle)
                    connexion[cle] = _probleme(
                        {**base, "gravite": "basse" if cle[0] < 500 else base["gravite"],
                         "impact": "La connexion fonctionne. L'effet pour l'utilisateur n'a pas été constaté."},
                        pages=["Page de connexion"])
                    a["problemes"].append(connexion[cle])
                connexion[cle]["technique"].append(ligne)

    # --- formulaires
    if cas:
        for regle in OrderedDict.fromkeys(c["regle"] for c in cas):
            lot = [c for c in cas if c["regle"] == regle]
            mauvais = [c for c in lot if c["etat"] != "OK"]
            a["controles"].append((f"Formulaires : {REGLES.get(regle, regle)}", "ko" if mauvais else "ok",
                                   f"{_pluriel(len(lot), 'cas essayé', 'cas essayés')}, {len(mauvais)} à examiner" if mauvais
                                   else f"{_pluriel(len(lot), 'cas essayé', 'cas essayés')}, tous conformes"))
        if formulaires.get("assistants"):
            a["non_verifies"].append("Les parcours en plusieurs étapes (par exemple un paiement) : ils demandent un test dédié.")
    elif not formulaires.get("non_verifies") and etat_de("test_formulaires") == "echec":
        a["controles"].append(("Contrôle des formulaires", "nv", "Contrôle non terminé"))
        a["non_verifies"].append("Les formulaires : l'outil a attendu un élément qui n'est pas apparu et s'est arrêté. "
                                 "Ce n'est pas une anomalie prouvée de l'application.")

    noms = {p["route"]: p["nom"] for p in pages}
    for n in formulaires.get("non_verifies", []):
        page = noms.get(n["route"], n["route"])
        a["formulaires_non_verifies"].setdefault(n["raison"], []).append(
            page if n["formulaire"] in ("formulaire de la page", "page entière") else f"{page} ({n['formulaire']})")
    if a["formulaires_non_verifies"]:
        total = sum(map(len, a["formulaires_non_verifies"].values()))
        a["controles"].append(("Formulaires non vérifiés", "nv", f"{_pluriel(total, 'formulaire ou page', 'formulaires ou pages')}"))
        for raison, liste in a["formulaires_non_verifies"].items():
            a["non_verifies"].append(f"Formulaires, {raison} : {' ; '.join(liste[:10])}"
                                     + (f" ; et {len(liste) - 10} autres" if len(liste) > 10 else "") + ".")

    _analyser_cahier(a, dossier)

    # --- tests métier ou proposés par l'IA
    for t in tests:
        if t["nom"].startswith(noms_generiques) or (a["cahier"] and t["module"].startswith("test_cas_")):
            continue
        nom = _nom_test(t["nom"])
        if t["etat"] == "ok":
            a["controles"].append((nom, "ok", ""))
        elif t["etat"] == "ignore":
            a["controles"].append((nom, "nv", "Non exécuté"))
        elif _non_abouti(t["message"]) or a["type"] == "essai":
            a["controles"].append((nom, "nv", "Test non abouti"))
            a["non_verifies"].append(f"« {nom} » : le test n'a pas abouti, il faut vérifier si cela vient du test ou de l'application.")
        else:
            a["controles"].append((nom, "ko", "Voir les problèmes relevés"))
            a["problemes"].append(_probleme({
                "gravite": "moyenne", "titre": nom, "explication": "Le résultat obtenu n'est pas celui attendu par ce test.",
                "impact": "Comportement à confirmer avec l'équipe.", "action": "Reproduire le cas, puis corriger si besoin."},
                technique=[_premiere_ligne(t["message"])]))

    if a["cahier"]:
        # Les deux parties du test : contrôles automatiques + cas demandés dans le cahier
        etats = [c[1] for c in a["controles"]] + [c["etat"] for c in a["cahier"]]
        a["chiffres"] = ([(len(a["controles"]), "contrôles automatiques", "bleu")] if a["controles"] else []) + [
            (len(a["cahier"]), "cas du cahier de test", "bleu"), (etats.count("ok"), "conformes", "vert"),
            (etats.count("ko"), "non conformes", "rouge"), (etats.count("nv"), "non vérifiés", "orange")]
    elif pages:
        sains = sum(p["etat"] == "OK" for p in pages)
        a["chiffres"] = [(len(pages), "pages visitées", "bleu"), (sains, "pages sans problème", "vert"),
                         (sum(p["etat"] == "KO" for p in pages), "pages avec un problème", "orange")]
    else:
        a["chiffres"] = [(len(a["controles"]), "contrôles", "bleu"),
                         (sum(c[1] == "ok" for c in a["controles"]), "conformes", "vert"),
                         (sum(c[1] != "ok" for c in a["controles"]), "à examiner", "orange")]


def _premiere_ligne(message: str) -> str:
    lignes = [l.strip() for l in message.splitlines() if l.strip()]
    return _sans_parametres(lignes[0])[:260] if lignes else ""


def _analyser_decouverte(a: dict, dossier: pathlib.Path, journal: str):
    noeuds = _json(dossier / "carte.json", {}).get("noeuds", [])
    a["injoignable"] = not noeuds and bool(RESEAU.search(journal))
    if a["injoignable"]:
        return
    ecrans: "OrderedDict[str, dict]" = OrderedDict()
    for n in noeuds:
        # L'écran d'arrivée est souvent décrit une première fois pendant son chargement :
        # si la visite l'a retrouvé ensuite, on garde la version complète.
        if n.get("profondeur") == 0 and any(m is not n and m.get("url") == n.get("url") for m in noeuds):
            continue
        nom = nettoyer_titre(n.get("titre", ""), "Écran sans titre")
        capture = f"captures/{n['id']}.png"
        # Deux pages peuvent porter le même titre ; un panneau ouvert garde l'adresse de sa page
        e = ecrans.setdefault((nom, n.get("url", "")), {"nom": nom, "formulaires": 0, "listes": 0, "actions": 0, "capture": ""})
        e["formulaires"] = max(e["formulaires"], len(n.get("formulaires", [])))
        e["listes"] = max(e["listes"], len(n.get("tableaux", [])))
        e["actions"] = max(e["actions"], len(n.get("actions", [])))
        if not e["capture"] and (dossier / capture).exists():
            e["capture"] = capture
    a["ecrans"] = list(ecrans.values())

    groupes: "OrderedDict[tuple, dict]" = OrderedDict()
    for e in _json(dossier / "decouverte.json", {}).get("erreurs", []):
        m = HTTP.search(e)
        if m:
            cle = (int(m[1]), _service(m[3]))
            base = _expliquer_http(*cle)
            if cle[0] < 500:  # relevé en arrière-plan, sans effet constaté à l'écran
                base.update(gravite="basse", impact="L'effet pour l'utilisateur n'a pas été constaté pendant la visite.")
            g = groupes.setdefault(cle, _probleme(base))
            ligne = _sans_parametres(m[0])
            if ligne not in g["technique"]:
                g["technique"].append(ligne)
    a["problemes"] += list(groupes.values())

    perdus = len(re.findall(r"retour impossible", journal))
    if RESEAU.search(journal) or perdus:
        detail = f" {_pluriel(perdus, 'écran repéré n’a', 'écrans repérés n’ont')} pas pu être visité{'s' if perdus > 1 else ''} en détail." if perdus else ""
        a["non_verifies"].append("L'application a cessé de répondre par moments : la carte est partielle." + detail)
    a["visite"] = visite = _json(dossier / "decouverte.json", {}).get("visite") or {}
    if visite.get("limite"):
        a["non_verifies"].append(f"La visite s'est arrêtée avant la fin : {visite['limite']}.")
    if visite.get("non_ouvertes"):
        noms = ", ".join(_sans_parametres(u).split("#/")[-1] for u in visite["non_ouvertes"][:8])
        a["non_verifies"].append(f"{_pluriel(len(visite['non_ouvertes']), 'page')} que l'outil n'a pas pu lire : {noms}.")
    a["non_verifies"].append("Les écrans accessibles seulement après un enregistrement, un paiement ou avec un autre compte. "
                             "Un écran absent de cette carte n'est pas un écran absent de l'application.")
    a["chiffres"] = [(len(a["ecrans"]), "écrans différents" if len(a["ecrans"]) > 1 else "écran trouvé", "bleu"),
                     (sum(e["formulaires"] for e in a["ecrans"]), "formulaires repérés", "vert"),
                     (sum(e["listes"] for e in a["ecrans"]), "listes repérées", "orange")]


def _verdict(a: dict, execution: dict) -> dict:
    n = len(a["problemes"])
    hautes = sum(p["gravite"] == "haute" for p in a["problemes"])
    if a["injoignable"]:
        return {"couleur": "gris", "titre": "Test non réalisé : l'application ne répondait pas",
                "texte": "Le poste de test n'a pas pu joindre l'application. Ce résultat ne dit rien de sa qualité : "
                         "il faut vérifier le réseau ou le VPN, puis relancer le test."}
    if execution.get("statut") in ("erreur", "interrompu"):
        return {"couleur": "gris", "titre": "Test interrompu avant la fin",
                "texte": "Les résultats ci-dessous sont incomplets. Il faut relancer le test avant de conclure."}
    if a["type"] == "decouverte":
        suite = (f"{_pluriel(n, 'type d’erreur', 'types d’erreurs')} du serveur relevé{'s' if n > 1 else ''} pendant la visite."
                 if n else "Aucune erreur du serveur relevée pendant la visite.")
        return {"couleur": "orange" if hautes else "bleu",
                "titre": _pluriel(len(a["ecrans"]), "écran cartographié", "écrans cartographiés")
                         + ("" if a.get("visite") and not a["visite"]["limite"] else " (visite partielle)"),
                "texte": (f"{a['visite']['adresses_ouvertes']} pages ouvertes sur {a['visite']['adresses_trouvees']} adresses trouvées. "
                          if a.get("visite") else "") + suite + " L'application peut contenir d'autres écrans. Une cartographie ne remplace pas un test."}
    non_conformes = sum(c["etat"] == "ko" for c in a["cahier"])
    if non_conformes:
        autres = n - non_conformes
        return {"couleur": "rouge" if hautes else "orange",
                "titre": (f"{_pluriel(non_conformes, 'cas non conforme', 'cas non conformes')} sur les {len(a['cahier'])} du cahier"
                          if len(a["cahier"]) > 1 else f"Le cas {a['cahier'][0]['numero']} n'est pas conforme"),
                "texte": ("Ces tests viennent d'être écrits par l'IA : vérifier chaque cas avant de conclure. " if a["type"] == "essai" else "")
                         + (f"{_pluriel(autres, 'autre problème relevé', 'autres problèmes relevés')} en dehors du cahier." if autres
                            else "Aucun autre problème relevé.")}
    if hautes:
        touchees = sum(p["etat"] == "KO" for p in a["pages"])
        detail = f" {touchees} pages sur {len(a['pages'])} sont touchées." if touchees > 1 else ""
        return {"couleur": "rouge", "titre": f"{_pluriel(hautes, 'problème important', 'problèmes importants')} à corriger",
                "texte": f"Au total, {_pluriel(n, 'problème a été relevé', 'problèmes ont été relevés')}.{detail}"}
    if n:
        return {"couleur": "orange", "titre": f"{_pluriel(n, 'point')} à examiner, aucun problème important",
                "texte": "Les contrôles effectués n'ont montré aucun blocage."}
    if a["cahier"] and all(c["etat"] == "ok" for c in a["cahier"]) and all(c[1] == "ok" for c in a["controles"]):
        quoi = f"les {len(a['cahier'])} cas du cahier" if len(a["cahier"]) > 1 else "le cas du cahier"
        return {"couleur": "vert", "titre": f"Tout est conforme : contrôles automatiques et {quoi}" if a["controles"]
                else quoi[0].upper() + quoi[1:] + (" sont conformes" if len(a["cahier"]) > 1 else " est conforme"),
                "texte": "Aucun problème relevé pendant ce test."}
    if a["type"] == "essai" or any(c[1] != "ok" for c in a["controles"]) or any(c["etat"] != "ok" for c in a["cahier"]):
        return {"couleur": "orange", "titre": "Aucun problème prouvé, mais des contrôles à revoir",
                "texte": "Certains contrôles n'ont pas abouti. Ils sont listés plus bas."}
    return {"couleur": "vert", "titre": "Aucun problème détecté",
            "texte": "Tous les contrôles effectués sont conformes. Les limites du test sont rappelées en fin de rapport."}


# ------------------------------------------------------------------------ mise en page
_CSS = """
:root{--bleu:#4E81BA;--fonce:#1F3A5F;--vert:#80C353;--orange:#ED7623;--gris:#6B7A90;--rouge:#C0392B;--trait:#DCE3EC;--clair:#F4F7FB}
*{box-sizing:border-box}
html{-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{margin:0;background:#E9EDF3;color:#243246;font:14px/1.5 Calibri,"Segoe UI",system-ui,sans-serif}
.feuille{max-width:920px;margin:24px auto;background:#fff;box-shadow:0 2px 14px rgba(31,58,95,.12)}
.entete{background:var(--fonce);color:#fff;padding:30px 40px;display:flex;gap:26px;align-items:center}
.entete img{width:74px;background:#fff;padding:7px;border-radius:8px;flex:none}
.entete p{margin:0;opacity:.85}.entete h1{margin:2px 0 6px;font-size:29px;line-height:1.15}
.corps{padding:26px 40px 36px}
.verdict{border-left:7px solid var(--c);background:var(--clair);padding:16px 20px;margin-bottom:20px}
.verdict h2{margin:0 0 4px;font-size:21px;color:var(--c);border:0;padding:0}.verdict p{margin:0}
.rouge{--c:var(--rouge)}.orange{--c:#C75B10}.vert{--c:#4B8A25}.bleu{--c:var(--fonce)}.gris{--c:var(--gris)}
.chiffres{display:flex;gap:14px;margin-bottom:8px}
.chiffres div{flex:1;border:1px solid var(--trait);border-top:4px solid var(--c);padding:10px 14px}
.chiffres b{display:block;font-size:30px;line-height:1.1;color:var(--c)}
h2{font-size:18px;color:var(--fonce);margin:28px 0 12px;padding-bottom:5px;border-bottom:2px solid var(--bleu);break-after:avoid}
table{width:100%;border-collapse:collapse;font-size:13px}
th{background:var(--bleu);color:#fff;text-align:left;padding:7px 10px}
td{padding:6px 10px;border-bottom:1px solid var(--trait);vertical-align:top}
.cahier td:nth-child(2),.cahier td:nth-child(3){width:28%}
tr{break-inside:avoid}tbody tr:nth-child(even) td{background:#FAFBFD}
.etat{white-space:nowrap;font-weight:700}.e-ok{color:#4B8A25}.e-ko{color:var(--rouge)}.e-nv{color:#B8560F}
.pb{border:1px solid var(--trait);border-left:5px solid var(--c);padding:14px 18px;margin-bottom:14px;break-inside:avoid}
.pb h3{margin:0 0 6px;font-size:16px;color:var(--fonce)}.pb p{margin:4px 0}
.pb .g{float:right;color:#fff;background:var(--c);font-size:12px;font-weight:700;padding:2px 10px;border-radius:3px}
.pb img{width:100%;max-height:270px;object-fit:cover;object-position:top;border:1px solid var(--trait);margin-top:10px;display:block}
.galerie{display:grid;grid-template-columns:1fr 1fr;gap:14px}
figure{margin:0;break-inside:avoid}figure img{width:100%;height:190px;object-fit:cover;object-position:top;border:1px solid var(--trait);display:block}
figcaption{font-size:12.5px;color:var(--gris);padding-top:4px}
ul{margin:6px 0;padding-left:20px}li{margin:4px 0}
.annexe{font-size:11.5px;color:#48566B}.annexe code{font-family:Consolas,monospace;overflow-wrap:anywhere}
.pied{margin-top:26px;padding-top:10px;border-top:1px solid var(--trait);font-size:12px;color:var(--gris)}
@media(max-width:640px){.entete,.corps{padding-left:18px;padding-right:18px}.chiffres{flex-wrap:wrap}.galerie{grid-template-columns:1fr}}
@page{size:A4;margin:14mm 14mm 16mm}
@media print{body{background:#fff;font-size:10.5pt}.feuille{margin:0;max-width:none;box-shadow:none}.corps{padding:18px 0 0}
 .entete{padding:22px 26px}table{font-size:9.5pt}figure img{height:158px}.pied{display:none}}
"""
_ETATS = {"ok": "✓ Conforme", "ko": "✗ Problème", "nv": "! À vérifier"}


def _img(chemin: str, alt: str) -> str:
    return f'<img src="{escape(chemin, quote=True)}" alt="{escape(alt, quote=True)}">'


def en_html(a: dict) -> str:
    e = escape
    logo = "data:image/png;base64," + base64.b64encode(LOGO.read_bytes()).decode() if LOGO.exists() else ""
    v = a["verdict"]
    h = [f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(a['genre'])} — {e(a['application'])}</title><style>{_CSS}</style></head><body><main class="feuille">
<header class="entete">{f'<img src="{logo}" alt="ACE3I Africa">' if logo else ''}<div>
<p>{e(a['genre'])}</p><h1>{e(a['application'])}</h1>
<p>{e(a['date'])} · durée {e(a['duree'])} · exécution n° {a['numero']}{' · ' + e(a['url']) if a['url'] else ''}</p></div></header>
<div class="corps"><section class="verdict {v['couleur']}"><h2>{e(v['titre'])}</h2><p>{e(v['texte'])}</p></section>"""]

    chiffres = list(a["chiffres"])
    if chiffres and a["ecritures"] is not None:
        chiffres.append((a["ecritures"], "modification envoyée au site" if a["ecritures"] < 2 else "modifications envoyées au site", "gris"))
    if chiffres:
        h.append('<div class="chiffres">' + "".join(
            f'<div class="{c}"><b>{n}</b>{e(t)}</div>' for n, t, c in chiffres) + "</div>")

    if a["cahier"]:
        h.append('<h2>Cas spécifiques demandés (cahier de test)</h2><table class="cahier"><thead><tr><th>N°</th><th>Scénario</th><th>Résultat attendu</th>'
                 "<th>Résultat</th></tr></thead><tbody>")
        noms = {"ok": "✓ Conforme", "ko": "✗ Non conforme", "nv": "! Non vérifié"}
        h += [f'<tr><td class="etat">{e(c["numero"])}</td><td>{e(c["scenario"])}</td><td>{e(c["attendu"])}</td>'
              f'<td><span class="etat e-{c["etat"]}">{noms[c["etat"]]}</span>{"<br>" + e(c["detail"]) if c["detail"] else ""}</td></tr>'
              for c in a["cahier"]]
        h.append("</tbody></table>")

    if a["problemes"]:
        h.append("<h2>Problèmes relevés</h2>")
        for p in a["problemes"]:
            couleur = {"haute": "rouge", "moyenne": "orange", "basse": "gris"}[p["gravite"]]
            h.append(f'<article class="pb {couleur}"><span class="g">{GRAVITES[p["gravite"]]}</span><h3>{e(p["titre"])}</h3>'
                     f'<p>{e(p["explication"])}</p><p><b>Conséquence :</b> {e(p["impact"])}</p>'
                     f'<p><b>Action proposée :</b> {e(p["action"])}</p>')
            if p["pages"]:
                titre = "Page concernée" if len(p["pages"]) == 1 else f"{len(p['pages'])} pages concernées"
                h.append(f"<p><b>{titre} :</b> {e(' ; '.join(p['pages'][:12]))}{' ; …' if len(p['pages']) > 12 else ''}</p>")
            if p["capture"]:
                h.append(_img(p["capture"], "Capture de la page concernée"))
            h.append("</article>")

    if a["controles"]:
        h.append("<h2>Contrôles automatiques</h2><table><thead><tr><th>Contrôle</th><th>Résultat</th><th>Détail</th></tr></thead><tbody>")
        h += [f'<tr><td>{e(n)}</td><td class="etat e-{s}">{_ETATS[s]}</td><td>{e(d)}</td></tr>' for n, s, d in a["controles"]]
        h.append("</tbody></table>")

    if a["ecrans"]:
        h.append("<h2>Écrans identifiés</h2><table><thead><tr><th>Écran</th><th>Formulaires</th><th>Listes</th><th>Boutons et liens</th></tr></thead><tbody>")
        h += [f"<tr><td>{e(x['nom'])}</td><td>{x['formulaires'] or '—'}</td><td>{x['listes'] or '—'}</td><td>{x['actions'] or '—'}</td></tr>" for x in a["ecrans"]]
        h.append("</tbody></table>")

    if a["non_verifies"] and not a["injoignable"]:
        h.append("<h2>Ce qui n'a pas pu être vérifié</h2><ul>" + "".join(f"<li>{e(t)}</li>" for t in a["non_verifies"]) + "</ul>")

    if not a["injoignable"]:
        limites = ["Ce test est automatique : il vérifie que l'application répond et s'affiche. "
                   + ("Les règles métier ne sont vérifiées que pour les cas du cahier marqués conformes ou non conformes." if a["cahier"]
                      else "Il ne vérifie pas que les calculs, les soldes ou les règles métier sont justes.")]
        if a["verrou_actif"]:
            limites.append("Le test s'est fait en lecture seule : les enregistrements, paiements et suppressions n'ont pas été essayés.")
        elif a["verrou_actif"] is False:
            limites.append("La protection contre les écritures était levée pour ce test. "
                           + ("Aucune modification n'a été envoyée au site." if not a["ecritures"]
                              else f"{_pluriel(a['ecritures'], 'modification envoyée', 'modifications envoyées')} au site de test."))
        if any(x["capture"] for x in a["ecrans"] + a["pages"]):
            limites.append("Les captures peuvent montrer des données de l'application : vérifier avant toute diffusion externe.")
        h.append("<h2>Limites de ce test</h2><ul>" + "".join(f"<li>{e(t)}</li>" for t in limites) + "</ul>")

    illustrations = [x for x in (a["ecrans"] or [p for p in a["pages"] if p["etat"] == "OK"]) if x["capture"]]
    if illustrations:
        total = len(illustrations)
        choix = illustrations if a["ecrans"] else illustrations[::max(1, total // GALERIE_MAX)][:GALERIE_MAX]
        h.append(f"<h2>{'Aperçu des écrans' if a['ecrans'] else 'Exemples de pages sans problème'}</h2><div class=\"galerie\">")
        h += [f"<figure>{_img(x['capture'], x['nom'])}<figcaption>{e(x['nom'])}</figcaption></figure>" for x in choix]
        h.append("</div>")

    if a["pages"]:
        etats = {"OK": ("ok", "✓ Sans problème"), "KO": ("ko", "✗ Problème"), "VERROU": ("nv", "! Vérifiée en partie")}
        h.append("<h2>Liste des pages visitées</h2><table><thead><tr><th>N°</th><th>Page</th><th>Résultat</th></tr></thead><tbody>")
        for i, p in enumerate(a["pages"], 1):
            c, t = etats.get(p["etat"], ("nv", p["etat"]))
            h.append(f'<tr><td>{i}</td><td>{e(p["nom"])}</td><td class="etat e-{c}">{e(t)}</td></tr>')
        h.append("</tbody></table>")

    technique = [(p["titre"], p["technique"]) for p in a["problemes"] if p["technique"]]
    if technique:
        h.append('<section class="annexe"><h2>Annexe pour l\'équipe technique</h2>')
        for titre, lignes in technique:
            h.append(f"<p><b>{e(titre)}</b></p><ul>" + "".join(f"<li><code>{e(l)}</code></li>" for l in lignes[:15]) + "</ul>")
            if len(lignes) > 15:
                h.append(f"<p>… et {len(lignes) - 15} autres demandes.</p>")
        h.append("</section>")
    h.append('<p class="pied">ACE3I Africa · Rapport produit automatiquement par Novelia QA</p></div></main></body></html>')
    return "\n".join(h)


# -------------------------------------------------------------------------- écriture
def _ecrire_pdf(source: pathlib.Path, cible: pathlib.Path, pied: str):
    from playwright.sync_api import sync_playwright

    style = "font:8px Calibri,sans-serif;color:#6B7A90;width:100%;padding:0 14mm;display:flex;justify-content:space-between"
    with sync_playwright() as p:
        try:
            navigateur = p.chromium.launch(channel="chrome", headless=True)
        except Exception:
            navigateur = p.chromium.launch(headless=True)
        try:
            page = navigateur.new_page(java_script_enabled=False)
            page.goto(source.resolve().as_uri(), wait_until="load")
            page.pdf(path=str(cible), prefer_css_page_size=True, print_background=True, display_header_footer=True,
                     header_template="<span></span>",
                     footer_template=f'<div style="{style}"><span>{escape(pied)}</span><span>Page <span class="pageNumber"></span>'
                                     ' / <span class="totalPages"></span></span></div>')
        finally:
            navigateur.close()


_verrou_ecriture = threading.Lock()


def disponible(execution: dict) -> bool:
    """Une génération IA n'est pas un test (voir les propositions), un enregistrement abandonné non plus."""
    if execution.get("type") == "enregistrement" and execution.get("statut") != "termine":
        return False
    return execution.get("statut") in ("termine", "erreur", "interrompu") and execution.get("type") != "generation_ia"


_verdicts: dict[tuple, dict] = {}


def verdict(execution: dict) -> dict | None:
    """Conclusion du rapport, affichée aussi dans les listes. Gardée en mémoire : un test terminé ne change plus."""
    if not disponible(execution):
        return None
    cle = (str(profils.DOSSIER_RUNS), execution["id"], execution["debut"], execution["statut"])
    if cle not in _verdicts:
        a = analyser(execution, None, profils.DOSSIER_RUNS / str(execution["id"]))
        _verdicts[cle] = {"verdict": a["verdict"],
                          "chiffres": [{"valeur": n, "texte": texte, "ton": ton} for n, texte, ton in a["chiffres"]]}
    return _verdicts[cle]["verdict"]


def chiffres(execution: dict) -> list[dict]:
    """Chiffres clés du rapport (pour la page de détail)."""
    if verdict(execution) is None:
        return []
    return _verdicts[(str(profils.DOSSIER_RUNS), execution["id"], execution["debut"], execution["statut"])]["chiffres"]


def produire(execution_id: int, pdf: bool = True, forcer: bool = False) -> pathlib.Path | None:
    """Écrit le rapport s'il manque (ou s'il date d'une ancienne version du code). Renvoie le fichier demandé."""
    execution = profils.lire_execution(execution_id)
    if not execution or not disponible(execution):
        return None
    dossier = profils.DOSSIER_RUNS / str(execution_id)
    dossier.mkdir(parents=True, exist_ok=True)
    page, document = dossier / NOM_HTML, dossier / NOM_PDF

    def perime(f: pathlib.Path) -> bool:
        return forcer or not f.exists() or f.stat().st_mtime < pathlib.Path(__file__).stat().st_mtime

    with _verrou_ecriture:
        profil = profils.lire(execution["profil_id"]) if execution.get("profil_id") else None
        if perime(page):
            page.write_text(en_html(analyser(execution, profil, dossier)), encoding="utf-8")
        if pdf and perime(document):
            nom = (profil or {}).get("nom") or execution.get("profil_nom") or ""
            _ecrire_pdf(page, document, f"ACE3I Africa · Novelia QA · {nom} · exécution n° {execution_id}")
    return document if pdf else page


if __name__ == "__main__":
    for numero in sys.argv[1:]:
        print(numero, produire(int(numero), forcer=True) or "pas de rapport pour cette exécution")
