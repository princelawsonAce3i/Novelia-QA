'use client';

import { useState, type FormEvent } from 'react';
import { Alerte, Fenetre } from '@/components/ui';
import { api } from '@/services/api';
import type { Profil, ProfilSaisi } from '@/types';

const TEXTES = ['nom', 'url', 'login_url', 'utilisateur', 'mot_de_passe', 'sel_user', 'sel_pass', 'sel_submit', 'post_lecture',
  'texte_chargement', 'erreurs_connues', 'ecritures_interdites', 'modele_ia', 'regles_metier'] as const;

function lireFormulaire(f: HTMLFormElement): ProfilSaisi {
  const d = new FormData(f);
  const texte = (cle: string) => String(d.get(cle) ?? '').trim();
  return {
    ...(Object.fromEntries(TEXTES.map((c) => [c, c === 'mot_de_passe' ? String(d.get(c) ?? '') : texte(c)])) as Record<(typeof TEXTES)[number], string>),
    pack: texte('pack') as Profil['pack'],
    mode: texte('mode') as Profil['mode'],
    agent_ia: texte('agent_ia') as Profil['agent_ia'],
    lenteur: Number(texte('lenteur') || 0),
    verrou: d.has('verrou'),
    environnement_test: d.has('environnement_test'),
  };
}

export function FormulaireProfil({ profil, fermer, enregistre }: {
  profil: Profil | null; fermer: () => void; enregistre: () => void;
}) {
  const [erreur, setErreur] = useState('');
  const [occupe, setOccupe] = useState(false);
  const [envTest, setEnvTest] = useState(!!profil?.environnement_test);
  const [verrou, setVerrou] = useState(profil ? !!profil.verrou : true);

  async function soumettre(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const saisie = lireFormulaire(e.currentTarget);
    // Case désactivée = absente du formulaire : hors environnement de test, le verrou est toujours actif
    saisie.verrou = !envTest || verrou;
    setOccupe(true);
    try {
      await api.enregistrerProfil(profil?.id ?? null, saisie);
      enregistre();
    } catch (x) {
      setErreur((x as Error).message);
      setOccupe(false);
    }
  }

  const v = (cle: keyof Profil) => String(profil?.[cle] ?? '');
  return (
    <Fenetre titre={profil ? `Modifier ${profil.nom}` : 'Nouvelle application'} large fermer={fermer}>
      <form onSubmit={soumettre}>
        <div className="corps grille-form">
          <label>Nom<input name="nom" required defaultValue={v('nom')} placeholder="Epaiement recette" autoFocus /></label>
          <label>Adresse de l&apos;application
            <input name="url" type="url" required defaultValue={v('url')} placeholder="https://192.168.1.94" /></label>
          <label>Utilisateur<input name="utilisateur" autoComplete="off" defaultValue={v('utilisateur')} /></label>
          <label>Mot de passe
            <input name="mot_de_passe" type="password" autoComplete="new-password" />
            <small>{profil ? "Laisse vide pour garder l'actuel." : 'Chiffré sur ce PC, jamais réaffiché.'}</small></label>

          <label className="plein">Règles métier
            <textarea name="regles_metier" rows={5} maxLength={8000} defaultValue={v('regles_metier')}
              placeholder={"Le plafond journalier doit être supérieur ou égal au montant max par transfert.\nLe total affiché en bas d'une liste est égal à la somme des lignes."} />
            <small>Une règle par ligne, en phrases simples. L&apos;IA écrit un test pour chacune.</small></label>

          <fieldset className="plein">
            <legend>Protection du site</legend>
            <label className="case"><input type="checkbox" name="environnement_test" checked={envTest}
              onChange={(e) => setEnvTest(e.target.checked)} /> C&apos;est un environnement de test</label>
            <label className="case"><input type="checkbox" name="verrou" checked={!envTest || verrou} disabled={!envTest}
              onChange={(e) => setVerrou(e.target.checked)} /> Verrou lecture seule : rien n&apos;est enregistré sur le site</label>
            <small>Le verrou ne peut être retiré que sur un environnement de test.</small>
          </fieldset>

          <details className="plein">
            <summary>Options avancées</summary>
            <div className="grille-form">
              <label>Mode de test
                <select name="mode" defaultValue={v('mode') || 'auto'}>
                  <option value="auto">Auto (règles, puis IA si besoin)</option>
                  <option value="regles">Règles uniquement, sans IA</option>
                  <option value="ia">IA à chaque lancement</option>
                </select></label>
              <label>Tests à jouer
                <select name="pack" defaultValue={v('pack') || 'generique'}>
                  <option value="generique">Génériques (toute application)</option>
                  <option value="novelia">Génériques et tests Novelia</option>
                </select></label>
              <label>Agent IA
                <select name="agent_ia" defaultValue={v('agent_ia') || 'opencode'}>
                  <option value="opencode">OpenCode</option>
                  <option value="claude">API Claude</option>
                </select></label>
              <label>Modèle IA<input name="modele_ia" defaultValue={v('modele_ia')} placeholder="anthropic/claude-sonnet-5-5" />
                <small>Vide : modèle par défaut de l&apos;agent.</small></label>
              <label>Lenteur des actions (ms)
                <input name="lenteur" type="number" min={0} max={5000} defaultValue={profil?.lenteur ?? 300} /></label>
              <label>Adresse de connexion<input name="login_url" defaultValue={v('login_url')} />
                <small>Vide : adresse de l&apos;application.</small></label>
              <label>Sélecteur identifiant<input name="sel_user" defaultValue={v('sel_user')} placeholder="#name" />
                <small>Vide : détection automatique.</small></label>
              <label>Sélecteur mot de passe<input name="sel_pass" defaultValue={v('sel_pass')} placeholder="#pass" /></label>
              <label>Sélecteur bouton de connexion<input name="sel_submit" defaultValue={v('sel_submit')} placeholder="#connexion" /></label>
              <label>Textes de chargement<input name="texte_chargement" defaultValue={v('texte_chargement')} placeholder="Traitement en cours" />
                <small>Séparés par des virgules.</small></label>
              <label className="plein">Recherches autorisées (POST de lecture)
                <input name="post_lecture" defaultValue={v('post_lecture')} placeholder="/api/stats/" />
                <small>Morceaux d&apos;adresse séparés par des virgules. Le verrou les laisse passer.</small></label>
              <label className="plein">Écritures toujours interdites
                <input name="ecritures_interdites" defaultValue={v('ecritures_interdites')} placeholder="/paiements/valider" />
                <small>Bloquées même sans verrou, par exemple la validation d&apos;un paiement.</small></label>
              <label className="plein">Anomalies déjà connues<input name="erreurs_connues" defaultValue={v('erreurs_connues')} />
                <small>Signalées dans les résultats, sans faire échouer les tests.</small></label>
            </div>
          </details>
          <div className="plein"><Alerte>{erreur}</Alerte></div>
        </div>
        <footer>
          <button type="button" className="bouton" onClick={fermer}>Annuler</button>
          <button type="submit" className="bouton principal" disabled={occupe}>Enregistrer</button>
        </footer>
      </form>
    </Fenetre>
  );
}
