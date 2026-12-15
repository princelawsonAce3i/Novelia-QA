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
            capture.attendre_stable(page, 3000, list(self.options.texte_chargement))

    def _connecter(self, page, verrou: VerrouDecouverte):
        url = self.options.login_url or self.options.url
        self._journal(f"Connexion sur {url}")
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        capture.attendre_stable(page, 3000, list(self.options.texte_chargement))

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
        capture.attendre_stable(page, 4000, list(self.options.texte_chargement))
        self._journal(f"Connecté : {page.url}")

    # -------------------------------------------------------------- exploration
    def _explorer(self, page, verrou: VerrouDecouverte, dossier: pathlib.Path):
        graphe = Graphe()
        racine, _ = graphe.obtenir_ou_ajouter(self._decrire(page), 0, [])
        self._capturer(page, racine, dossier)
        file = deque([(racine, 0)])
        aretes_max = self.options.pages_max * max(1, self.options.actions_max)

        while file and len(graphe) < self.options.pages_max and len(graphe.aretes) < aretes_max:
            identifiant, profondeur = file.popleft()
            noeud = graphe.noeuds[identifiant]
            if not self._revenir(page, noeud):
                self._journal(f"[{identifiant}] retour impossible, écran ignoré")
                continue
            self._journal(f"[{identifiant}] {noeud['titre']} — {len(noeud['actions'])} action(s)")

            description = self._decrire(page)
            for action in self._planifier(description, graphe, identifiant):
                if len(graphe.aretes) >= aretes_max:
                    break
                if not self._cliquer(page, action):
                    continue
                nouvelle = self._decrire(page)
                if self._ecran_vide(nouvelle):
                    self._journal(f"  écran vide ignoré (via {action['texte'][:40] or action['kind']})")
                    self._revenir(page, noeud)
                    continue
                etape = {"texte": action["texte"], "kind": action["kind"],
                         "href": action.get("href", ""), "type": action["type"]}
                cible, nouveau = graphe.obtenir_ou_ajouter(nouvelle, profondeur + 1,
                                                           noeud["chemin"] + [etape])
                graphe.ajouter_arete(identifiant, cible, action, list(self._requetes[-5:]))
                if nouveau:
                    self._capturer(page, cible, dossier)
                    self._journal(f"  → {cible} {graphe.noeuds[cible]['titre']} "
                                  f"(via {action['texte'][:40] or action['kind']})")
                    if profondeur + 1 <= self.options.profondeur_max and len(graphe) < self.options.pages_max:
                        file.append((cible, profondeur + 1))
                self._revenir(page, noeud)

        liste = minage.extraire(graphe)
        self._journal(f"Parcours candidats : {len(liste)}")
        return graphe, liste

    def _planifier(self, description: dict, graphe: Graphe, identifiant: str) -> list[dict]:
        deja = {(a["action"]["kind"], a["action"]["texte"]) for a in graphe.aretes if a["source"] == identifiant}
        candidats, vus = [], set()
        for action in description.get("actions", []):
            if action.get("desactive"):
                continue
            type_, sure, raison = classif.classifier(action)
            if not sure or type_ in ("fermeture", "exclu"):
                continue
            if action.get("kind") == "lien" and not classif.est_interne(action.get("href", ""), self._origine):
                continue
            if (action["kind"], action["texte"]) in deja:
                continue
            cle = (action["kind"], classif.texte_normalise(action["texte"]), action.get("href", ""))
            if cle in vus:
                continue
            vus.add(cle)
            candidats.append({**action, "type": type_, "sure": sure, "raison": raison})
            if len(candidats) >= self.options.actions_max:
                break
        return candidats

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
            capture.attendre_stable(page, 1500, list(self.options.texte_chargement))
            if self.options.lenteur:
                page.wait_for_timeout(min(self.options.lenteur, 2000))
            return True
        except Exception as e:
            message = str(e).strip().splitlines()
            self._journal(f"  clic ignoré ({action.get('texte', '')[:40]}) : "
                          f"{type(e).__name__} {message[0][:160] if message else ''}")
            return False

    def _revenir(self, page, noeud: dict) -> bool:
        """Rejoue le chemin d'actions menant à cet écran depuis la racine.

        On ne peut pas se contenter d'ouvrir l'URL : beaucoup d'écrans utiles
        (panneaux, formulaires dépliés, onglets) n'ont pas d'URL propre.
        """
        try:
            if not noeud.get("chemin"):
                if empreinte.normaliser_url(page.url) != empreinte.normaliser_url(noeud["url"]):
                    page.goto(noeud["url"], wait_until="domcontentloaded", timeout=20000)
                    capture.attendre_stable(page, 1500, list(self.options.texte_chargement))
                return True
            page.goto(self._url_racine, wait_until="domcontentloaded", timeout=25000)
            capture.attendre_stable(page, 2000, list(self.options.texte_chargement))
            for etape in noeud["chemin"]:
                description = self._decrire(page)
                candidat = next((a for a in description.get("actions", [])
                                 if a.get("texte") == etape["texte"] and a.get("kind") == etape["kind"]),
                                None)
                if candidat is None:
                    self._journal(f"  retour : action introuvable « {etape['texte'][:40]} »")
                    return False
                if not self._cliquer(page, {**candidat, "type": etape.get("type", "")}):
                    return False
            return True
        except Exception:
            return False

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
                        ("version", "date", "url", "config", "score", "parcours_statistiques",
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
