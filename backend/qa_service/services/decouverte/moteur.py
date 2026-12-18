"""
Moteur de découverte d'une application web.

    1. ouvre une session (connexion automatique si un compte est fourni) ;
    2. décrit chaque écran (actions, formulaires, tableaux, dialogues) ;
    3. clique uniquement les actions sûres, jamais les envois ni les suppressions ;
    4. construit le graphe d'états et les parcours candidats ;
    5. calcule un score de complétude et écrit les artefacts.

Aucune écriture n'atteint le serveur : le verrou réseau bloque POST/PUT/PATCH/DELETE.
"""
from __future__ import annotations

import dataclasses
import datetime
import json
import pathlib
import re
import time
from collections import deque
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from . import actions as classif
from . import capture, empreinte
from . import parcours as minage
from . import score as notation
from .graphe import Graphe
from .verrou import VerrouDecouverte

VERSION = "1.0"

_JS_MARQUER = """
(mdp) => {
  const visible = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  const avant = (a, b) => a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING;
  const types = ['text', 'email', 'tel', 'search', ''];
  const champs = [...document.querySelectorAll('input')]
    .filter(e => visible(e) && types.includes((e.getAttribute('type') || '').toLowerCase()) && avant(e, mdp));
  const user = champs[champs.length - 1];
  if (user) user.setAttribute('data-qa-user', '1');
  const form = mdp.closest('form');
  let bouton = form && [...form.querySelectorAll('button[type=submit], input[type=submit]')].find(visible);
  if (!bouton) {
    const motif = /(connexion|se connecter|connecter|login|log in|sign in|valider|entrer)/i;
    bouton = [...document.querySelectorAll('button, input[type=submit], a')]
      .find(e => visible(e) && motif.test(e.innerText || e.value || ''));
  }
  if (bouton) bouton.setAttribute('data-qa-submit', '1');
  return { user: !!user, bouton: !!bouton };
}
"""


@dataclasses.dataclass
class Options:
    url: str
    login_url: str = ""
    utilisateur: str = ""
    mot_de_passe: str = ""
    sel_user: str = ""
    sel_pass: str = ""
    sel_submit: str = ""
    post_lecture: tuple[str, ...] = ()
    ecritures_interdites: tuple[str, ...] = ()
    erreurs_connues: tuple[str, ...] = ()
    texte_chargement: tuple[str, ...] = ()
    verrou: bool = True
    profondeur_max: int = 3
    pages_max: int = 30
    actions_max: int = 12
    minutes_max: float = 10
    lenteur: int = 0
    headless: bool = True
    navigateur: str = "chrome"
    captures: bool = True

    def publique(self) -> dict:
        """Options sérialisables : le mot de passe n'y figure jamais."""
        donnees = dataclasses.asdict(self)
        donnees.pop("mot_de_passe", None)
        for cle in ("post_lecture", "ecritures_interdites", "erreurs_connues", "texte_chargement"):
            donnees[cle] = list(donnees[cle])
        return donnees


class Decouvreur:
    def __init__(self, options: Options, journal=None):
        self.options = options
        self._callback = journal or (lambda _t: None)
        self._lignes: list[str] = []
        self._erreurs: list[str] = []
        self._erreurs_detail: dict[str, dict] = {}
        self._requetes: list[dict] = []
        parties = urlsplit(options.url)
        self._origine = f"{parties.scheme}://{parties.netloc}"
        self._url_racine = options.url
        self._adresses: deque = deque()     # (adresse, libellé, écran source, profondeur) à ouvrir
        self._vues: set[str] = set()
        self._modeles: set[str] = set()     # adresses aux numéros masqués, pour les lignes de tableaux
        self._non_ouvertes: list[str] = []
        self._communes: set[tuple] = set()  # actions présentes dès l'accueil (menu) : essayées une seule fois
        self._en_cours: set = set()         # requêtes pas encore terminées
        self._ouvertes = self._menu_trouve = 0
        self._limite = ""
        self._rechargeable = True
        self._fin = float("inf")

    # ------------------------------------------------------------------ API
    def executer(self, dossier: pathlib.Path) -> dict:
        dossier = pathlib.Path(dossier)
        dossier.mkdir(parents=True, exist_ok=True)
        if self.options.captures:
            (dossier / "captures").mkdir(exist_ok=True)

        self._journal(f"Découverte de {self.options.url} (profondeur {self.options.profondeur_max}, "
                      f"{self.options.pages_max} écrans max)")
        with sync_playwright() as pilote:
            navigateur = self._lancer(pilote)
            contexte = navigateur.new_context(
                ignore_https_errors=True,
                viewport={"width": 1440, "height": 900},
                locale="fr-FR",
            )
            verrou = VerrouDecouverte(list(self.options.post_lecture),
                                      list(self.options.ecritures_interdites),
                                      actif=self.options.verrou)
            verrou.installer(contexte)
            page = contexte.new_page()
            contexte.on("page", lambda nouvelle: self._ignorer_onglet(nouvelle, page))
            page.set_default_timeout(10000)
            page.on("response", self._sur_reponse)
            page.on("request", lambda q: q.resource_type in ("xhr", "fetch", "document", "script") and self._en_cours.add(q))
            page.on("requestfinished", lambda q: self._en_cours.discard(q))
            page.on("requestfailed", lambda q: self._en_cours.discard(q))
            self._verrou = verrou
            self._fin = time.monotonic() + self.options.minutes_max * 60

            try:
                self._ouvrir_session(page, verrou)
                self._url_racine = page.url
                graphe, liste_parcours = self._explorer(page, verrou, dossier)
            finally:
                contexte.close()
                navigateur.close()

        score = notation.calculer(graphe, liste_parcours, verrou, self._erreurs,
                                  list(self._erreurs_detail.values()))
        resultat = self._resultat(graphe, liste_parcours, score, verrou)
        self._ecrire(dossier, resultat)
        self._journal(f"Découverte terminée : {graphe.statistiques()['noeuds']} écran(s), "
                      f"{len(liste_parcours)} parcours, score {score['global']}/100")
        return resultat

    # ------------------------------------------------------------- navigateur
    def _lancer(self, pilote):
        options = {"headless": self.options.headless}
        if self.options.navigateur:
            try:
                return pilote.chromium.launch(channel=self.options.navigateur, **options)
            except Exception:
                self._journal("Canal navigateur indisponible, repli sur Chromium embarqué.")
        return pilote.chromium.launch(**options)

    def _sur_reponse(self, response):
        try:
            request = response.request
            type_ressource = request.resource_type
            if type_ressource in ("xhr", "fetch"):
                self._requetes.append({
                    "methode": request.method,
                    "url": response.url,
                    "statut": response.status,
                })
            if response.status >= 400:
                message = f"HTTP {response.status} : {request.method} {response.url}"
                if any(c in message for c in self.options.erreurs_connues):
                    return
                cle = f"{request.method} {response.url} {response.status}"
                entree = self._erreurs_detail.get(cle)
                if entree is None:
                    entree = {
                        "message": message,
                        "methode": request.method,
                        "url": response.url,
                        "statut": response.status,
                        "document": type_ressource == "document",
                        "occurrences": 0,
                    }
                    self._erreurs_detail[cle] = entree
                    self._erreurs.append(message)
                entree["occurrences"] += 1
        except Exception:
            pass

    def _ouvrir_session(self, page, verrou: VerrouDecouverte):
        if self.options.utilisateur and self.options.mot_de_passe:
            self._connecter(page, verrou)
        else:
            self._journal("Aucun identifiant fourni : exploration des pages publiques uniquement")
            page.goto(self.options.url, wait_until="domcontentloaded", timeout=30000)
            self._attendre(page)

    def _connecter(self, page, verrou: VerrouDecouverte):
        url = self.options.login_url or self.options.url
        self._journal(f"Connexion sur {url}")
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        self._attendre(page)

        mdp = (page.locator(self.options.sel_pass) if self.options.sel_pass
               else page.locator("input[type=password]").filter(visible=True)).first
        mdp.wait_for(state="visible", timeout=20000)

        trouve = {"user": True, "bouton": True}
        if not (self.options.sel_user and self.options.sel_submit):
            trouve = mdp.evaluate(_JS_MARQUER)
        champ_user = page.locator(self.options.sel_user or "[data-qa-user]").first
        bouton = page.locator(self.options.sel_submit or "[data-qa-submit]").first
        if not trouve.get("user") and not self.options.sel_user:
            raise RuntimeError("Champ identifiant introuvable (renseigner le sélecteur utilisateur)")

        url_avant = page.url
        champ_user.fill(self.options.utilisateur)
        mdp.fill(self.options.mot_de_passe)
        verrou.connexion_en_cours = True
        try:
            if trouve.get("bouton") or self.options.sel_submit:
                bouton.click()
            else:
                mdp.press("Enter")
            page.wait_for_function(
                """([avant]) => location.href !== avant ||
                     ![...document.querySelectorAll('input[type=password]')].some(e => e.offsetWidth || e.offsetHeight)""",
                arg=[url_avant],
                timeout=20000,
            )
        finally:
            verrou.connexion_en_cours = False
        self._attendre(page)
        self._journal(f"Connecté : {page.url}")

    # -------------------------------------------------------------- exploration
    def _explorer(self, page, verrou: VerrouDecouverte, dossier: pathlib.Path):
        """1. Ouvre toutes les adresses connues (menus repliés compris). 2. Clique les boutons sans risque."""
        graphe = self._graphe = Graphe()
        self._dossier = dossier
        description = self._decrire(page)
        racine, _ = graphe.obtenir_ou_ajouter(description, 0, [])
        self._capturer(page, racine, dossier)
        self._communes = {(a["kind"], a["texte"]) for a in description.get("actions", [])}
        self._noter_adresses(page, racine, 0, [])
        self._menu_trouve = len(self._adresses)
        self._journal(f"{self._menu_trouve} adresse(s) trouvée(s) dans les menus et la page d'accueil")
        self._ouvrir_adresses(page)

        # Un écran découvert en route est ajouté à la fin : graphe.noeuds sert de file
        traites: set[str] = set()
        while len(graphe) < self.options.pages_max and not self._temps_ecoule():
            identifiant = next((n for n in graphe.noeuds if n not in traites), None)
            if identifiant is None:
                break
            traites.add(identifiant)
            if graphe.noeuds[identifiant]["profondeur"] < self.options.profondeur_max:
                self._essayer_boutons(page, identifiant)
        if len(graphe) >= self.options.pages_max:
            self._limite = f"nombre maximal d'écrans atteint ({self.options.pages_max})"
        elif self._temps_ecoule():
            self._limite = f"durée maximale atteinte ({self.options.minutes_max:g} min)"
        if self._limite:
            self._journal(f"Arrêt : {self._limite}")

        liste = minage.extraire(graphe)
        self._journal(f"Parcours candidats : {len(liste)}")
        return graphe, liste

    # ------------------------------------------------- 1. adresses
    def _noter_adresses(self, page, source: str, profondeur: int, chemin: list[dict]):
        """Met en file les adresses encore inconnues de la page. Dans un tableau, une seule ligne par modèle."""
        if profondeur >= self.options.profondeur_max:
            return
        for lien in capture.lire_liens(page):
            href = lien["href"] if "#/" in lien["href"] else lien["href"].split("#")[0]
            if not classif.adresse_ouvrable(href, lien["texte"], self._origine):
                continue
            url = empreinte.normaliser_url(href)
            modele = re.sub(r"[0-9a-f]{8}-[0-9a-f-]{27}|\d+", "#", url)
            if url in self._vues or (lien["tableau"] and modele in self._modeles):
                continue
            self._vues.add(url)
            self._modeles.add(modele)
            self._adresses.append((href, lien["texte"], source, profondeur + 1))

    def _ouvrir_adresses(self, page):
        while self._adresses:
            if len(self._graphe) >= self.options.pages_max or self._temps_ecoule():
                return
            href, texte, source, profondeur = self._adresses.popleft()
            self._requetes.clear()
            action = {"texte": texte, "kind": "lien", "type": "navigation", "href": href}
            try:
                page.goto(href, wait_until="domcontentloaded", timeout=20000)
                self._attendre(page)
                if self._session_perdue(page):
                    self._journal(f"  session perdue sur {href}, reconnexion")
                    self._connecter(page, self._verrou)
                    page.goto(href, wait_until="domcontentloaded", timeout=20000)
                    self._attendre(page)
                    if self._session_perdue(page):
                        self._non_ouvertes.append(href)
                        self._journal(f"  accès refusé : {href}")
                        self._connecter(page, self._verrou)
                        continue
                description = self._decrire(page)
                if self._ecran_vide(description):
                    self._journal(f"  écran vide ignoré ({texte or href})")
                    self._non_ouvertes.append(href)
                    continue
            except Exception as e:
                self._journal(f"  page non ouverte ({texte or href}) : {type(e).__name__}")
                self._non_ouvertes.append(href)
                continue
            self._ouvertes += 1
            self._ajouter(page, description, source, profondeur, [{**action}], action)

    def _ajouter(self, page, description: dict, source: str, profondeur: int, chemin: list[dict], action: dict):
        cible, nouveau = self._graphe.obtenir_ou_ajouter(description, profondeur, chemin)
        self._graphe.ajouter_arete(source, cible, action, list(self._requetes[-5:]))
        if nouveau:
            self._capturer(page, cible, self._dossier)
            self._journal(f"  → {cible} {self._graphe.noeuds[cible]['titre']} (via {action['texte'][:40] or action['kind']})")
            self._noter_adresses(page, cible, profondeur, chemin)

    # ------------------------------------------------- 2. boutons
    def _essayer_boutons(self, page, identifiant: str):
        noeud = self._graphe.noeuds[identifiant]
        actions = self._planifier(noeud, self._graphe, identifiant)
        if not actions:
            return
        self._journal(f"[{identifiant}] {noeud['titre']} — {len(actions)} bouton(s) à essayer")
        for action in actions:
            if len(self._graphe) >= self.options.pages_max or self._temps_ecoule():
                return
            if not self._revenir(page, noeud):
                self._journal(f"[{identifiant}] retour impossible, écran ignoré")
                return
            avant = self._decrire(page)
            if not self._cliquer(page, action):
                continue
            nouvelle = self._decrire(page)
            if self._ecran_vide(nouvelle) or self._session_perdue(page):
                self._journal(f"  écran vide ignoré (via {action['texte'][:40] or action['kind']})")
                continue
            etape = {cle: action.get(cle, "") for cle in ("texte", "kind", "href", "type")}
            if self._meme_ecran(avant, nouvelle):
                # Menu déplié : même écran, mais peut-être de nouvelles adresses
                self._graphe.ajouter_arete(identifiant, identifiant, action, [])
                self._noter_adresses(page, identifiant, noeud["profondeur"], noeud["chemin"])
            else:
                self._ajouter(page, nouvelle, identifiant, noeud["profondeur"] + 1, noeud["chemin"] + [etape], action)
            self._ouvrir_adresses(page)

    @staticmethod
    def _meme_ecran(a: dict, b: dict) -> bool:
        """Vrai si seuls des liens ou des boutons ont changé (menu ouvert ou fermé)."""
        def contenu(d):
            return (empreinte.normaliser_url(d.get("url", "")), [t for t in d.get("titres", []) if empreinte.titre_informatif(t)],
                    [empreinte._cle_formulaire(f) for f in d.get("formulaires", [])],
                    [t.get("colonnes") for t in d.get("tableaux", [])], len(d.get("dialogues", [])))
        return contenu(a) == contenu(b)

    def _temps_ecoule(self) -> bool:
        return time.monotonic() > self._fin

    def _session_perdue(self, page) -> bool:
        """Renvoyé vers la page de connexion."""
        if not (self.options.utilisateur and self.options.mot_de_passe):
            return False
        login = empreinte.normaliser_url(self.options.login_url or "")
        ici = empreinte.normaliser_url(page.url)
        return (ici == login or "login" in ici.lower()) and page.locator("input[type=password]").filter(visible=True).count() > 0

    def _attendre(self, page, delai_s: float = 8):
        """Attend que les requêtes soient finies et que l'écran ne bouge plus.

        « networkidle » ne suffit pas : quand une application change d'écran sans
        recharger la page, il répond tout de suite et on décrivait l'écran d'avant.
        """
        fin, calme, precedent = time.monotonic() + delai_s, 0, None
        while time.monotonic() < fin and calme < 2:
            page.wait_for_timeout(200)
            try:
                etat = page.evaluate("() => location.href + '|' + document.querySelectorAll('*').length + '|' + (document.body?.innerText || '').length")
            except Exception:
                etat = None  # page en train de changer
            calme = calme + 1 if etat and etat == precedent and not self._en_cours else 0
            precedent = etat
        for texte in self.options.texte_chargement:
            try:
                page.get_by_text(texte).filter(visible=True).first.wait_for(state="hidden", timeout=10000)
            except Exception:
                self._journal(f"  « {texte} » encore affiché après 10 s")

    def _planifier(self, description: dict, graphe: Graphe, identifiant: str) -> list[dict]:
        deja = {(a["action"]["kind"], a["action"]["texte"]) for a in graphe.aretes if a["source"] == identifiant}
        candidats, vus = [], set()
        for action in description.get("actions", []):
            if action.get("desactive"):
                continue
            type_, sure, raison = classif.classifier(action)
            if not sure or type_ in ("fermeture", "exclu"):
                continue
            if action.get("kind") == "lien":  # les adresses ont leur propre file
                continue
            if identifiant != "n1" and (action["kind"], action["texte"]) in self._communes:
                continue
            if (action["kind"], action["texte"]) in deja:
                continue
            cle = (action["kind"], classif.texte_normalise(action["texte"]), action.get("href", ""))
            if cle in vus:
                continue
            vus.add(cle)
            candidats.append({**action, "type": type_, "sure": sure, "raison": raison})
        # Les plus instructifs d'abord : formulaires, onglets, sections
        ordre = ("ouverture", "onglet", "depliage", "etape", "recherche", "bouton")
        candidats.sort(key=lambda a: ordre.index(a["type"]) if a["type"] in ordre else len(ordre))
        return candidats[:self.options.actions_max]

    def _cliquer(self, page, action: dict) -> bool:
        self._requetes.clear()
        try:
            href = action.get("href") or ""
            if action.get("kind") == "lien" and href and not href.startswith("#"):
                page.goto(href, wait_until="domcontentloaded", timeout=20000)
            else:
                # Les index `data-qa-act` sont recalculés à chaque description :
                # l'écran a pu être rechargé entre la planification et le clic.
                frais = self._decrire(page)
                candidat = next(
                    (a for a in frais.get("actions", [])
                     if a.get("texte") == action.get("texte")
                     and a.get("kind") == action.get("kind")
                     and (a.get("href") or "") == href),
                    None,
                )
                if candidat is None:
                    self._journal(f"  action absente de l'écran : « {action.get('texte', '')[:40]} »")
                    return False
                locator = page.locator(f'[data-qa-act="{candidat["i"]}"]').first
                locator.scroll_into_view_if_needed(timeout=2000)
                locator.click(timeout=5000)
            self._attendre(page)
            if self.options.lenteur:
                page.wait_for_timeout(min(self.options.lenteur, 2000))
            return True
        except Exception as e:
            message = str(e).strip().splitlines()
            self._journal(f"  clic ignoré ({action.get('texte', '')[:40]}) : "
                          f"{type(e).__name__} {message[0][:160] if message else ''}")
            return False

    def _revenir(self, page, noeud: dict) -> bool:
        """Rouvre l'écran dans son état de départ : sa dernière adresse connue, puis les clics qui suivent."""
        try:
            chemin = noeud.get("chemin") or []
            debut = max((i for i, e in enumerate(chemin) if e.get("kind") == "lien" and e.get("href")), default=-1)
            self._recharger(page, chemin[debut]["href"] if debut >= 0 else self._url_racine)
            for etape in chemin[debut + 1:]:
                if not self._cliquer(page, etape):
                    return False
            return True
        except Exception as e:
            self._journal(f"  retour en erreur : {type(e).__name__}")
            return False

    def _recharger(self, page, url: str):
        """Ouvre l'adresse en repartant d'une page neuve : sinon panneaux et menus restent ouverts."""
        meme_document = page.url.split("#")[0] == url.split("#")[0] and "#" in url
        page.goto(url, wait_until="domcontentloaded", timeout=25000)
        if meme_document and self._rechargeable:
            page.reload(wait_until="domcontentloaded", timeout=25000)
        self._attendre(page)
        if self._session_perdue(page):
            if meme_document and self._rechargeable:
                self._rechargeable = False  # cette application oublie la session quand on recharge
            self._connecter(page, self._verrou)
            page.goto(url, wait_until="domcontentloaded", timeout=25000)
            self._attendre(page)

    # ------------------------------------------------------------------ outils
    def _decrire(self, page, stabiliser: bool = True) -> dict:
        """Décrit l'écran, en laissant une chance aux données de finir d'arriver.

        Un tableau encore vide juste après un clic produisait un faux écran
        « liste vide » qui doublait l'écran réel. On redemande la description
        tant que le chargement est plausible, et on garde la plus complète.
        """
        description = capture.decrire_page(page)
        if stabiliser and self._chargement_probable(description):
            for _ in range(3):
                page.wait_for_timeout(350)
                seconde = capture.decrire_page(page)
                if self._poids(seconde) > self._poids(description):
                    description = seconde
                if not self._chargement_probable(description):
                    break
        for action in description.get("actions", []):
            type_, sure, raison = classif.classifier(action)
            action.update({"type": type_, "sure": sure, "raison": raison})
        return description

    @staticmethod
    def _poids(description: dict) -> tuple[int, int, int]:
        lignes = sum(int(t.get("lignes") or 0) for t in description.get("tableaux", []))
        return (lignes, len(description.get("actions", [])), len(description.get("formulaires", [])))

    def _chargement_probable(self, description: dict) -> bool:
        if not any(not (t.get("lignes") or 0) for t in description.get("tableaux", [])):
            return False
        texte = (description.get("texte") or "").lower()
        if any(t.lower() in texte for t in self.options.texte_chargement if t):
            return True
        return not any(mot in texte for mot in ("aucun", "aucune", "vide", "no data", "pas de "))

    @staticmethod
    def _ecran_vide(description: dict) -> bool:
        """Un écran sans titre, sans action, sans formulaire et sans tableau n'apporte rien."""
        if (description.get("actions") or description.get("formulaires")
                or description.get("tableaux") or description.get("dialogues")):
            return False
        if any(empreinte.titre_informatif(t) for t in description.get("titres", [])):
            return False
        return len((description.get("texte") or "").strip()) < 40

    def _ignorer_onglet(self, nouvelle, principale):
        """Un clic a ouvert un onglet externe (paiement, aide…) : on le referme."""
        if nouvelle is principale:
            return
        try:
            url = nouvelle.url
            nouvelle.close()
            self._journal(f"Onglet externe fermé : {(url or 'about:blank')[:80]}")
        except Exception:
            pass

    def _capturer(self, page, identifiant: str, dossier: pathlib.Path):
        if not self.options.captures:
            return
        try:
            page.screenshot(path=str(dossier / "captures" / f"{identifiant}.png"), full_page=True)
        except Exception:
            pass

    def _resultat(self, graphe: Graphe, liste: list[dict], score: dict, verrou: VerrouDecouverte) -> dict:
        date = datetime.datetime.now().isoformat(timespec="seconds")
        return {
            "version": VERSION,
            "date": date,
            "url": self.options.url,
            "config": self.options.publique(),
            "carte": {
                "version": VERSION,
                "date": date,
                "url": self.options.url,
                "statistiques": graphe.statistiques(),
                **graphe.vers_json(),
            },
            "parcours": liste,
            "parcours_statistiques": minage.statistiques(liste),
            "score": score,
            "visite": {"menu": self._menu_trouve, "adresses_trouvees": len(self._vues), "adresses_ouvertes": self._ouvertes,
                       "non_ouvertes": self._non_ouvertes, "limite": self._limite},
            "verrou": verrou.resume(),
            "erreurs": self._erreurs,
            "erreurs_detail": sorted(self._erreurs_detail.values(), key=lambda e: -e["occurrences"]),
            "requetes_observees": self._requetes[-200:],
            "journal": self.journal_lignes,
        }

    def _ecrire(self, dossier: pathlib.Path, resultat: dict):
        (dossier / "carte.json").write_text(
            json.dumps(resultat["carte"], ensure_ascii=False, indent=2), encoding="utf-8")
        (dossier / "parcours.json").write_text(
            json.dumps({"version": VERSION, "date": resultat["date"], "parcours": resultat["parcours"],
                        "statistiques": resultat["parcours_statistiques"]}, ensure_ascii=False, indent=2),
            encoding="utf-8")
        (dossier / "decouverte.json").write_text(
            json.dumps({cle: resultat[cle] for cle in
                        ("version", "date", "url", "config", "score", "visite", "parcours_statistiques",
                         "erreurs", "erreurs_detail", "requetes_observees", "journal")},
                       ensure_ascii=False, indent=2), encoding="utf-8")
        (dossier / "verrou.json").write_text(
            json.dumps(resultat["verrou"], ensure_ascii=False, indent=2), encoding="utf-8")

    def _journal(self, texte: str):
        self._lignes.append(texte)
        self._callback(texte)

    @property
    def journal_lignes(self) -> list[str]:
        return list(self._lignes)
