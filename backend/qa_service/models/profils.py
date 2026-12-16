"""
Stockage SQLite des profils et des exécutions.
Les secrets passent par le coffre (`coffre.py`) : DPAPI aujourd'hui, autre
implémentation demain. Ils ne sont jamais renvoyés par l'API.

Les tables portent un `tenant_id` (valeur 1 tant qu'il n'y a qu'un client) :
la séparation multi-tenant est prévue dès le schéma.
"""
import json
import os
import pathlib
import sqlite3
import threading

from ..utils import coffre

DOSSIER_DONNEES = pathlib.Path(os.getenv("QA_DONNEES") or (pathlib.Path.home() / "qa-runs"))
DOSSIER_RUNS = DOSSIER_DONNEES / "runs"
BASE = DOSSIER_DONNEES / "qa.db"

CHAMPS_PROFIL = [
    "nom", "url", "login_url", "utilisateur", "sel_user", "sel_pass", "sel_submit",
    "post_lecture", "texte_chargement", "erreurs_connues", "pack", "lenteur",
    "verrou", "environnement_test", "ecritures_interdites", "mode", "agent_ia", "modele_ia",
    "regles_metier",
]

# Colonnes ajoutées après la première version (migration douce des bases existantes)
_MIGRATIONS = [
    ("profils", "verrou", "INTEGER DEFAULT 1"),
    ("profils", "environnement_test", "INTEGER DEFAULT 0"),
    ("profils", "ecritures_interdites", "TEXT DEFAULT ''"),
    ("profils", "mode", "TEXT DEFAULT 'auto'"),
    ("profils", "agent_ia", "TEXT DEFAULT 'opencode'"),
    ("profils", "modele_ia", "TEXT DEFAULT ''"),
    ("profils", "regles_metier", "TEXT DEFAULT ''"),
    ("executions", "type", "TEXT DEFAULT 'tests'"),
    ("executions", "proposition_id", "INTEGER"),
    ("executions", "recommandation", "TEXT DEFAULT ''"),
    # Multi-tenant : une seule valeur (1) aujourd'hui, mais la colonne existe partout.
    ("profils", "tenant_id", "INTEGER DEFAULT 1"),
    ("executions", "tenant_id", "INTEGER DEFAULT 1"),
    ("propositions", "tenant_id", "INTEGER DEFAULT 1"),
]

_verrou = threading.Lock()


def _connexion() -> sqlite3.Connection:
    con = sqlite3.connect(BASE, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


def initialiser():
    DOSSIER_RUNS.mkdir(parents=True, exist_ok=True)
    with _verrou, _connexion() as con:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS profils (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nom TEXT NOT NULL, url TEXT NOT NULL, login_url TEXT DEFAULT '',
                utilisateur TEXT DEFAULT '', mot_de_passe BLOB,
                sel_user TEXT DEFAULT '', sel_pass TEXT DEFAULT '', sel_submit TEXT DEFAULT '',
                post_lecture TEXT DEFAULT '', texte_chargement TEXT DEFAULT '',
                erreurs_connues TEXT DEFAULT '', pack TEXT DEFAULT 'generique',
                lenteur INTEGER DEFAULT 300
            );
            CREATE TABLE IF NOT EXISTS executions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profil_id INTEGER, profil_nom TEXT, statut TEXT,
                debut TEXT, fin TEXT,
                reussis INTEGER DEFAULT 0, echecs INTEGER DEFAULT 0, ignores INTEGER DEFAULT 0,
                details TEXT DEFAULT '[]'
            );
            CREATE TABLE IF NOT EXISTS parametres (cle TEXT PRIMARY KEY, valeur BLOB);
            CREATE TABLE IF NOT EXISTS propositions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profil_id INTEGER, profil_nom TEXT, agent TEXT, statut TEXT,
                creation TEXT, raison TEXT DEFAULT '', execution_id INTEGER
            );
            CREATE TABLE IF NOT EXISTS cahiers (
                profil_id INTEGER PRIMARY KEY, donnees TEXT DEFAULT '', cas TEXT DEFAULT '[]'
            );
            """
        )
        for table, colonne, definition in _MIGRATIONS:
            existantes = {l["name"] for l in con.execute(f"PRAGMA table_info({table})")}
            if colonne not in existantes:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {colonne} {definition}")
        # Exécutions interrompues par un arrêt du service
        con.execute("UPDATE executions SET statut='interrompu' WHERE statut IN ('en_attente', 'en_cours')")
        con.execute("UPDATE propositions SET statut='echec' WHERE statut='en_cours'")


# ---------------------------------------------------------------------------
# Chiffrement
# ---------------------------------------------------------------------------
def chiffrer(texte: str) -> bytes:
    return coffre.proteger(texte)


def dechiffrer(donnees: bytes) -> str:
    return coffre.deproteger(donnees)


# ---------------------------------------------------------------------------
# Profils
# ---------------------------------------------------------------------------
def _public(ligne: sqlite3.Row) -> dict:
    d = {k: ligne[k] for k in ligne.keys() if k != "mot_de_passe"}
    d["mot_de_passe"] = "••••" if ligne["mot_de_passe"] else ""
    return d


def lister() -> list[dict]:
    with _verrou, _connexion() as con:
        return [_public(l) for l in con.execute("SELECT * FROM profils ORDER BY nom")]


def lire(profil_id: int) -> dict | None:
    with _verrou, _connexion() as con:
        l = con.execute("SELECT * FROM profils WHERE id=?", (profil_id,)).fetchone()
    return _public(l) if l else None


def mot_de_passe(profil_id: int) -> str:
    with _verrou, _connexion() as con:
        l = con.execute("SELECT mot_de_passe FROM profils WHERE id=?", (profil_id,)).fetchone()
    return dechiffrer(l["mot_de_passe"]) if l and l["mot_de_passe"] else ""


def creer(donnees: dict, mdp: str) -> int:
    valeurs = [donnees.get(c) for c in CHAMPS_PROFIL]
    with _verrou, _connexion() as con:
        cur = con.execute(
            f"INSERT INTO profils ({', '.join(CHAMPS_PROFIL)}, mot_de_passe) "
            f"VALUES ({', '.join('?' * len(CHAMPS_PROFIL))}, ?)",
            valeurs + [chiffrer(mdp) if mdp else None],
        )
        return cur.lastrowid


def modifier(profil_id: int, donnees: dict, mdp: str | None) -> bool:
    """mdp vide ou None : le mot de passe enregistré est conservé."""
    champs = list(CHAMPS_PROFIL)
    valeurs = [donnees.get(c) for c in champs]
    if mdp:
        champs.append("mot_de_passe")
        valeurs.append(chiffrer(mdp))
    with _verrou, _connexion() as con:
        cur = con.execute(
            f"UPDATE profils SET {', '.join(f'{c}=?' for c in champs)} WHERE id=?", valeurs + [profil_id]
        )
        return cur.rowcount > 0


def supprimer(profil_id: int) -> bool:
    with _verrou, _connexion() as con:
        con.execute("DELETE FROM cahiers WHERE profil_id=?", (profil_id,))
        return con.execute("DELETE FROM profils WHERE id=?", (profil_id,)).rowcount > 0


# ---------------------------------------------------------------------------
# Cahier de test : un par application. cas = [{numero, scenario, attendu}]
# ---------------------------------------------------------------------------
def lire_cahier(profil_id: int) -> dict:
    with _verrou, _connexion() as con:
        l = con.execute("SELECT donnees, cas FROM cahiers WHERE profil_id=?", (profil_id,)).fetchone()
    return {"donnees": l["donnees"], "cas": json.loads(l["cas"])} if l else {"donnees": "", "cas": []}


def enregistrer_cahier(profil_id: int, donnees: str, cas: list[dict]):
    with _verrou, _connexion() as con:
        con.execute("INSERT OR REPLACE INTO cahiers (profil_id, donnees, cas) VALUES (?, ?, ?)",
                    (profil_id, donnees, json.dumps(cas, ensure_ascii=False)))


# ---------------------------------------------------------------------------
# Exécutions
# ---------------------------------------------------------------------------
def creer_execution(profil_id: int, profil_nom: str, debut: str) -> int:
    with _verrou, _connexion() as con:
        cur = con.execute(
            "INSERT INTO executions (profil_id, profil_nom, statut, debut) VALUES (?, ?, 'en_attente', ?)",
            (profil_id, profil_nom, debut),
        )
        return cur.lastrowid


def maj_execution(execution_id: int, **champs):
    with _verrou, _connexion() as con:
        con.execute(
            f"UPDATE executions SET {', '.join(f'{c}=?' for c in champs)} WHERE id=?",
            list(champs.values()) + [execution_id],
        )


def lire_execution(execution_id: int) -> dict | None:
    with _verrou, _connexion() as con:
        l = con.execute("SELECT * FROM executions WHERE id=?", (execution_id,)).fetchone()
    return dict(l) if l else None


def lister_executions(limite: int = 50) -> list[dict]:
    with _verrou, _connexion() as con:
        return [dict(l) for l in con.execute("SELECT * FROM executions ORDER BY id DESC LIMIT ?", (limite,))]


# ---------------------------------------------------------------------------
# Secrets (clés d'API) chiffrés DPAPI, jamais renvoyés par l'API
# ---------------------------------------------------------------------------
SECRETS_CONNUS = ["OPENCODE_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"]


def case_du_secret(cle: str, valeur: str) -> str:
    """Une clé OpenCode (oc_…) collée dans une autre case va quand même à OpenCode."""
    return "OPENCODE_API_KEY" if valeur.strip().startswith("oc_") else cle


def definir_secret(cle: str, valeur: str):
    with _verrou, _connexion() as con:
        if valeur:
            con.execute("INSERT OR REPLACE INTO parametres (cle, valeur) VALUES (?, ?)", (cle, chiffrer(valeur)))
        else:
            con.execute("DELETE FROM parametres WHERE cle=?", (cle,))


def lire_secret(cle: str) -> str:
    with _verrou, _connexion() as con:
        l = con.execute("SELECT valeur FROM parametres WHERE cle=?", (cle,)).fetchone()
    return dechiffrer(l["valeur"]) if l else ""


def etat_secrets() -> dict:
    with _verrou, _connexion() as con:
        presents = {l["cle"] for l in con.execute("SELECT cle FROM parametres")}
    return {c: c in presents for c in SECRETS_CONNUS}


# ---------------------------------------------------------------------------
# Propositions de tests écrites par l'IA (statut : en_cours, a_valider, acceptee, rejetee, erreur)
# ---------------------------------------------------------------------------
def creer_proposition(profil_id: int, profil_nom: str, agent: str, creation: str, raison: str,
                      execution_id: int) -> int:
    with _verrou, _connexion() as con:
        return con.execute(
            "INSERT INTO propositions (profil_id, profil_nom, agent, statut, creation, raison, execution_id) "
            "VALUES (?, ?, ?, 'en_cours', ?, ?, ?)", (profil_id, profil_nom, agent, creation, raison, execution_id),
        ).lastrowid


def maj_proposition(proposition_id: int, **champs):
    with _verrou, _connexion() as con:
        con.execute(f"UPDATE propositions SET {', '.join(f'{c}=?' for c in champs)} WHERE id=?",
                    list(champs.values()) + [proposition_id])


def lire_proposition(proposition_id: int) -> dict | None:
    with _verrou, _connexion() as con:
        l = con.execute("SELECT * FROM propositions WHERE id=?", (proposition_id,)).fetchone()
    return dict(l) if l else None


def lister_propositions(limite: int = 50) -> list[dict]:
    with _verrou, _connexion() as con:
        return [dict(l) for l in con.execute("SELECT * FROM propositions ORDER BY id DESC LIMIT ?", (limite,))]
