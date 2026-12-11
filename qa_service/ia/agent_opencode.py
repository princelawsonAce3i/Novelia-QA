"""
Agent OpenCode : « opencode run » dans le dossier de la proposition, avec le MCP Playwright
branché sur la session enregistrée et le proxy de verrou. Permissions : lire et écrire dans ce
dossier, utiliser le navigateur ; tout le reste (commandes, web, autres dossiers) est refusé.
"""
import json
import pathlib
import shutil
import subprocess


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
    commande = [exe, "run", "--standalone", "--archived", "--title", f"QA Auto {dossier.name}",
                "--format", "json", "--file", "mission.md",
                "Lis mission.md (joint) et accomplis la mission décrite."]
    if modele:
        commande[2:2] = ["--model", modele]
    proc = subprocess.Popen(commande, cwd=dossier, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace")
    for ligne in proc.stdout:
        journal(_lisible(ligne.rstrip()))
    return proc.wait()


def _lisible(ligne: str) -> str:
    """Résume un événement JSON d'OpenCode en une ligne lisible pour le journal."""
    try:
        ev = json.loads(ligne)
    except ValueError:
        return ligne
    part = ev.get("part") or {}
    if part.get("type") == "text" and part.get("text"):
        return part["text"].strip()
    if part.get("type") == "tool":
        etat = part.get("state") or {}
        entree = json.dumps(etat.get("input") or {}, ensure_ascii=False)[:160]
        return f"  → {part.get('tool')} {entree} [{etat.get('status', '')}]"
    return f"  ({ev.get('type', '?')})"
