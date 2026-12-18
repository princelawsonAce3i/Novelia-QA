"""Description d'une page : actions, formulaires, tableaux, dialogues."""
from __future__ import annotations

from playwright.sync_api import Page

JS_DECRIRE = r"""
() => {
  const vis = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  const net = e => e ? (e.innerText || e.value || e.getAttribute('aria-label') || e.getAttribute('title') || '')
    .replace(/\s+/g, ' ').trim() : '';
  const txt = e => net(e).slice(0, 80);
  const label = e => {
    if (e.id) {
      const l = document.querySelector(`label[for="${CSS.escape(e.id)}"]`);
      if (l) return txt(l);
    }
    const bloc = e.closest('label') || e.closest('.form-group, .mb-3, .field, .form-field, .mat-mdc-form-field, mat-form-field');
    if (bloc) {
      const l = bloc.querySelector('label, mat-label, .form-label');
      if (l) return txt(l);
    }
    return e.getAttribute('aria-label') || e.placeholder || '';
  };
  const estChamp = e => vis(e) && !['hidden', 'submit', 'button', 'image', 'reset'].includes((e.getAttribute('type') || '').toLowerCase());
  const decrireChamp = e => ({
    label: label(e), type: (e.getAttribute('type') || '').toLowerCase(),
    name: e.name || '', id: e.id || '', placeholder: e.placeholder || '',
    requis: !!e.required || e.getAttribute('aria-required') === 'true',
    options: e.tagName === 'SELECT' ? [...e.options].map(o => o.text.trim()) : null,
  });

  const factice = e => /^\s*(#(?![\/!]).*|javascript:.*)?$/i.test(e.getAttribute('href') || '');
  const actions = [];
  const vus = new Set();
  for (const e of document.querySelectorAll('a[href], button, [role=button], [role=tab], summary, [aria-expanded]')) {
    if (!vis(e) || vus.has(e)) continue;
    vus.add(e);
    const texte = txt(e);
    if (!texte && !e.getAttribute('aria-label') && !e.getAttribute('title')) continue;
    const role = (e.getAttribute('role') || '').toLowerCase();
    const type = (e.getAttribute('type') || '').toLowerCase();
    const kind = role === 'tab' ? 'onglet'
      : e.tagName === 'SUMMARY' ? 'deplier'
      : e.hasAttribute('aria-expanded') ? 'deplier'
      : e.tagName === 'A' && !factice(e) ? 'lien'
      : type === 'submit' ? 'soumission'
      : 'bouton';
    const i = actions.length;
    e.setAttribute('data-qa-act', String(i));
    actions.push({
      i, kind, texte, href: e.tagName === 'A' && factice(e) ? '' : e.href || '',
      desactive: !!e.disabled || e.getAttribute('aria-disabled') === 'true',
      dans_formulaire: !!e.closest('form'),
    });
  }

  const formulaires = [];
  for (const f of document.querySelectorAll('form')) {
    if (!vis(f)) continue;
    formulaires.push({
      nom: (f.getAttribute('name') || f.id || txt(f.querySelector('h1,h2,h3,legend')) || '').slice(0, 80),
      action: f.getAttribute('action') || '',
      methode: (f.getAttribute('method') || 'get').toLowerCase(),
      champs: [...f.querySelectorAll('input, select, textarea')].filter(estChamp).map(decrireChamp),
    });
  }
  const orphelins = [...document.querySelectorAll('input, select, textarea')].filter(e => estChamp(e) && !e.closest('form'));
  if (orphelins.length >= 2) {
    formulaires.push({ nom: '', action: '', methode: '', implicite: true, champs: orphelins.map(decrireChamp) });
  }

  return {
    url: location.href,
    titre_document: document.title || '',
    titres: [...document.querySelectorAll('h1,h2,h3,h4')].filter(vis).map(txt).filter(Boolean),
    actions,
    formulaires,
    tableaux: [...document.querySelectorAll('table')].filter(vis).map(t => ({
      colonnes: [...t.querySelectorAll('thead th')].map(txt),
      lignes: [...t.querySelectorAll('tbody tr')].filter(vis).length,
    })),
    dialogues: [...document.querySelectorAll('[role=dialog], dialog[open], .modal.show, .modal.in')]
      .filter(vis).map(d => txt(d).slice(0, 120)),
    texte: (document.body.innerText || '').slice(0, 20000),
  };
}
"""


def decrire_page(page: Page) -> dict:
    """Décrit l'état courant et marque les actions `data-qa-act` pour le clic."""
    return page.evaluate(JS_DECRIRE)


JS_LIENS = r"""
() => [...document.querySelectorAll('a[href]')].map(a => ({
  href: a.href,
  texte: (a.textContent || a.getAttribute('aria-label') || a.title || '').replace(/\s+/g, ' ').trim().slice(0, 80),
  tableau: !!a.closest('table, [role=row]'),
})).filter((l, i, tous) => !/^\s*(#(?![\/!]).*|javascript:.*)?$/i.test(document.querySelectorAll('a[href]')[i].getAttribute('href') || ''))
"""


def lire_liens(page: Page) -> list[dict]:
    """Toutes les adresses de la page, y compris celles des menus repliés."""
    return page.evaluate(JS_LIENS)


def attendre_stable(page: Page, delai_ms: int = 800, texte_chargement: list[str] | None = None) -> bool:
    """Attend le réseau calme puis la disparition des textes de chargement connus."""
    try:
        page.wait_for_load_state("networkidle", timeout=delai_ms)
    except Exception:
        pass
    for texte in texte_chargement or []:
        try:
            page.get_by_text(texte).filter(visible=True).first.wait_for(state="hidden", timeout=10000)
        except Exception:
            return False
    page.wait_for_timeout(250)
    return True
