"""
Module mitmproxy : le verrou de Novelia QA pour le navigateur piloté par l'agent IA.

L'agent pilote Chrome via Playwright MCP, sans passer par nos fixtures : ce proxy applique
les mêmes règles que conftest.VerrouLectureSeule.
  - écritures interdites (morceaux d'URL)      -> toujours bloquées
  - POST de lecture déclarés                   -> autorisés
  - verrou actif                               -> toute autre écriture bloquée (403)
  - verrou levé (environnement de test)        -> écriture autorisée mais notée
Chaque écriture est notée dans le fichier qa_journal (JSON).

Lancement : mitmdump -s proxy_verrou.py --set qa_verrou=true --set qa_journal=proxy.json ...
"""
import json
import pathlib
import threading
import time

from mitmproxy import ctx, http

METHODES_ECRITURE = {"POST", "PUT", "PATCH", "DELETE"}


def _liste(texte: str) -> list[str]:
    return [t.strip() for t in (texte or "").split(",") if t.strip()]


class VerrouProxy:
    def __init__(self):
        self.evenements: list[dict] = []
        self.verrou_ecriture = threading.Lock()

    def load(self, loader):
        loader.add_option("qa_verrou", bool, True, "Bloquer les écritures")
        loader.add_option("qa_post_lecture", str, "", "POST de lecture autorisés (morceaux d'URL, virgules)")
        loader.add_option("qa_interdites", str, "", "Écritures toujours bloquées (morceaux d'URL, virgules)")
        loader.add_option("qa_journal", str, "", "Fichier JSON où noter les écritures")

    def _noter(self, flow: http.HTTPFlow, decision: str, raison: str):
        self.evenements.append({"heure": time.strftime("%H:%M:%S"), "methode": flow.request.method,
                                "url": flow.request.pretty_url, "decision": decision, "raison": raison})
        if ctx.options.qa_journal:
            with self.verrou_ecriture:
                pathlib.Path(ctx.options.qa_journal).write_text(
                    json.dumps({"verrou": ctx.options.qa_verrou, "requetes": self.evenements},
                               ensure_ascii=False, indent=2), encoding="utf-8")

    def _bloquer(self, flow: http.HTTPFlow, raison: str):
        flow.response = http.Response.make(
            403, json.dumps({"erreur": "Bloqué par Novelia QA", "raison": raison}, ensure_ascii=False).encode(),
            {"Content-Type": "application/json; charset=utf-8", "X-QA-Auto": "bloque"})
        self._noter(flow, "bloquée", raison)

    def request(self, flow: http.HTTPFlow):
        req = flow.request
        if req.method not in METHODES_ECRITURE:
            return
        url = req.pretty_url
        if any(p in url for p in _liste(ctx.options.qa_interdites)):
            return self._bloquer(flow, "écriture interdite")
        if req.method == "POST" and any(p in url for p in _liste(ctx.options.qa_post_lecture)):
            return self._noter(flow, "autorisée", "POST de lecture déclaré")
        if ctx.options.qa_verrou:
            return self._bloquer(flow, "verrou lecture seule")
        self._noter(flow, "effectuée", "verrou levé (environnement de test)")


addons = [VerrouProxy()]
