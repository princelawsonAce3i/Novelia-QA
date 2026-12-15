"""
Service Novelia QA : API + page web pour lancer les tests lecture seule sur une application.
À lancer UNIQUEMENT sur 127.0.0.1 (voir lancer_serveur.ps1).
"""
import pathlib
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from .config import PAGE
from .models import profils
from .routes import cahier as routes_cahier
from .routes import executions as routes_executions
from .routes import parametres as routes_parametres
from .routes import profils as routes_profils
from .routes import propositions as routes_propositions
from .services import executions


@asynccontextmanager
async def cycle_de_vie(app: FastAPI):
    profils.initialiser()
    executions.demarrer()
    yield


class FichiersPage(StaticFiles):
    """Page Next.js déjà construite. Le navigateur revérifie tout, sauf les fichiers au nom unique (_next/static)."""

    def lookup_path(self, path):
        # Sous Windows, Next.js range « __next.x.__PAGE__.txt » dans un dossier « __next.x »
        if path.endswith(".__PAGE__.txt") and "__next." in path:
            trouve = super().lookup_path(path.removesuffix(".__PAGE__.txt") + "/__PAGE__.txt")
            if trouve[1]:
                return trouve
        return super().lookup_path(path)

    def file_response(self, full_path, *args, **kwargs):
        reponse = super().file_response(full_path, *args, **kwargs)
        definitif = "static" in pathlib.Path(full_path).parts
        reponse.headers["Cache-Control"] = "public, max-age=31536000, immutable" if definitif else "no-cache"
        return reponse


app = FastAPI(title="Novelia QA", lifespan=cycle_de_vie)
profils.DOSSIER_RUNS.mkdir(parents=True, exist_ok=True)
app.mount("/rapports", StaticFiles(directory=profils.DOSSIER_RUNS), name="rapports")
for routes in (routes_profils, routes_cahier, routes_parametres, routes_executions, routes_propositions):
    app.include_router(routes.router)


# En dernier : la page répond à toutes les adresses que l'API n'a pas prises
if (PAGE / "index.html").exists():
    app.mount("/", FichiersPage(directory=PAGE, html=True), name="page")
else:
    @app.get("/")
    def page_absente():
        return HTMLResponse("<h1>Novelia QA</h1><p>La page n'est pas construite. Lance <code>lancer_serveur.ps1</code>.</p>", 503)
