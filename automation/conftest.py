"""
Configuration commune des tests QA (toute application web).

REGLE N°1 : RIEN N'EST ENREGISTRE SUR LE SITE.
Le "verrou lecture seule" ci-dessous intercepte toutes les requêtes du navigateur
et bloque celles qui modifient des données (POST, PUT, PATCH, DELETE).
Exceptions : la requête de connexion (pendant le clic sur le bouton de connexion)
et les POST de lecture déclarés dans QA_POST_LECTURE.
Chaque requête bloquée ou autorisée est listée à la fin des tests et dans le dossier des rapports.

Configuration (variables d'environnement) :
  QA_URL, QA_LOGIN_URL, QA_USER, QA_PASSWORD, QA_POST_LECTURE, QA_RAPPORTS,
  QA_TEXTE_CHARGEMENT, QA_ERREURS_CONNUES, QA_SEL_USER, QA_SEL_PASS, QA_SEL_SUBMIT
- Lancé par le service QA (QA_URL présent) : seules les variables QA_* comptent.
- Lancé à la main : le fichier .env est lu ; les anciennes variables NOVELIA_* y restent acceptées.
"""
import datetime
import json
import os
import pathlib
import re

import pytest
from dotenv import load_dotenv
from playwright.sync_api import Page

RACINE = pathlib.Path(__file__).parent
MODE_SERVICE = "QA_URL" in os.environ
if not MODE_SERVICE:
    load_dotenv(RACINE.parent / ".env")


def conf(nom: str, defaut: str = "") -> str:
    """Lit QA_<nom> ; à la main, se rabat sur NOVELIA_<nom> (ancien .env)."""
    valeur = os.getenv(f"QA_{nom}")
    if valeur is None and not MODE_SERVICE:
        valeur = os.getenv(f"NOVELIA_{nom}")
    return defaut if valeur is None or valeur == "" else valeur


def liste(texte: str) -> list[str]:
    return [p.strip() for p in texte.split(",") if p.strip()]


BASE_URL = conf("URL", "https://192.168.1.94").rstrip("/")
LOGIN_URL = conf("LOGIN_URL", BASE_URL)
UTILISATEUR = conf("USER")
MOT_DE_PASSE = conf("PASSWORD")
POST_LECTURE = liste(conf("POST_LECTURE"))
# Verrou provisoire (ne pas gêner les autres testeurs). QA_VERROU=0 : écritures permises (environnement de test).
VERROU_ACTIF = conf("VERROU", "1") != "0"
# Toujours bloquées, même sans verrou (ex. validation finale d'un paiement)
ECRITURES_INTERDITES = liste(conf("ECRITURES_INTERDITES"))
SEL_USER, SEL_PASS, SEL_SUBMIT = conf("SEL_USER"), conf("SEL_PASS"), conf("SEL_SUBMIT")
TEXTES_CHARGEMENT = liste(conf("TEXTE_CHARGEMENT", "Traitement en cours,Chargement en cours,Loading..."))

# Anomalies déjà relevées : elles restent listées dans le rapport final,
# mais ne font pas échouer les tests (sinon elles masqueraient les nouvelles).
# À la main (ancien .env Novelia), on garde par défaut l'anomalie connue de Novelia.
_CONNUES_NOVELIA = "/backend/actuator/info,Failed to load resource: the server responded with a status of 401"
ERREURS_CONNUES = liste(conf("ERREURS_CONNUES", "" if MODE_SERVICE else _CONNUES_NOVELIA))

METHODES_ECRITURE = {"POST", "PUT", "PATCH", "DELETE"}
DOSSIER_RAPPORTS = pathlib.Path(conf("RAPPORTS") or (RACINE / "reports"))
DOSSIER_CAPTURES = DOSSIER_RAPPORTS / "captures" / datetime.datetime.now().strftime("%Y-%m-%d_%H-%M")


def pytest_configure(config):
    """Envoie le rapport HTML et les artefacts Playwright dans DOSSIER_RAPPORTS."""
    DOSSIER_RAPPORTS.mkdir(parents=True, exist_ok=True)
    if hasattr(config.option, "htmlpath"):
        config.option.htmlpath = str(DOSSIER_RAPPORTS / "rapport.html")
    if hasattr(config.option, "output"):
        config.option.output = str(DOSSIER_RAPPORTS / "artefacts")


# Journal global, affiché en fin de session
JOURNAL_BLOQUEES: list[str] = []
JOURNAL_AUTORISEES: list[str] = []
JOURNAL_EFFECTUEES: list[str] = []  # écritures envoyées parce que le verrou est désactivé
JOURNAL_CONNUES: set[str] = set()


# ---------------------------------------------------------------------------
# Navigateur
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session")
def browser_context_args(browser_context_args):
    return {
        **browser_context_args,
        "ignore_https_errors": True,  # certificats internes auto-signés
        "viewport": {"width": 1440, "height": 900},
        "locale": "fr-FR",
    }


# ---------------------------------------------------------------------------
# Verrou lecture seule
# ---------------------------------------------------------------------------
class VerrouLectureSeule:
    def __init__(self, nom_test: str):
        self.nom_test = nom_test
        self.connexion_en_cours = False
        # Tests négatifs (mode règles) : on bloque toute écriture, même si le verrou du profil est levé
        self.forcer_blocage = False
        self.bloquees: list[str] = []
        self.autorisees: list[str] = []
        self.effectuees: list[str] = []

    def _bloquer(self, route, ligne):
        self.bloquees.append(ligne)
        JOURNAL_BLOQUEES.append(ligne)
        print(f"\n[VERROU] Requête bloquée : {ligne}")
        return route.abort("blockedbyclient")

    def intercepter(self, route, request):
        if request.method not in METHODES_ECRITURE:
            return route.continue_()

        ligne = f"{request.method} {request.url}  [{self.nom_test}]"

        if any(p in request.url for p in ECRITURES_INTERDITES):
            return self._bloquer(route, ligne + " (écriture interdite)")

        if self.connexion_en_cours:
            self.autorisees.append(ligne + " (connexion)")
            JOURNAL_AUTORISEES.append(ligne + " (connexion)")
            return route.continue_()

        if request.method == "POST" and any(p in request.url for p in POST_LECTURE):
            self.autorisees.append(ligne + " (POST de lecture déclaré)")
            JOURNAL_AUTORISEES.append(ligne + " (POST de lecture déclaré)")
            return route.continue_()

        if self.forcer_blocage:
            return self._bloquer(route, ligne + " (test négatif)")

        if not VERROU_ACTIF:
            self.effectuees.append(ligne)
            JOURNAL_EFFECTUEES.append(ligne)
            return route.continue_()

        return self._bloquer(route, ligne)


@pytest.fixture(autouse=True)
def verrou(context, request) -> VerrouLectureSeule:
    # Le verrou est posé sur le contexte AVANT l'ouverture de toute page
    v = VerrouLectureSeule(request.node.name)
    context.route("**/*", v.intercepter)

    # Toute boîte "Êtes-vous sûr ?" est annulée automatiquement
    def annuler_dialogue(dialog):
        print(f"\n[VERROU] Boîte de dialogue annulée : {dialog.type} « {dialog.message} »")
        dialog.dismiss()

    for p in context.pages:
        p.on("dialog", annuler_dialogue)
    context.on("page", lambda p: p.on("dialog", annuler_dialogue))
    yield v


# ---------------------------------------------------------------------------
# Surveillance des erreurs (console JS, erreurs HTTP)
# ---------------------------------------------------------------------------
class Surveillance:
    """
    Relève les erreurs de la page.
    - erreurs_http : réponses 4xx / 5xx du serveur (toujours un vrai problème)
    - erreurs_js   : erreurs JavaScript et erreurs console
    Les messages provoqués par le verrou (ERR_BLOCKED_BY_CLIENT) sont ignorés.
    """

    def __init__(self, page: Page):
        self.erreurs_http: list[str] = []
        self.erreurs_js: list[str] = []
        page.on("console", self._console)
        page.on("pageerror", lambda e: self._ajouter(self.erreurs_js, f"Erreur JavaScript : {e}"))
        page.on("response", self._reponse)

    @property
    def erreurs(self) -> list[str]:
        return self.erreurs_http + self.erreurs_js

    def _ajouter(self, liste_: list[str], message: str):
        if any(c in message for c in ERREURS_CONNUES):
            JOURNAL_CONNUES.add(message)
        elif message not in liste_:
            liste_.append(message)

    def _console(self, msg):
        if msg.type == "error" and "ERR_BLOCKED_BY_CLIENT" not in msg.text:
            self._ajouter(self.erreurs_js, f"Console : {msg.text[:300]}")

    def _reponse(self, response):
        if response.status >= 400:
            self._ajouter(self.erreurs_http, f"HTTP {response.status} : {response.request.method} {response.url}")

    def reinitialiser(self):
        self.erreurs_http.clear()
        self.erreurs_js.clear()


@pytest.fixture
def surveillance(page) -> Surveillance:
    return Surveillance(page)


# ---------------------------------------------------------------------------
# Outils
# ---------------------------------------------------------------------------
def capture(page: Page, nom: str) -> pathlib.Path:
    DOSSIER_CAPTURES.mkdir(parents=True, exist_ok=True)
    nom_fichier = re.sub(r"[^\w\-]+", "_", nom).strip("_")[:80] or "page"
    chemin = DOSSIER_CAPTURES / f"{nom_fichier}.png"
    page.screenshot(path=str(chemin), full_page=True)
    return chemin


def attendre_chargement(page: Page, delai_ms: int = 10000) -> bool:
    """
    Attend la fin du chargement : réseau calme puis disparition des textes de chargement
    (QA_TEXTE_CHARGEMENT). Renvoie False si l'un d'eux est encore visible après 30 s.
    """
    try:
        page.wait_for_load_state("networkidle", timeout=delai_ms)
    except Exception:
        pass
    for texte in TEXTES_CHARGEMENT:
        try:
            page.get_by_text(texte).filter(visible=True).first.wait_for(state="hidden", timeout=30000)
        except Exception:
            return False
    return True


def ecrire_json(nom: str, donnees) -> pathlib.Path:
    DOSSIER_RAPPORTS.mkdir(parents=True, exist_ok=True)
    chemin = DOSSIER_RAPPORTS / nom
    chemin.write_text(json.dumps(donnees, ensure_ascii=False, indent=2), encoding="utf-8")
    return chemin


# ---------------------------------------------------------------------------
# Connexion (sélecteurs donnés, sinon détection automatique du formulaire)
# ---------------------------------------------------------------------------
_JS_MARQUER_FORMULAIRE = """
(mdp) => {
  const visible = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  const avant = (a, b) => a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING;
  const types = ['text', 'email', 'tel', ''];
  const champs = [...document.querySelectorAll('input')]
    .filter(e => visible(e) && types.includes((e.getAttribute('type') || '').toLowerCase()) && avant(e, mdp));
  const user = champs[champs.length - 1];
  if (user) user.setAttribute('data-qa-user', '1');

  const form = mdp.closest('form');
  let bouton = form && [...form.querySelectorAll('button[type=submit], input[type=submit], button:not([type])')]
    .find(visible);
  if (!bouton) {
    const motif = /(connexion|se connecter|connecter|login|log in|sign in|valider|entrer)/i;
    bouton = [...document.querySelectorAll('button, input[type=submit], input[type=button], a')]
      .find(e => visible(e) && motif.test(e.innerText || e.value || ''));
  }
  if (bouton) bouton.setAttribute('data-qa-submit', '1');
  return { user: !!user, bouton: !!bouton };
}
"""


def se_connecter(page: Page, verrou: VerrouLectureSeule):
    if not UTILISATEUR or not MOT_DE_PASSE:
        pytest.skip("Identifiants absents (QA_USER / QA_PASSWORD)")

    page.goto(LOGIN_URL)
    attendre_chargement(page)

    mdp = page.locator(SEL_PASS) if SEL_PASS else page.locator("input[type=password]").filter(visible=True)
    mdp = mdp.first
    try:
        mdp.wait_for(state="visible", timeout=20000)
    except Exception:
        capture(page, "echec_connexion")
        pytest.fail(f"Aucun champ mot de passe trouvé sur {LOGIN_URL} : vérifie l'URL de connexion "
                    "ou renseigne le sélecteur QA_SEL_PASS dans le profil")

    trouve = {"user": True, "bouton": True}
    if not (SEL_USER and SEL_SUBMIT):
        trouve = mdp.evaluate(_JS_MARQUER_FORMULAIRE)
    champ_user = page.locator(SEL_USER or "[data-qa-user]").first
    bouton = page.locator(SEL_SUBMIT or "[data-qa-submit]").first

    if not trouve["user"] and not SEL_USER:
        pytest.fail("Champ identifiant introuvable : renseigne le sélecteur QA_SEL_USER dans le profil")

    url_avant = page.url
    champ_user.fill(UTILISATEUR)
    mdp.fill(MOT_DE_PASSE)

    verrou.connexion_en_cours = True
    try:
        if trouve["bouton"] or SEL_SUBMIT:
            bouton.click()
        else:
            mdp.press("Enter")
        # Connexion réussie : l'URL change ou le champ mot de passe disparaît
        page.wait_for_function(
            """([avant]) => location.href !== avant ||
                 ![...document.querySelectorAll('input[type=password]')].some(e => e.offsetWidth || e.offsetHeight)""",
            arg=[url_avant],
            timeout=20000,
        )
    except Exception as e:
        capture(page, "echec_connexion")
        pytest.fail(f"Connexion échouée (toujours sur la page de connexion après 20 s) : {type(e).__name__}")
    finally:
        verrou.connexion_en_cours = False
    attendre_chargement(page)


@pytest.fixture
def page_connectee(page, verrou) -> Page:
    se_connecter(page, verrou)
    return page


# ---------------------------------------------------------------------------
# Résumé en fin de session
# ---------------------------------------------------------------------------
def pytest_terminal_summary(terminalreporter):
    DOSSIER_RAPPORTS.mkdir(parents=True, exist_ok=True)
    fichier = DOSSIER_RAPPORTS / "verrou_lecture_seule.txt"
    lignes = ["=== Requêtes d'écriture BLOQUÉES (jamais envoyées au serveur) ==="]
    lignes += JOURNAL_BLOQUEES or ["(aucune)"]
    lignes += ["", "=== Requêtes d'écriture AUTORISÉES ==="]
    lignes += JOURNAL_AUTORISEES or ["(aucune)"]
    lignes += ["", f"=== Écritures EFFECTUÉES (verrou {'actif' if VERROU_ACTIF else 'DÉSACTIVÉ'}) ==="]
    lignes += JOURNAL_EFFECTUEES or ["(aucune)"]
    fichier.write_text("\n".join(lignes), encoding="utf-8")
    ecrire_json("verrou.json", {
        "verrou_actif": VERROU_ACTIF,
        "bloquees": JOURNAL_BLOQUEES,
        "autorisees": JOURNAL_AUTORISEES,
        "effectuees": JOURNAL_EFFECTUEES,
        "anomalies_connues": sorted(JOURNAL_CONNUES),
        "captures": str(DOSSIER_CAPTURES),
    })

    terminalreporter.section("Verrou lecture seule" if VERROU_ACTIF else "Verrou DÉSACTIVÉ (environnement de test)")
    terminalreporter.write_line(f"Requêtes bloquées : {len(JOURNAL_BLOQUEES)}")
    terminalreporter.write_line(f"Écritures effectuées : {len(JOURNAL_EFFECTUEES)}")
    terminalreporter.write_line(f"Requêtes autorisées : {len(JOURNAL_AUTORISEES)}")
    terminalreporter.write_line(f"Détail : {fichier}")
    terminalreporter.write_line(f"Captures : {DOSSIER_CAPTURES}")

    if JOURNAL_CONNUES:
        terminalreporter.section("Anomalies connues (toujours présentes)")
        for m in sorted(JOURNAL_CONNUES):
            terminalreporter.write_line(f"- {m}")
