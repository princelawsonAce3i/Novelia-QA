"""
Cahier de test : lit les cas d'un fichier (PDF, Word, Excel, CSV) ou d'un texte collé.

Un cas = un numéro, un scénario et un résultat attendu. Dans un fichier, les cas viennent des tableaux
qui ont une colonne « Scénario » et une colonne « Résultat attendu » ; les autres tableaux sont ignorés.
"""
import csv
import io
import json
import pathlib
import re
import unicodedata

NOM_JSON = "cahier.json"
CAS_MAX = 500
TAILLE_MAX = 15 * 1024 * 1024
_COLONNES = [  # l'ordre compte : « Résultat attendu » avant tout le reste
    ("attendu", r"attendu|expected"),
    ("avant", r"pre ?-?condition|prerequis"),
    ("etapes", r"^etapes?|^actions? a|^procedure|^steps?"),
    ("donnees", r"^donnees|^jeux? de"),
    ("scenario", r"scenario|^cas de tests?$|^description|^intitule|^titre|^objectif|^exigence|^regle|^test$"),
    ("numero", r"^(id|n°|no|num|numero|code|ref|reference|identifiant|cas|#)\b|^n°|^id "),
]


class CahierIllisible(ValueError):
    """Message destiné à l'utilisateur."""


def cle(numero: str) -> str:
    """Numéro sous une forme utilisable dans un nom de fichier : « TC-FP-001 » devient « tc_fp_001 »."""
    sans_accent = unicodedata.normalize("NFKD", numero).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", sans_accent.lower()).strip("_")[:40]


def nom_fichier(numero: str) -> str:
    return f"test_cas_{cle(numero)}.py"


def _propre(valeur) -> str:
    texte = "" if valeur is None else str(valeur)
    return re.sub(r"\s+", " ", "".join(c for c in texte if unicodedata.category(c) != "Cf")).strip()


def _entetes(ligne: list[str]) -> dict[str, int] | None:
    colonnes: dict[str, int] = {}
    for i, cellule in enumerate(ligne):
        titre = unicodedata.normalize("NFD", cellule.lower())
        titre = "".join(c for c in titre if not unicodedata.combining(c))
        for nom, motif in _COLONNES:
            if nom not in colonnes and re.search(motif, titre):
                colonnes[nom] = i
                break
    if "attendu" not in colonnes:
        return None
    if "scenario" not in colonnes and "etapes" in colonnes:
        colonnes["scenario"] = colonnes.pop("etapes")
    return colonnes if "scenario" in colonnes else None


def _depuis_tableaux(tableaux) -> list[dict]:
    """tableaux : listes de lignes de cellules. Un tableau coupé par un saut de page garde ses en-têtes."""
    cas, colonnes, largeur = [], None, 0
    for tableau in tableaux:
        lignes = [[_propre(c) for c in ligne] for ligne in tableau]
        if not lignes:
            continue
        if len(lignes[0]) != largeur:
            colonnes = None
        largeur = len(lignes[0])
        for ligne in lignes:
            trouve = _entetes(ligne)
            if trouve:
                colonnes = trouve
                continue
            if not colonnes:
                continue

            def lire(nom):
                i = colonnes.get(nom)
                return ligne[i] if i is not None and i < len(ligne) else ""

            scenario, attendu = lire("scenario"), lire("attendu")
            if not scenario or not attendu:
                continue
            for titre, nom in (("Préconditions", "avant"), ("Étapes", "etapes"), ("Données", "donnees")):
                if lire(nom):
                    scenario += f" {titre} : {lire(nom)}"
            # Un numéro coupé par la largeur de la colonne (« UAT-F01-0 01 ») est recollé
            cas.append({"numero": re.sub(r"\s+", "", lire("numero")), "scenario": scenario, "attendu": attendu})
    return cas


def _pdf(contenu: bytes) -> list[dict]:
    import pdfplumber
    with pdfplumber.open(io.BytesIO(contenu)) as pdf:
        return _depuis_tableaux(t for page in pdf.pages for t in page.extract_tables())


def _word(contenu: bytes) -> list[dict]:
    import docx
    return _depuis_tableaux([[c.text for c in ligne.cells] for ligne in t.rows]
                            for t in docx.Document(io.BytesIO(contenu)).tables)


def _excel(contenu: bytes) -> list[dict]:
    import openpyxl
    classeur = openpyxl.load_workbook(io.BytesIO(contenu), read_only=True, data_only=True)
    try:
        return _depuis_tableaux([list(l) for l in feuille.iter_rows(values_only=True)] for feuille in classeur)
    finally:
        classeur.close()


def _decoder(contenu: bytes) -> str:
    try:
        return contenu.decode("utf-8-sig")
    except UnicodeDecodeError:
        return contenu.decode("cp1252", errors="replace")


def _csv(contenu: bytes) -> list[dict]:
    texte = _decoder(contenu)
    premiere = texte.split("\n", 1)[0]
    separateur = max(";,\t|", key=premiere.count)
    return _depuis_tableaux([list(csv.reader(io.StringIO(texte), delimiter=separateur))])


def _texte(contenu: bytes) -> list[dict]:
    """Tableau copié depuis Excel ou Word, « numéro | scénario | attendu », ou une exigence par ligne."""
    lignes = [l for l in _decoder(contenu).splitlines() if l.strip()]
    cellules = [[_propre(c) for c in re.split(r"\t|\|", l.strip().strip("|"))] for l in lignes]
    if any(_entetes(c) for c in cellules):
        return _depuis_tableaux([cellules])
    cas = []
    for parties in cellules:
        if len(parties) >= 3:
            cas.append({"numero": re.sub(r"\s+", "", parties[0]), "scenario": parties[1], "attendu": parties[2]})
        elif len(parties) == 2:
            cas.append({"numero": "", "scenario": parties[0], "attendu": parties[1]})
        else:
            exigence = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", parties[0])
            cas.append({"numero": "", "scenario": exigence, "attendu": "Cette exigence est respectée."})
    return cas


_LECTEURS = {".pdf": _pdf, ".docx": _word, ".xlsx": _excel, ".xlsm": _excel, ".csv": _csv, ".txt": _texte}


def lire_json(dossier: pathlib.Path) -> list[dict]:
    """Cas suivis dans un dossier (proposition, pack ou exécution) : numero, scenario, attendu, et raison si non testé."""
    try:
        return json.loads((dossier / NOM_JSON).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def ecrire_json(dossier: pathlib.Path, cas: list[dict]):
    (dossier / NOM_JSON).write_text(json.dumps(cas, ensure_ascii=False, indent=1), encoding="utf-8")


def fusionner(anciens: list[dict], nouveaux: list[dict]) -> list[dict]:
    """Le cas le plus récent remplace l'ancien de même numéro, à la même place."""
    par_cle = {cle(c["numero"]): c for c in anciens}
    par_cle.update({cle(c["numero"]): c for c in nouveaux})
    return list(par_cle.values())


def numeroter(cas: list[dict], pris: set[str] = frozenset()) -> list[dict]:
    """Chaque cas reçoit un numéro unique : les tests et le rapport s'y réfèrent."""
    vus, resultat, suivant = set(pris), [], 1
    for c in cas:
        numero = c["numero"][:40]
        if not cle(numero):
            while cle(f"EX-{suivant:02}") in vus:
                suivant += 1
            numero = f"EX-{suivant:02}"
        base, n = numero, 2
        while cle(numero) in vus:
            numero, n = f"{base[:36]}-{n}", n + 1
        vus.add(cle(numero))
        resultat.append({"numero": numero, "scenario": c["scenario"][:2000], "attendu": c["attendu"][:2000]})
    return resultat


def lire(nom: str, contenu: bytes) -> list[dict]:
    extension = pathlib.Path(nom).suffix.lower()
    lecteur = _LECTEURS.get(extension)
    if not lecteur:
        raise CahierIllisible(f"Format « {extension or nom} » non pris en charge. Utilise un PDF, un Word (.docx), "
                              "un Excel (.xlsx), un CSV, ou colle le texte.")
    if len(contenu) > TAILLE_MAX:
        raise CahierIllisible("Fichier trop lourd (15 Mo au maximum).")
    try:
        cas = lecteur(contenu)
    except Exception as e:
        raise CahierIllisible(f"Le fichier n'a pas pu être lu ({type(e).__name__}). Est-il protégé ou abîmé ?") from e
    if not cas:
        raise CahierIllisible("Aucun cas trouvé. Il faut un tableau avec une colonne « Scénario » et une colonne "
                              "« Résultat attendu ». Sinon, colle les exigences en texte, une par ligne.")
    if len(cas) > CAS_MAX:
        raise CahierIllisible(f"{len(cas)} cas trouvés : c'est trop pour un seul cahier ({CAS_MAX} au maximum).")
    return cas
