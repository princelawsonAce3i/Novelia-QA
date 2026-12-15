"""
Enregistre un cas du cahier de test : l'utilisateur le joue une fois dans Chrome, sans IA.
Lancé uniquement par backend/qa_service/services/enregistrement.py (variable QA_ENREGISTREMENT).

La connexion est faite AVANT l'enregistrement : le mot de passe n'y figure pas. Le verrou est le même que pour les tests.
"""
import json
import os
import pathlib
import time

import pytest

DOSSIER = os.environ.get("QA_ENREGISTREMENT")
DUREE_MAX = 30 * 60  # secondes : au-delà, la fenêtre a sans doute été oubliée
MARQUE = "Novelia QA :"  # début du nom des boutons de notre barre, pour ne pas les enregistrer

# Construite sans HTML ni feuille de style : marche aussi sur les sites qui interdisent le code ajouté
BARRE = """
(cas) => {
  if (window.top !== window || window.__noveliaQA) return;
  const el = (nom, style, texte) => { const e = document.createElement(nom); Object.assign(e.style, style); if (texte) e.textContent = texte; return e; };
  const bouton = (nom, texte, fond) => { const b = el('button', { font: '600 15px Calibri, sans-serif', padding: '8px 14px', border: '0',
    borderRadius: '6px', background: fond, color: '#fff', cursor: 'pointer', whiteSpace: 'nowrap' }, texte);
    b.type = 'button'; b.setAttribute('aria-label', 'Novelia QA : ' + nom); return b; };
  const barre = el('div', { position: 'fixed', left: '50%', bottom: '14px', transform: 'translateX(-50%)', zIndex: '2147483646', display: 'flex',
    gap: '14px', alignItems: 'center', width: 'max-content', maxWidth: '94vw', padding: '12px 16px', borderRadius: '10px', background: '#1f3a5f',
    color: '#fff', font: '15px/1.4 Calibri, sans-serif', boxShadow: '0 8px 30px rgba(0,0,0,.35)' });
  const texte = el('div', { maxWidth: '520px' });
  texte.append(el('strong', { display: 'block' }, cas.numero + ' : ' + cas.scenario), el('span', {}, 'À montrer : ' + cas.attendu));
  const montrer = bouton('montrer', 'Montrer le résultat attendu', '#b8560f');
  const absent = bouton('absent', "Il n'est pas affiché", '#56657a');
  const finir = bouton('terminer', 'Terminer', '#3c7418');
  const saisie = el('input', { display: 'none', font: '15px Calibri, sans-serif', padding: '8px 10px', border: '0', borderRadius: '6px', width: '260px', color: '#1c2b3d', background: '#fff' });
  saisie.setAttribute('aria-label', 'Novelia QA : texte absent');
  saisie.placeholder = "Texte qui devrait s'afficher";
  const actualiser = (n) => {
    finir.disabled = !n; finir.style.opacity = n ? '1' : '.45';
    finir.textContent = n ? 'Terminer (' + n + ' vérifié' + (n > 1 ? 's' : '') + ')' : 'Terminer';
    if (montrer.dataset.n !== String(n)) { montrer.dataset.n = n; montrer.textContent = n ? 'Montrer un autre résultat' : 'Montrer le résultat attendu'; }
  };
  montrer.onclick = () => { montrer.textContent = 'Clique sur le texte, puis sur ✓'; window.__pw_recorderSetMode('assertingText'); };
  finir.onclick = () => window.noveliaQA_terminer();
  // Application en erreur : le résultat attendu n'est pas à l'écran, l'utilisateur l'écrit
  absent.onclick = () => {
    if (saisie.style.display === 'none') { saisie.style.display = ''; montrer.style.display = 'none'; absent.textContent = 'Ajouter'; saisie.focus(); return; }
    const voulu = saisie.value.trim();
    if (!voulu) return saisie.focus();
    window.noveliaQA_absent(voulu);
    saisie.value = ''; saisie.style.display = 'none'; montrer.style.display = ''; absent.textContent = "Il n'est pas affiché";
  };
  barre.append(texte, montrer, saisie, absent, finir);
  window.__noveliaQA = actualiser;
  actualiser(0);
  const poser = () => document.documentElement.append(barre);
  document.readyState === 'loading' ? document.addEventListener('DOMContentLoaded', poser) : poser();
}
"""


class Enregistrement:
    """Reçoit chaque action au moment où elle est jouée."""

    def __init__(self):
        self.actions: list[dict] = []
        self.fini = False

    def action_added(self, page, action, code):
        if MARQUE in (action.get("selector") or ""):
            return
        self.actions.append({"nom": action.get("name"), "code": code})

    def action_updated(self, page, action, code):
        if self.actions and MARQUE not in (action.get("selector") or ""):
            self.actions[-1] = {"nom": action.get("name"), "code": code}

    def signal_added(self, page, signal, code):
        if code and self.actions and MARQUE not in code:  # l'action a ouvert un onglet, un téléchargement…
            self.actions[-1]["code"] = code

    def ajouter_absent(self, texte: str):
        self.actions.append({"nom": "assertAbsent",
                             "code": f'expect(page.locator("body")).to_contain_text({texte[:300]!r}, use_inner_text=True)'})

    @property
    def verifications(self) -> int:
        return sum(a["nom"].startswith("assert") for a in self.actions)


def attendre_fin(context, enregistrement: Enregistrement):
    """Rend la main quand l'utilisateur clique sur « Terminer » ou ferme Chrome."""
    limite, annoncees = time.monotonic() + DUREE_MAX, 0
    while not enregistrement.fini and context.pages and time.monotonic() < limite:
        for page in context.pages:
            try:
                page.evaluate("n => window.__noveliaQA && window.__noveliaQA(n)", enregistrement.verifications)
            except Exception:  # page en train de changer
                pass
        if context.pages:
            context.pages[0].wait_for_timeout(250)
        if len(enregistrement.actions) != annoncees:
            annoncees = len(enregistrement.actions)
            print(f"{annoncees} étape(s) enregistrée(s), {enregistrement.verifications} résultat(s) montré(s)", flush=True)


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args):
    return {**browser_type_launch_args, "args": [*browser_type_launch_args.get("args", []), "--start-maximized"]}


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args):
    # Taille de la fenêtre réelle : sinon la barre peut tomber hors d'un petit écran
    return {**{k: v for k, v in browser_context_args.items() if k != "viewport"}, "no_viewport": True}


@pytest.mark.skipif(not DOSSIER, reason="réservé à l'enregistrement")
def test_enregistrer(page_connectee, context):
    dossier = pathlib.Path(DOSSIER)
    cas = json.loads((dossier / "cahier.json").read_text(encoding="utf-8"))[0]
    enregistrement = Enregistrement()
    page = page_connectee
    try:
        context.expose_binding("noveliaQA_terminer", lambda source: setattr(enregistrement, "fini", True))
        context.expose_binding("noveliaQA_absent", lambda source, texte: enregistrement.ajouter_absent(str(texte)))
        # Fonction interne de Playwright (version figée dans requirements.txt)
        page._sync(context._impl_obj._start_recording({"language": "python"}, enregistrement))
        context.add_init_script(f"({BARRE})({json.dumps(cas)})")
        page.evaluate(f"({BARRE})({json.dumps(cas)})")
        print("À toi de jouer dans Chrome.", flush=True)
        attendre_fin(context, enregistrement)
        if context.pages:
            page._sync(context._impl_obj._stop_recording())
    except Exception as e:
        # Chrome fermé à la main : ce qui a été joué est gardé
        if "closed" not in str(e).lower():
            raise
    finally:
        (dossier / "enregistrement.json").write_text(
            json.dumps(enregistrement.actions, ensure_ascii=False, indent=1), encoding="utf-8")
