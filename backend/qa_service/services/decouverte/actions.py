"""
Classification des actions d'une page : ce qu'on peut cliquer sans risque.

Règle : en mode audit, une action est cliquée seulement si elle ne peut pas
écrire de données. Le verrou réseau bloque déjà les écritures ; la classification
évite en plus les effets de bord purement côté navigateur (confirmations,
suppressions locales, déconnexion).
"""
from __future__ import annotations

import re

MOTIF_DESTRUCTIF = re.compile(
    r"\b(supprimer|supprime|suppression|delete|remove|effacer|désactiver|desactiver|"
    r"archiver|rejeter|refuser|payer|paiement|virement|rembourser|annuler le|"
    r"réinitialiser|reinitialiser|reset|vider|purger)\b",
    re.I,
)
MOTIF_EXCLU = re.compile(
    r"\b(déconnexion|deconnexion|déconnecter|deconnecter|logout|log out|signout|sign-out|"
    r"mot de passe oublié|password reset)\b",
    re.I,
)
MOTIF_SOUMETTRE = re.compile(
    r"\b(enregistrer|sauvegarder|save|submit|envoyer|valider|confirmer|terminer|"
    r"créer|creer|ajouter|deposer|déposer)\b",
    re.I,
)
# Bouton hors formulaire qui envoie quand même des données
MOTIF_VALIDATION = re.compile(r"\b(enregistrer|sauvegarder|save|submit|envoyer|valider|confirmer)\b", re.I)
MOTIF_OUVRIR = re.compile(r"^\s*(\+\s*)?(nouveau|nouvelle|ajouter|créer|creer|add|new|ouvrir)\b", re.I)
MOTIF_ETAPE = re.compile(r"\b(suivant|continuer|next|étape|etape|step)\b", re.I)
MOTIF_RECHERCHE = re.compile(r"\b(rechercher|recherche|search|filtrer|filter)\b", re.I)
MOTIF_FERMER = re.compile(r"\b(fermer|close|annuler|cancel)\b", re.I)
MOTIF_PAGINATION = re.compile(r"^\s*(\d{1,3}|[<>«»‹›]|précédent|precedent|previous|suivant|next|page)\s*$", re.I)


def classifier(action: dict) -> tuple[str, bool, str]:
    """Renvoie (type, cliquable, raison).

    Types : navigation, ouverture, onglet, depliage, etape, recherche, pagination,
    fermeture, soumission, destructif, exclu, bouton.
    """
    texte = (action.get("texte") or "").strip()
    kind = action.get("kind") or "bouton"
    dans_formulaire = bool(action.get("dans_formulaire"))

    if MOTIF_EXCLU.search(texte):
        return "exclu", False, "déconnexion ou réinitialisation de compte"
    if MOTIF_DESTRUCTIF.search(texte):
        return "destructif", False, "peut supprimer, payer ou annuler une opération"
    if kind == "soumission":
        return "soumission", False, "bouton d'envoi de formulaire"
    if MOTIF_SOUMETTRE.search(texte) and dans_formulaire:
        return "soumission", False, "envoi de formulaire"
    if MOTIF_FERMER.search(texte):
        return "fermeture", True, "fermeture sans écriture"
    if kind == "onglet":
        return "onglet", True, "changement d'onglet"
    if kind == "deplier":
        return "depliage", True, "ouverture d'une section"
    if MOTIF_OUVRIR.search(texte):
        return "ouverture", True, "ouverture d'un écran ou d'un formulaire"
    if MOTIF_ETAPE.search(texte):
        return "etape", True, "étape d'un parcours"
    if MOTIF_RECHERCHE.search(texte):
        return "recherche", True, "recherche ou filtre"
    if MOTIF_PAGINATION.search(texte):
        return "pagination", True, "changement de page"
    if kind == "lien":
        return "navigation", True, "lien interne"
    if MOTIF_VALIDATION.search(texte):
        return "soumission", False, "validation ou envoi"
    if dans_formulaire:
        return "soumission", False, "action dans un formulaire"
    return "bouton", True, "bouton sans risque identifié"


def est_interne(href: str, origine: str) -> bool:
    """Vrai si le lien reste sur la même origine et n'est pas un schéma spécial."""
    if not href:
        return False
    if href.startswith("#"):
        return True
    bas = href.lower()
    if bas.startswith(("mailto:", "tel:", "javascript:")):
        return False
    return href.startswith(origine + "/") or href.rstrip("/") == origine.rstrip("/")


URL_EXCLUE = re.compile(r"login|logout|d[eé]connexion|sign-?out|password-reset|mot-de-passe|delete|supprimer|remove", re.I)
FICHIER = re.compile(r"\.(pdf|xlsx?|csv|docx?|zip|png|jpe?g|xml|txt)$", re.I)
VERBE_ACTION = re.compile(r"\b(supprimer|delete|remove|effacer|d[eé]sactiver|archiver|rejeter|refuser|payer|rembourser|"
                          r"r[eé]initialiser|vider|purger|valider|confirmer)\b", re.I)


def adresse_ouvrable(href: str, texte: str, origine: str) -> bool:
    """Vrai si l'adresse peut être ouverte : page interne, ni déconnexion, ni action, ni fichier."""
    if not est_interne(href, origine) or URL_EXCLUE.search(href) or MOTIF_EXCLU.search(texte or ""):
        return False
    if FICHIER.search(href.split("?")[0]):
        return False
    # « #/… » ne fait que changer d'écran dans le navigateur ; un lien classique peut agir sur le serveur
    return "#/" in href or not VERBE_ACTION.search(texte or "")


def texte_normalise(texte: str) -> str:
    return re.sub(r"\s+", " ", texte or "").strip().lower()
