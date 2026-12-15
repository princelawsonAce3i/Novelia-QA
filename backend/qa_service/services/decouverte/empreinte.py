"""
Empreinte d'un état d'écran.

Deux visites du même écran doivent produire la même empreinte, même si les
données affichées changent (dates, montants, compteurs). On ne hache donc pas
le texte complet, mais la structure : URL normalisée, titres porteurs de sens,
formulaires, colonnes de tableaux et libellés d'actions.

Les titres purement chiffrés (« 322.00 XOF », « 3 notification(s) », une date)
sont des données, pas des titres : ils sont ignorés. Les chiffres restants sont
remplacés par `#` pour que « Page 2 sur 3 » et « Page 3 sur 3 » restent le même
écran.
"""
from __future__ import annotations

import hashlib
import re
from urllib.parse import urlsplit, urlunsplit

# Compteurs et paginations : le nombre change, l'écran non.
_MOTIF_COMPTEUR = re.compile(
    r"^\s*\d[\d\s.,]*\s*(?:notification|notifications|alerte|alertes|"
    r"résultat|resultat|résultats|resultats|élément|element|éléments|elements|"
    r"page|pages|sur)\b",
    re.I,
)


def normaliser_url(url: str) -> str:
    """URL comparable : sans paramètres de suivi, sans ancre vide, sans slash final."""
    parties = urlsplit(url or "")
    chemin = re.sub(r"/+", "/", parties.path)
    chemin = re.sub(r"/index\.(?:html?|php|aspx?)$", "/", chemin)
    chemin = re.sub(r"/+$", "", chemin) or "/"
    fragment = parties.fragment
    if fragment:
        fragment = "/" + fragment.lstrip("/")
        fragment = re.sub(r"/+$", "", fragment)
    return urlunsplit((parties.scheme.lower(), parties.netloc.lower(), chemin, parties.query, fragment))


def titre_informatif(titre: str) -> bool:
    """Vrai si le titre porte du sens, faux s'il ne fait qu'afficher une donnée."""
    titre = (titre or "").strip()
    if not titre or _MOTIF_COMPTEUR.match(titre):
        return False
    lettres = "".join(c for c in titre if c.isalpha())
    chiffres = sum(1 for c in titre if c.isdigit())
    if len(lettres) < 3:
        return False
    # « 322.00 XOF » : presque que des chiffres et une unité.
    if chiffres and len(lettres) <= 4:
        return False
    return True


def normaliser_libelle(texte: str) -> str:
    """Libellé comparable : minuscules, chiffres masqués, espaces réduits."""
    texte = re.sub(r"\d+", "#", (texte or "").lower())
    return re.sub(r"\s+", " ", texte).strip()


def _cle_formulaire(formulaire: dict) -> str:
    champs = "|".join(
        sorted(
            (
                (c.get("name") or c.get("id") or c.get("label") or "")
                + ":"
                + (c.get("type") or "")
                for c in formulaire.get("champs", [])
            )
        )
    )
    return f"{formulaire.get('nom', '')}[{champs}]".lower()


def signature(description: dict) -> str:
    """Empreinte courte et stable d'un état d'écran."""
    titres = [
        normaliser_libelle(t)
        for t in description.get("titres", [])
        if titre_informatif(t)
    ]
    # Le titre de page et le titre le plus spécifique suffisent à identifier
    # l'écran. Les titres intermédiaires changent quand un widget ou un
    # graphique apparaît selon les données : ils ne doivent pas créer un doublon.
    retenus: list[str] = []
    for titre in titres[:1] + titres[-1:]:
        if titre and titre not in retenus:
            retenus.append(titre)
    morceaux = [
        normaliser_url(description.get("url", "")),
        "|".join(retenus),
        "|".join(sorted(_cle_formulaire(f) for f in description.get("formulaires", []))),
        "|".join(";".join(t.get("colonnes", [])[:8]) for t in description.get("tableaux", [])),
        "|".join(sorted({normaliser_libelle(a.get("texte", "")) for a in description.get("actions", [])})),
        f"dialogues={len(description.get('dialogues', []))}",
    ]
    brut = "\n".join(morceaux).lower()
    return hashlib.sha1(brut.encode("utf-8")).hexdigest()[:16]


def est_meme_etat(a: dict, b: dict) -> bool:
    return signature(a) == signature(b)
