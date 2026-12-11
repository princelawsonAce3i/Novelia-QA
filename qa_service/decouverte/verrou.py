"""
Verrou lecture seule du moteur de découverte.

Mêmes règles que `conftest.VerrouLectureSeule` et que le proxy du mode IA :
toute écriture est bloquée avant de partir, sauf pendant la connexion et sauf
les POST de lecture explicitement déclarés dans le profil.
"""
from __future__ import annotations

import time

METHODES_ECRITURE = {"POST", "PUT", "PATCH", "DELETE"}


class VerrouDecouverte:
    def __init__(self, post_lecture: list[str] | None = None,
                 ecritures_interdites: list[str] | None = None, actif: bool = True):
        self.post_lecture = post_lecture or []
        self.ecritures_interdites = ecritures_interdites or []
        self.actif = actif
        self.connexion_en_cours = False
        self.bloquees: list[dict] = []
        self.autorisees: list[dict] = []
        self.effectuees: list[dict] = []

    def installer(self, contexte):
        contexte.route("**/*", self.intercepter)

    def intercepter(self, route, request):
        if request.method not in METHODES_ECRITURE:
            return route.continue_()

        evenement = {"methode": request.method, "url": request.url, "heure": time.strftime("%H:%M:%S")}
        if any(p in request.url for p in self.ecritures_interdites):
            self.bloquees.append({**evenement, "raison": "écriture interdite"})
            return route.abort("blockedbyclient")
        if self.connexion_en_cours:
            self.autorisees.append({**evenement, "raison": "connexion"})
            return route.continue_()
        if request.method == "POST" and any(p in request.url for p in self.post_lecture):
            self.autorisees.append({**evenement, "raison": "POST de lecture déclaré"})
            return route.continue_()
        if not self.actif:
            self.effectuees.append({**evenement, "raison": "verrou levé"})
            return route.continue_()
        self.bloquees.append({**evenement, "raison": "verrou lecture seule"})
        return route.abort("blockedbyclient")

    def resume(self) -> dict:
        return {
            "verrou_actif": self.actif,
            "bloquees": self.bloquees,
            "autorisees": self.autorisees,
            "effectuees": self.effectuees,
        }
