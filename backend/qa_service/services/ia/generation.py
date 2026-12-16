"""
Génération IA d'une proposition de tests (exécutée dans la file, une à la fois) :
  1. notre script ouvre la session (l'agent ne voit jamais le mot de passe) ;
  2. le proxy de verrou démarre ;
  3. l'agent (OpenCode ou Claude) explore et écrit plan.md + test_*.py dans le dossier de proposition ;
  4. la session est supprimée, la proposition passe « à valider ».
"""
import json
import os
import pathlib
import shutil

from qa_service.config import AUTOMATION
from qa_service.models import profils
from qa_service.services import cahier

DOSSIER_PROPOSITIONS = AUTOMATION / "tests" / "propositions"


def dossier_proposition(proposition_id: int) -> pathlib.Path:
    return DOSSIER_PROPOSITIONS / f"prop_{proposition_id}"


def dernier_run_regles(profil_id: int) -> pathlib.Path | None:
    """Dernière exécution « tests » du profil qui a produit l'exploration (contexte pour l'agent)."""
    for e in profils.lister_executions(200):
        if e["profil_id"] == profil_id and (e.get("type") or "tests") == "tests":
            d = profils.DOSSIER_RUNS / str(e["id"])
            if (d / "exploration.json").exists() or (d / "formulaires.json").exists():
                return d
    return None


def verrou_actif(profil: dict) -> bool:
    return not (not profil.get("verrou", 1) and profil.get("environnement_test"))


def _env_agent() -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("QA_", "NOVELIA_"))}
    for cle in profils.SECRETS_CONNUS:
        valeur = profils.lire_secret(cle)
        if valeur:
            env[cle] = valeur
    return env


LONGUEUR_MAX = 240  # marge sous la limite Windows de 260 caractères


def raccourcir_noms(dossier: pathlib.Path, journal=print):
    """Renomme les tests dont le chemin complet est trop long pour Windows (préfixe \\\\?\\)."""
    long = "\\\\?\\" + str(dossier.resolve())
    for nom in os.listdir(long):
        if not (nom.startswith("test_") and nom.endswith(".py")) or len(str(dossier / nom)) <= LONGUEUR_MAX:
            continue
        base, ext = os.path.splitext(nom)
        place = max(8, LONGUEUR_MAX - len(str(dossier)) - len(ext) - 1)
        nouveau, n = base[:place] + ext, 2
        while nouveau != nom and os.path.exists(os.path.join(long, nouveau)):
            nouveau, n = f"{base[:place - 2]}_{n}{ext}", n + 1
        os.rename(os.path.join(long, nom), os.path.join(long, nouveau))
        journal(f"Nom raccourci (limite Windows) : {nom} → {nouveau}")


CAS_PAR_LOT = 8  # au-delà, l'agent bâcle les derniers cas


def _ecrire_cas(cas: list[dict], donnees: str, dossier: pathlib.Path, journal, lancer_agent) -> int:
    """Fait écrire les cas par petits lots, puis note pour chacun pourquoi il n'a pas de test. Renvoie le dernier code."""
    raisons, plans, code = {}, [], 0
    lots = [cas[i:i + CAS_PAR_LOT] for i in range(0, len(cas), CAS_PAR_LOT)]

    def ecrit(c) -> bool:
        return (dossier / cahier.nom_fichier(c["numero"])).exists()

    for n, lot in enumerate(lots, 1):
        journal(f"Cahier de test, lot {n} sur {len(lots)} : {', '.join(c['numero'] for c in lot)}")
        code = lancer_agent(lot, donnees)
        liste = dossier / "non_testables.json"
        try:
            lues = json.loads(liste.read_text(encoding="utf-8-sig"))
            raisons.update({cahier.cle(str(k)): str(v)[:300] for k, v in lues.items()})
        except (OSError, ValueError, AttributeError):
            pass
        liste.unlink(missing_ok=True)
        plan = dossier / "plan.md"
        if plan.exists():
            plans.append(plan.read_text(encoding="utf-8", errors="replace"))
            plan.unlink()
        faits = sum(ecrit(c) for c in lot)
        journal(f"Lot {n} : {faits} test(s) écrit(s) sur {len(lot)} cas")
        if code and not faits:  # crédit épuisé, modèle indisponible… : les lots suivants échoueraient aussi
            journal("L'agent s'est arrêté sans rien écrire : les lots suivants ne sont pas lancés.")
            break
    if plans:
        (dossier / "plan.md").write_text("\n\n".join(plans), encoding="utf-8")
    for c in cas:
        if not ecrit(c):
            c["raison"] = raisons.get(cahier.cle(c["numero"])) or "L'IA n'a pas écrit de test pour ce cas."
    cahier.ecrire_json(dossier, cas)
    return code


# Modèle par défaut avec une clé OpenCode (abonnement Go) ; le profil peut en choisir un autre
MODELE_OPENCODE = "opencode-go/glm-5.4"


def modele_ia(profil: dict) -> str | None:
    if profil.get("modele_ia"):
        return profil["modele_ia"]
    if (profil.get("agent_ia") or "opencode") == "opencode" and profils.lire_secret("OPENCODE_API_KEY"):
        return MODELE_OPENCODE
    return None


def executer(execution: dict, profil: dict, journal, dossier_run: pathlib.Path) -> int:
    from . import agent_claude, agent_opencode, mission
    from .session import ProxyVerrou, enregistrer_session, supprimer_session

    prop_id = execution["proposition_id"]
    dossier = dossier_proposition(prop_id)
    dossier.mkdir(parents=True, exist_ok=True)
    mdp = profils.mot_de_passe(profil["id"])
    agent = profil.get("agent_ia") or "opencode"
    journal(f"Génération IA (proposition #{prop_id}) avec {agent} ({modele_ia(profil) or 'modèle par défaut'}) — verrou "
            f"{'actif' if verrou_actif(profil) else 'levé (environnement de test)'}")

    session = None
    try:
        journal("Ouverture de la session par Novelia QA (le mot de passe n'est pas transmis à l'agent)…")
        session = enregistrer_session(profil, mdp, dossier_run)
        with ProxyVerrou(profil, dossier_run, journal) as proxy:
            journal(f"Proxy de verrou actif sur {proxy.url}")
            module = agent_claude if agent == "claude" else agent_opencode

            def lancer_agent(cas=None, donnees="") -> int:
                consigne = mission.construire(profil, dernier_run_regles(profil["id"]), verrou_actif(profil), cas, donnees)
                return module.lancer(consigne, modele_ia(profil), session, proxy.url,
                                     dossier, journal, _env_agent())

            cas = cahier.lire_json(dossier)
            if cas:
                code = _ecrire_cas(cas, profils.lire_cahier(profil["id"])["donnees"], dossier, journal, lancer_agent)
            else:
                regles = mission.lister_regles(profil)
                journal(f"Règles métier transmises à l'agent : {len(regles)}" if regles else
                        "Aucune règle métier dans le profil : l'agent ne peut que deviner le métier.")
                code = lancer_agent()
    finally:
        if session:
            supprimer_session(session)
            journal("Session de l'agent supprimée.")
        if (dossier_run / "proxy.json").exists():
            shutil.copy(dossier_run / "proxy.json", dossier / "proxy.json")

    raccourcir_noms(dossier, journal)

    # Contrôles de sortie : des tests, et aucune trace du mot de passe
    fuites = [f.name for f in dossier.rglob("*") if f.is_file() and len(mdp) >= 4
              and mdp in f.read_text(encoding="utf-8", errors="ignore")]
    for nom in fuites:
        (dossier / nom).unlink()
        journal(f"⚠ Fichier supprimé car il contenait le mot de passe : {nom}")
    tests = sorted(p.name for p in dossier.glob("test_*.py"))
    journal(f"Fichiers produits : plan.md {'✓' if (dossier / 'plan.md').exists() else '✗'}, "
            f"tests : {', '.join(tests) or 'aucun'} (code agent {code})")
    statut = "a_valider" if tests else "echec"
    profils.maj_proposition(prop_id, statut=statut)
    return 0 if tests else 2
