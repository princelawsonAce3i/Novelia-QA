"""
Découverte des écrans d'une application (toute application) : champs, boutons, tableaux,
formulaires. Utilisé par le mode « règles » et par l'exploration qui prépare le mode IA.
"""
import datetime
import random
import re

from playwright.sync_api import Page

# Décrit la page et marque chaque champ (data-qa-idx) et chaque bouton (data-qa-btn) visible pour
# pouvoir les retrouver : leur rôle d'accessibilité n'est pas fiable (<a> sans href, aria-label…)
JS_DECRIRE = r"""
() => {
  const vis = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  const txt = e => (e.innerText || e.value || e.getAttribute('aria-label') || e.title || '').replace(/\s+/g, ' ').trim().slice(0, 80);
  const CHAMP = 'input:not([type=hidden]), select, textarea';
  // Étiquette non reliée au champ : le texte visible juste avant lui, sans dépasser un autre champ ni un titre
  const texteAvant = e => {
    for (let n = e, i = 0; n && i < 6 && !n.matches('form, body, table, fieldset'); n = n.parentElement, i++) {
      for (let s = n.previousSibling; s; s = s.previousSibling) {
        if (s.nodeType === 3) { const t = s.textContent.replace(/\s+/g, ' ').trim(); if (/[a-zà-ÿ]/i.test(t)) return t.slice(0, 80); continue; }
        if (s.nodeType !== 1 || !vis(s)) continue;
        if (s.matches(CHAMP + ', h1, h2, h3, h4, h5, h6, legend') || s.querySelector(CHAMP)) return '';
        const t = txt(s); if (/[a-zà-ÿ]/i.test(t)) return t;
      }
    }
    return '';
  };
  const label = e => {
    if (e.id) { const l = document.querySelector(`label[for="${CSS.escape(e.id)}"]`); if (l && txt(l)) return txt(l); }
    const englobe = e.closest('label'); if (englobe && txt(englobe)) return txt(englobe);
    const bloc = e.closest('.form-group, .mb-3, .field, .form-field, mat-form-field, div');
    const seul = bloc && bloc.querySelectorAll(CHAMP).length === 1 && bloc.querySelector('label, mat-label');
    return (seul && txt(seul)) || e.getAttribute('aria-label') || texteAvant(e) || e.placeholder || '';
  };
  const champs = [...document.querySelectorAll('input, select, textarea')]
    .filter(e => vis(e) && !['hidden', 'submit', 'button', 'image', 'reset'].includes(e.type));
  champs.forEach((e, i) => e.setAttribute('data-qa-idx', String(i)));
  const inactif = e => e.matches(':disabled, [disabled], .disabled, [aria-disabled=true]') || getComputedStyle(e).pointerEvents === 'none';
  document.querySelectorAll('[data-qa-btn]').forEach(e => e.removeAttribute('data-qa-btn'));
  return {
    url: location.href,
    titres: [...document.querySelectorAll('h1,h2,h3,h4,h5')].filter(vis).map(txt).filter(Boolean),
    boutons: [...document.querySelectorAll('button, a, [role=button], input[type=submit], input[type=button]')]
      .filter(vis).map((e, i) => { e.setAttribute('data-qa-btn', String(i));
        return { idx: i, texte: txt(e), actif: !inactif(e), dans_form: !!e.closest('form') }; })
      .filter(b => b.texte),
    champs: champs.map((e, i) => ({
      idx: i, label: label(e), tag: e.tagName.toLowerCase(), type: (e.type || '').toLowerCase(),
      name: e.name || e.getAttribute('formcontrolname') || '', id: e.id || '', placeholder: e.placeholder || '',
      requis: e.required || e.getAttribute('aria-required') === 'true' || /\*\s*:?\s*$/.test(label(e)),
      modifiable: !e.disabled && !e.readOnly,
      min: e.min || '', max: e.max || '', pattern: e.pattern || '',
      maxlength: e.maxLength > 0 ? e.maxLength : null, minlength: e.minLength > 0 ? e.minLength : null,
      options: e.tagName === 'SELECT' ? [...e.options].map(o => o.text.trim()) : null,
    })),
    tableaux: [...document.querySelectorAll('table')].filter(vis).map(t => ({
      colonnes: [...t.querySelectorAll('thead th')].map(txt),
      lignes: [...t.querySelectorAll('tbody tr')].filter(vis).length,
      premiere_ligne: [...(t.querySelector('tbody tr')?.cells || [])].map(txt),
    })),
    texte: (document.body.innerText || '').slice(0, 20000),
  };
}
"""

MOTIF_OUVRIR = re.compile(r"^\s*(\+\s*)?(nouveau|nouvelle|ajouter|créer|creer|add|new)\b", re.I)
MOTIF_VALIDER = re.compile(r"(créer|creer|enregistrer|valider|ajouter|sauvegarder|envoyer|confirmer|save|create|submit)", re.I)
MOTIF_ETAPE = re.compile(r"(continuer|suivant|next|étape|etape)", re.I)
# Texte entier : « Fermer la journée » ou « Annuler le transfert » sont des opérations métier
MOTIF_ANNULER = re.compile(r"^\W*(annuler|cancel|fermer|close)\W*$", re.I)
MOTIF_RECHERCHE_GLOBALE_EXCLUE = ("search",)  # type des champs de recherche


def tampon() -> str:
    return datetime.datetime.now().strftime("%m%d%H%M%S")


def decrire_page(page: Page) -> dict:
    description = page.evaluate(JS_DECRIRE)
    vus: dict[str, int] = {}
    for c in description["champs"]:  # deux champs peuvent porter le même nom : chacun garde sa propre clé
        cle = c["name"] or c["id"] or c["label"] or c["placeholder"] or f"#{c['idx']}"
        vus[cle] = vus.get(cle, 0) + 1
        c["cle"] = cle if vus[cle] == 1 else f"{cle}#{vus[cle]}"
    return description


def cle_champ(c: dict) -> str:
    return c["cle"]


def locator_champ(page: Page, c: dict):
    return page.locator(f'[data-qa-idx="{c["idx"]}"]').first


def ouvreurs(description: dict) -> list[str]:
    return [b["texte"] for b in description["boutons"] if MOTIF_OUVRIR.search(b["texte"])][:3]


def locator_bouton(page: Page, b: dict):
    return page.locator(f'[data-qa-btn="{b["idx"]}"]').first


def cliquer_texte(page: Page, texte: str, timeout: int = 5000):
    for role in ("button", "link"):
        loc = page.get_by_role(role, name=texte, exact=True)
        if loc.count():
            return loc.first.click(timeout=timeout)
    page.get_by_text(texte, exact=True).first.click(timeout=timeout)


def bouton_parmi(description: dict, motif, exclure: set[str] = frozenset()) -> str | None:
    candidats = [b["texte"] for b in description["boutons"] if motif.search(b["texte"]) and b["texte"] not in exclure]
    return candidats[-1] if candidats else None


# ---------------------------------------------------------------------------
# Valeurs de test
# ---------------------------------------------------------------------------
def _texte_champ(c: dict) -> str:
    return f"{c['label']} {c['name']} {c['id']} {c['placeholder']}".lower()


def longueur_attendue(c: dict) -> int | None:
    m = re.search(r"(\d+)\s*(chiffres|caractères|caracteres|digits|characters)", _texte_champ(c))
    if m:
        return int(m.group(1))
    m = re.search(r"(\\d|\[0-9\])\{(\d+)\}", c["pattern"] or "")
    if m:
        return int(m.group(2))
    if c["maxlength"] and c["minlength"] and c["maxlength"] == c["minlength"]:
        return c["maxlength"]
    return None


def est_numerique(c: dict) -> bool:
    t = _texte_champ(c)
    return c["type"] in ("number", "range") or any(k in t for k in ("montant", "solde", "prix", "amount", "balance", "quantit", "somme"))


def est_chiffres(c: dict) -> bool:
    t = _texte_champ(c)
    return "chiffre" in t or "digit" in t or any(k in t for k in ("compte", "account", "iban", "rib")) or bool(re.search(r"\\d|\[0-9\]", c["pattern"] or ""))


def chiffres(n: int) -> str:
    return "".join(random.choice("0123456789") for _ in range(n))


def valeur_valide(c: dict, tp: str) -> str | None:
    """Valeur plausible et reconnaissable (préfixe QA-AUTO) ; None = ne pas toucher au champ."""
    t = _texte_champ(c)
    if c["type"] in ("password", "file", "checkbox", "radio") or c["tag"] == "select":
        return None
    if c["type"] == "email" or "mail" in t:
        return f"qa.auto.{tp}@example.com"
    if c["type"] == "date":
        return datetime.date.today().isoformat()
    if c["type"] == "tel" or "tél" in t or "phone" in t:
        return "90" + chiffres(6)
    n = longueur_attendue(c)
    if n and est_chiffres(c):
        return chiffres(n)
    if est_numerique(c):
        minimum = float(c["min"]) if c["min"] else 0
        return str(int(max(minimum, 0) + 1000))
    if "code" in t:
        return f"QA{tp}"[: c["maxlength"] or 20]
    valeur = f"QA-AUTO-{tp}"
    return valeur[: c["maxlength"]] if c["maxlength"] else valeur


def valeurs_invalides(c: dict) -> list[tuple[str, str]]:
    """(description, valeur) des saisies qui doivent être refusées pour ce champ."""
    cas = []
    if c["tag"] == "select" or c["type"] in ("password", "file", "checkbox", "radio", "date"):
        return cas
    if c["type"] == "email" or "mail" in _texte_champ(c):
        cas.append(("e-mail invalide", "pas-un-email"))
    if est_numerique(c):
        cas.append(("nombre négatif", "-100"))
    n = longueur_attendue(c)
    if n:
        cas.append((f"{n - 1} caractères au lieu de {n}", chiffres(n - 1) if est_chiffres(c) else "A" * (n - 1)))
        if not (c["maxlength"] and c["maxlength"] <= n):  # sinon le navigateur tronque la saisie
            cas.append((f"{n + 1} caractères au lieu de {n}", chiffres(n + 1) if est_chiffres(c) else "A" * (n + 1)))
        if est_chiffres(c):
            cas.append(("lettres dans un champ numérique", "AB" + chiffres(n - 2)))
    return cas


def libelle_normalise(c: dict) -> str:
    return re.sub(r"[\*\(\)].*$", "", c["label"]).strip(" :").lower()
