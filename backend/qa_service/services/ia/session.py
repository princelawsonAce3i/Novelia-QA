"""
Préparation d'une génération IA :
  - session ouverte par NOTRE script (le mot de passe ne quitte jamais Novelia QA) ;
  - proxy mitmproxy qui applique le verrou au navigateur de l'agent.
"""
import pathlib
import socket
import subprocess
import sys
import time

from qa_service.config import AUTOMATION
from qa_service.services import executions

ICI = pathlib.Path(__file__).parent
MITMDUMP = pathlib.Path(sys.executable).parent / "mitmdump.exe"
ATTENTE_PROXY = 90  # secondes : 2 s d'habitude, bien plus au premier démarrage (analyse antivirus)


def enregistrer_session(profil: dict, mot_de_passe: str, dossier: pathlib.Path) -> pathlib.Path:
    """Se connecte avec le compte du profil et enregistre la session (cookies + stockage local)."""
    dossier.mkdir(parents=True, exist_ok=True)
    sortie = dossier / "storage_state.json"
    env = executions._environnement(profil, mot_de_passe, dossier)
    env["QA_SESSION_SORTIE"] = str(sortie)
    res = subprocess.run(
        [sys.executable, "-m", "pytest", "helpers/session_ia.py", "-p", "no:cacheprovider",
         "--color=no", "-q", "--slowmo", "0", "--html", str(dossier / "session.html")],
        cwd=AUTOMATION, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0 or not sortie.exists():
        texte = (res.stdout + res.stderr).replace(mot_de_passe, "••••") if len(mot_de_passe) >= 4 else res.stdout
        raise RuntimeError("Connexion impossible pour préparer la session de l'agent :\n" + texte[-2000:])
    return sortie


def supprimer_session(chemin: pathlib.Path):
    try:
        chemin.unlink(missing_ok=True)
    except OSError:
        pass


def _port_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ProxyVerrou:
    """Lance mitmdump avec le module proxy_verrou ; à utiliser avec « with ». Réessaie une fois."""

    def __init__(self, profil: dict, dossier: pathlib.Path, journal=print):
        self.profil, self.dossier, self.noter = profil, dossier, journal
        self.port = 0
        self.journal = dossier / "proxy.json"
        self.process = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def _commande(self) -> list[str]:
        verrou = not (not self.profil.get("verrou", 1) and self.profil.get("environnement_test"))
        return [
            str(MITMDUMP), "-q", "-s", str(ICI / "proxy_verrou.py"),
            "--listen-host", "127.0.0.1", "--listen-port", str(self.port),
            "--set", "ssl_insecure=true",
            "--set", f"qa_verrou={'true' if verrou else 'false'}",
            "--set", f"qa_post_lecture={self.profil.get('post_lecture') or ''}",
            "--set", f"qa_interdites={self.profil.get('ecritures_interdites') or ''}",
            "--set", f"qa_journal={self.journal}",
        ]

    def _demarrer(self) -> str:
        """Renvoie "" quand le proxy répond, sinon la raison de l'échec."""
        self.port = _port_libre()
        with open(self.dossier / "proxy.log", "a", encoding="utf-8") as sortie:
            self.process = subprocess.Popen(self._commande(), stdout=sortie, stderr=subprocess.STDOUT)
        limite = time.monotonic() + ATTENTE_PROXY
        while time.monotonic() < limite:
            if self.process.poll() is not None:
                return f"il s'est arrêté (code {self.process.returncode}, voir proxy.log)"
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=0.5):
                    return ""
            except OSError:
                time.sleep(0.2)
        return f"il ne répond pas après {ATTENTE_PROXY} secondes"

    def __enter__(self):
        for essai in (1, 2):
            raison = self._demarrer()
            if not raison:
                return self
            self.__exit__()
            if essai == 1:
                self.noter(f"Le proxy de verrou n'a pas démarré : {raison}. Nouvel essai…")
        # Sans verrou, l'agent ne doit jamais ouvrir le site
        raise RuntimeError(f"Le proxy de verrou n'a pas démarré : {raison}. L'agent n'a pas été lancé.")

    def __exit__(self, *exc):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(10)
            except subprocess.TimeoutExpired:
                self.process.kill()
