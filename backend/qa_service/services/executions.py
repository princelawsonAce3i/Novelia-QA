"""
File d'attente des exécutions : une seule à la fois (Chrome est visible sur le PC).
Chaque exécution lance pytest dans un sous-processus. Les identifiants sont transmis
UNIQUEMENT par variables d'environnement du sous-processus (jamais sur disque ni en argument).
"""
import datetime
import json
import os
import pathlib
import queue
import subprocess
import sys
import threading
import xml.etree.ElementTree as ET

from ..config import AUTOMATION
from ..models import profils
from . import cahier, rapport_direction, schema_run

_file: "queue.Queue[int]" = queue.Queue()
_journaux: dict[int, list[str]] = {}
_terminees: set[int] = set()
_demarre = False


def maintenant() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def dossier_execution(execution_id: int) -> pathlib.Path:
    return profils.DOSSIER_RUNS / str(execution_id)


def dossier_pack(profil_id: int) -> str:
    """Pack de tests acceptés pour un profil (chemin relatif à automation/)."""
    return f"tests/packs/profil_{profil_id}"


def demarrer():
    global _demarre
    if not _demarre:
        threading.Thread(target=_travailleur, name="qa-executions", daemon=True).start()
        _demarre = True


def lancer(profil_id: int, type_: str = "tests", proposition_id: int | None = None,
           cas: dict | None = None) -> int:
    """type_ : « tests » (exécution normale), « generation_ia », « essai » (tests d'une proposition) ou
    « enregistrement » (cas du cahier joué par l'utilisateur)."""
    profil = profils.lire(profil_id)
    if not profil:
        raise KeyError(profil_id)
    execution_id = profils.creer_execution(profil_id, profil["nom"], maintenant())
    profils.maj_execution(execution_id, type=type_, proposition_id=proposition_id)
    _journaux[execution_id] = [f"En attente (position {_file.qsize() + 1} dans la file)…"]
    if cas:
        dossier_execution(execution_id).mkdir(parents=True, exist_ok=True)
        cahier.ecrire_json(dossier_execution(execution_id), [cas])
    _file.put(execution_id)
    return execution_id


def journal(execution_id: int) -> tuple[list[str], bool]:
    """Lignes du journal et indicateur de fin. Exécutions anciennes : lues depuis journal.txt."""
    if execution_id in _journaux:
        return _journaux[execution_id], execution_id in _terminees
    fichier = dossier_execution(execution_id) / "journal.txt"
    lignes = fichier.read_text(encoding="utf-8").splitlines() if fichier.exists() else []
    return lignes, True


# ---------------------------------------------------------------------------
def _environnement(profil: dict, mdp: str, dossier: pathlib.Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("QA_", "NOVELIA_"))}
    env.update({
        "QA_URL": profil["url"],
        "QA_LOGIN_URL": profil["login_url"] or "",
        "QA_USER": profil["utilisateur"] or "",
        "QA_PASSWORD": mdp,
        "QA_POST_LECTURE": profil["post_lecture"] or "",
        "QA_TEXTE_CHARGEMENT": profil["texte_chargement"] or "",
        "QA_ERREURS_CONNUES": profil["erreurs_connues"] or "",
        "QA_SEL_USER": profil["sel_user"] or "",
        "QA_SEL_PASS": profil["sel_pass"] or "",
        "QA_SEL_SUBMIT": profil["sel_submit"] or "",
        "QA_RAPPORTS": str(dossier),
        # Le verrou ne peut être levé que sur un environnement de test (double contrôle)
        "QA_VERROU": "0" if (not profil.get("verrou", 1) and profil.get("environnement_test")) else "1",
        "QA_ECRITURES_INTERDITES": profil.get("ecritures_interdites") or "",
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUNBUFFERED": "1",
        # Pas de __pycache__ : les noms de fichiers des tests IA dépassent vite 260 caractères sous Windows
        "PYTHONDONTWRITEBYTECODE": "1",
    })
    return env


def _lire_junit(fichier: pathlib.Path) -> dict:
    res = {"reussis": 0, "echecs": 0, "ignores": 0, "details": []}
    if not fichier.exists():
        return res
    for cas in ET.parse(fichier).getroot().iter("testcase"):
        nom = f"{cas.get('classname', '')}::{cas.get('name', '')}".replace("tests.", "")
        echec = cas.find("failure") if cas.find("failure") is not None else cas.find("error")
        if echec is not None:
            res["echecs"] += 1
            message = (echec.get("message") or echec.text or "").strip()
            res["details"].append({"test": nom, "message": message[:2000]})
        elif cas.find("skipped") is not None:
            res["ignores"] += 1
        else:
            res["reussis"] += 1
    return res


def _executer(execution_id: int):
    execution = profils.lire_execution(execution_id)
    profil = profils.lire(execution["profil_id"])
    lignes = _journaux.setdefault(execution_id, [])
    dossier = dossier_execution(execution_id)
    dossier.mkdir(parents=True, exist_ok=True)

    if not profil:
        lignes.append("Profil supprimé : exécution annulée.")
        profils.maj_execution(execution_id, statut="erreur", fin=maintenant())
        return

    mdp = profils.mot_de_passe(profil["id"])
    # Filet de sécurité : si le mot de passe apparaissait dans une sortie, il est masqué
    masquer = (lambda t: t.replace(mdp, "••••")) if len(mdp) >= 4 else (lambda t: t)

    type_ = execution.get("type") or "tests"
    if type_ == "generation_ia":
        return _generer(execution, profil, lignes, dossier, masquer)
    if type_ == "decouverte":
        return _decouvrir(execution, profil, lignes, dossier, masquer)

    if type_ == "enregistrement":
        from . import enregistrement
        profils.maj_execution(execution_id, statut="en_cours", debut=maintenant())
        try:
            fichier = enregistrement.enregistrer(
                dossier, cahier.lire_json(dossier)[0], mdp, _environnement(profil, mdp, dossier),
                AUTOMATION / dossier_pack(profil["id"]), lambda t: lignes.append(masquer(t)))
        except Exception as e:
            vide = isinstance(e, enregistrement.EnregistrementVide)
            raison = masquer(str(e) if vide else f"L'enregistrement n'a pas pu être transformé en test ({type(e).__name__}: {e}).")
            lignes.append(raison)
            profils.maj_execution(execution_id, statut="erreur", fin=maintenant(), recommandation=raison)
            (dossier / "journal.txt").write_text("\n".join(lignes), encoding="utf-8")
            _terminees.add(execution_id)
            return
        cibles = [fichier.relative_to(AUTOMATION).as_posix()]
    elif type_ == "essai":
        from .ia.generation import dossier_proposition
        cibles = [str(dossier_proposition(execution["proposition_id"]).relative_to(AUTOMATION)).replace("\\", "/")]
    else:
        cibles = ["tests/generique"] + (["tests/novelia"] if profil["pack"] == "novelia" else [])
        if (AUTOMATION / dossier_pack(profil["id"])).is_dir():
            cibles.append(dossier_pack(profil["id"]))
    # Copie des cas suivis : le rapport reste juste même si le cahier change ensuite
    suivis = [] if type_ == "enregistrement" else [c for cible in cibles for c in cahier.lire_json(AUTOMATION / cible)]
    if suivis:
        cahier.ecrire_json(dossier, suivis)
    commande = [
        sys.executable, "-m", "pytest", *cibles,
        "-p", "no:cacheprovider", "--tb=short", "--color=no",
        f"--junitxml={dossier / 'resultats.xml'}",
        "--slowmo", str(profil["lenteur"] or 0),
    ]
    profils.maj_execution(execution_id, statut="en_cours", debut=maintenant())
    lignes.append(f"Démarrage : {profil['nom']} ({profil['url']}) — tests : {', '.join(cibles)}")

    try:
        proc = subprocess.Popen(
            commande, cwd=AUTOMATION, env=_environnement(profil, mdp, dossier),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        for ligne in proc.stdout:
            lignes.append(masquer(ligne.rstrip("\n")))
        code = proc.wait()
        res = _lire_junit(dossier / "resultats.xml")
        statut = "termine" if code in (0, 1) else "erreur"
        lignes.append(
            f"Fin : {res['reussis']} réussi(s), {res['echecs']} en échec, {res['ignores']} ignoré(s) (code {code})"
        )
        profils.maj_execution(
            execution_id, statut=statut, fin=maintenant(),
            reussis=res["reussis"], echecs=res["echecs"], ignores=res["ignores"],
            details=masquer(json.dumps(res["details"], ensure_ascii=False)),
        )
        if type_ == "tests" and statut == "termine":
            _escalader(profil, dossier, res["details"], execution_id, lignes)
    except Exception as e:  # le service doit continuer à tourner
        lignes.append(f"Erreur du service : {type(e).__name__}: {masquer(str(e))}")
        profils.maj_execution(execution_id, statut="erreur", fin=maintenant())
    finally:
        (dossier / "journal.txt").write_text("\n".join(lignes), encoding="utf-8")
        _terminees.add(execution_id)


def _escalader(profil, dossier, details, execution_id, lignes):
    from . import escalade
    ouvertes = any(p["profil_id"] == profil["id"] and p["statut"] in ("en_cours", "a_valider")
                   for p in profils.lister_propositions(200))
    texte, generer_maintenant = escalade.decision(profil, dossier, details, ouvertes)
    if not texte:
        return
    lignes.append(texte)
    profils.maj_execution(execution_id, recommandation=texte)
    if generer_maintenant:
        generer(profil["id"], texte.split(" → ")[0].removeprefix("IA recommandée : "))


def _liste(texte: str) -> tuple[str, ...]:
    return tuple(t.strip() for t in (texte or "").split(",") if t.strip())


def _decouvrir(execution, profil, lignes, dossier, masquer):
    """Découverte automatique : carte des écrans + parcours candidats + score."""
    from .decouverte import moteur

    profils.maj_execution(execution["id"], statut="en_cours", debut=maintenant())
    lignes.append(f"Découverte : {profil['nom']} ({profil['url']})")
    try:
        profondeur = int(os.environ.get("QA_DECOUVERTE_PROFONDEUR", "2"))
        pages = int(os.environ.get("QA_DECOUVERTE_PAGES", "150"))
        actions_max = int(os.environ.get("QA_DECOUVERTE_ACTIONS", "8"))
        minutes = float(os.environ.get("QA_DECOUVERTE_MINUTES", "15"))
        lignes.append(f"Limites : {pages} écrans, {minutes:g} minutes, {actions_max} boutons par écran")
        options = moteur.Options(
            url=profil["url"],
            login_url=profil.get("login_url") or "",
            utilisateur=profil.get("utilisateur") or "",
            mot_de_passe=profils.mot_de_passe(profil["id"]),
            sel_user=profil.get("sel_user") or "",
            sel_pass=profil.get("sel_pass") or "",
            sel_submit=profil.get("sel_submit") or "",
            post_lecture=_liste(profil.get("post_lecture")),
            ecritures_interdites=_liste(profil.get("ecritures_interdites")),
            erreurs_connues=_liste(profil.get("erreurs_connues")),
            texte_chargement=_liste(profil.get("texte_chargement")),
            verrou=bool(profil.get("verrou", 1)),
            lenteur=int(profil.get("lenteur") or 0),
            profondeur_max=profondeur,
            pages_max=pages,
            actions_max=actions_max,
            minutes_max=minutes,
            headless=os.environ.get("QA_DECOUVERTE_VISIBLE", "0") != "1",
            captures=True,
        )
        resultat = moteur.Decouvreur(options, journal=lambda t: lignes.append(masquer(t))).executer(dossier)
        compteurs = resultat["score"]["compteurs"]
        profils.maj_execution(
            execution["id"], statut="termine", fin=maintenant(),
            reussis=int(compteurs.get("parcours", 0)),
            echecs=int(compteurs.get("erreurs", 0)),
            ignores=0,
        )
        lignes.append(
            f"Score {resultat['score']['global']}/100 — {compteurs.get('noeuds', 0)} écran(s), "
            f"{compteurs.get('parcours', 0)} parcours, {len(resultat['verrou']['bloquees'])} écriture(s) bloquée(s)"
        )
    except Exception as e:
        lignes.append(f"Erreur de la découverte : {type(e).__name__}: {masquer(str(e))}")
        profils.maj_execution(execution["id"], statut="erreur", fin=maintenant())
    finally:
        (dossier / "journal.txt").write_text("\n".join(lignes), encoding="utf-8")
        _terminees.add(execution["id"])


def _generer(execution, profil, lignes, dossier, masquer):
    from .ia import generation
    profils.maj_execution(execution["id"], statut="en_cours", debut=maintenant())
    try:
        code = generation.executer(execution, profil, lambda t: lignes.append(masquer(t)), dossier)
        profils.maj_execution(execution["id"], statut="termine" if code == 0 else "erreur", fin=maintenant())
    except Exception as e:
        lignes.append(f"Erreur de la génération IA : {type(e).__name__}: {masquer(str(e))}")
        profils.maj_execution(execution["id"], statut="erreur", fin=maintenant())
        profils.maj_proposition(execution["proposition_id"], statut="echec")
    finally:
        (dossier / "journal.txt").write_text("\n".join(lignes), encoding="utf-8")
        _terminees.add(execution["id"])


def generer(profil_id: int, raison: str = "demande manuelle", cas: list[dict] | None = None) -> tuple[int, int]:
    """Met en file une génération IA ; renvoie (proposition_id, execution_id). cas : ceux du cahier de test à écrire."""
    profil = profils.lire(profil_id)
    if not profil:
        raise KeyError(profil_id)
    prop_id = profils.creer_proposition(profil_id, profil["nom"], profil.get("agent_ia") or "opencode",
                                        maintenant(), raison, None)
    if cas:
        from .ia.generation import dossier_proposition
        dossier = dossier_proposition(prop_id)
        dossier.mkdir(parents=True, exist_ok=True)
        cahier.ecrire_json(dossier, cas)
    execution_id = lancer(profil_id, "generation_ia", prop_id)
    profils.maj_proposition(prop_id, execution_id=execution_id)
    return prop_id, execution_id


def _travailleur():
    while True:
        execution_id = _file.get()
        try:
            _executer(execution_id)
        finally:
            # Résumé normalisé, quel que soit le chemin de sortie (succès, erreur, profil supprimé)
            try:
                schema_run.ecrire(execution_id)
            except Exception as e:  # ne doit jamais bloquer la file
                _journaux.setdefault(execution_id, []).append(
                    f"Avertissement : résumé run.json non écrit ({type(e).__name__}: {e})"
                )
            try:
                rapport_direction.produire(execution_id)
            except Exception as e:  # le rapport peut être refait à la demande depuis la page
                print(f"Rapport de l'exécution {execution_id} non produit : {type(e).__name__}: {e}")
            _file.task_done()
