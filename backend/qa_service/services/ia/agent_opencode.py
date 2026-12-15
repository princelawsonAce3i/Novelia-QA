"""
Agent OpenCode : « opencode run » dans le dossier de la proposition, avec le MCP Playwright
branché sur la session enregistrée et le proxy de verrou. Permissions : lire et écrire dans ce
dossier, utiliser le navigateur ; tout le reste (commandes, web, autres dossiers) est refusé.
"""
import json
import pathlib
import shutil
import subprocess
import threading

SILENCE_MAX = 10 * 60  # secondes sans aucun message de l'agent avant de l'arrêter


def args_playwright_mcp(session: pathlib.Path, proxy_url: str, dossier: pathlib.Path) -> list[str]:
    return ["-y", "@playwright/mcp@latest", "--browser", "chrome", "--isolated",
            "--storage-state", str(session), "--proxy-server", proxy_url, "--proxy-bypass", "<-loopback>",
            "--ignore-https-errors", "--viewport-size", "1440x900",
            "--output-dir", str(dossier / "captures_agent"), "--image-responses", "omit"]


def configuration(modele: str | None, session: pathlib.Path, proxy_url: str, dossier: pathlib.Path) -> dict:
    conf = {
        "$schema": "https://opencode.ai/config.json",
        "mcp": {"servers": {"playwright": {"type": "local", "codemode": False,
                                           "command": ["npx", *args_playwright_mcp(session, proxy_url, dossier)]}}},
        "permissions": [
            {"action": "*", "resource": "*", "effect": "deny"},
            {"action": "read", "resource": "*", "effect": "allow"},
            {"action": "glob", "resource": "*", "effect": "allow"},
            {"action": "grep", "resource": "*", "effect": "allow"},
            {"action": "edit", "resource": "*", "effect": "allow"},
            {"action": "playwright_*", "resource": "*", "effect": "allow"},
            # Le navigateur ne sert qu'à l'application testée : pas d'installation ni de fichiers locaux
            {"action": "playwright_browser_install", "resource": "*", "effect": "deny"},
            {"action": "playwright_browser_file_upload", "resource": "*", "effect": "deny"},
            {"action": "external_directory", "resource": "*", "effect": "deny"},
            {"action": "read", "resource": "*storage_state*", "effect": "deny"},
            {"action": "read", "resource": "*.env", "effect": "deny"},
        ],
    }
    if modele:
        conf["model"] = modele
    return conf


def lancer(mission: str, modele: str | None, session: pathlib.Path, proxy_url: str,
           dossier: pathlib.Path, journal, env: dict) -> int:
    """Lance l'agent ; chaque ligne de sortie est passée à journal(). Renvoie le code de sortie."""
    (dossier / "opencode.json").write_text(
        json.dumps(configuration(modele, session, proxy_url, dossier), indent=2), encoding="utf-8")
    (dossier / "mission.md").write_text(mission, encoding="utf-8")
    exe = shutil.which("opencode") or shutil.which("opencode.cmd")
    if not exe:
        raise RuntimeError("OpenCode n'est pas installé (npm install -g opencode-ai)")
    commande = [exe, "run", "--standalone", "--archived", "--title", f"Novelia QA {dossier.name}",
                "--format", "json", "--file", str(dossier / "mission.md"),
                "Lis mission.md (joint) et accomplis la mission décrite."]
    if modele:
        commande[2:2] = ["--model", modele]
    return _suivre(commande, dossier, env, journal)


def _suivre(commande: list[str], dossier: pathlib.Path, env: dict, journal) -> int:
    env = {**env, "PWD": str(dossier)}  # OpenCode s'y fie plus qu'au dossier réel
    # Entrée fermée : sinon OpenCode attend une saisie au clavier et ne démarre jamais
    proc = subprocess.Popen(commande, cwd=dossier, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")

    def arreter():
        journal(f"L'agent ne donne plus de nouvelles depuis {SILENCE_MAX // 60} minutes : arrêt.")
        # /T : OpenCode lance d'autres programmes (navigateur), à fermer avec lui
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)

    minuteur = None
    try:
        while True:
            minuteur = threading.Timer(SILENCE_MAX, arreter)
            minuteur.daemon = True
            minuteur.start()
            ligne = proc.stdout.readline()
            minuteur.cancel()
            if not ligne:
                return proc.wait()
            journal(_lisible(ligne.rstrip()))
    finally:
        minuteur.cancel()


def _lisible(ligne: str) -> str:
    """Résume un événement JSON d'OpenCode en une ligne lisible pour le journal."""
    try:
        ev = json.loads(ligne)
    except ValueError:
        return ligne
    if ev.get("type") == "error":
        erreur = ev.get("error") or {}
        detail = (erreur.get("data") or {}).get("message") or erreur.get("message") or json.dumps(erreur, ensure_ascii=False)
        return f"ERREUR de l'agent : {detail[:600]}"
    part = ev.get("part") or {}
    if part.get("type") == "text" and part.get("text"):
        return part["text"].strip()
    if part.get("type") == "tool":
        etat = part.get("state") or {}
        entree = json.dumps(etat.get("input") or {}, ensure_ascii=False)[:160]
        return f"  → {part.get('tool')} {entree} [{etat.get('status', '')}]"
    return f"  ({ev.get('type', '?')})"
