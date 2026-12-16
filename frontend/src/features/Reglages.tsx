'use client';

import { useState, type FormEvent } from 'react';
import { Alerte, Chargement, Entete, Etiquette } from '@/components/ui';
import { useDonnees } from '@/hooks/useDonnees';
import { api } from '@/services/api';

const NOMS: Record<string, string> = { OPENCODE_API_KEY: 'OpenCode (Zen / Go)', ANTHROPIC_API_KEY: 'Anthropic', OPENAI_API_KEY: 'OpenAI', OPENROUTER_API_KEY: 'OpenRouter' };

export function Reglages() {
  const { donnees, erreur, relire } = useDonnees(api.secrets);
  const [echec, setEchec] = useState('');

  async function definir(cle: string, valeur: string) {
    try {
      await api.definirSecret(cle, valeur);
      setEchec('');
      relire();
    } catch (e) {
      setEchec((e as Error).message);
    }
  }

  function soumettre(e: FormEvent<HTMLFormElement>, cle: string) {
    e.preventDefault();
    const champ = e.currentTarget.elements.namedItem('valeur') as HTMLInputElement;
    if (champ.value) definir(cle, champ.value);
    champ.value = '';
  }

  return (
    <>
      <Entete titre="Réglages" texte="Clés des fournisseurs d'IA, chiffrées sur ce PC et jamais réaffichées." />
      <Alerte>{echec || erreur}</Alerte>
      {!donnees && !erreur && <Chargement />}
      {donnees && (
        <div className="carte cles">
          {Object.entries(donnees.secrets).map(([cle, presente]) => (
            <form key={cle} onSubmit={(e) => soumettre(e, cle)}>
              <label>
                <span>{NOMS[cle] ?? cle} <Etiquette ton={presente ? 'ok' : 'neutre'}>{presente ? 'Enregistrée' : 'Absente'}</Etiquette></span>
                <input name="valeur" type="password" autoComplete="off" placeholder={presente ? 'Remplacer la clé' : 'Coller la clé'} />
              </label>
              <button type="submit" className="bouton">Enregistrer</button>
              {presente && <button type="button" className="bouton danger" onClick={() => definir(cle, '')}>Effacer</button>}
            </form>
          ))}
          <p>OpenCode utilise aussi les fournisseurs configurés avec <code>opencode auth</code>. L&apos;agent Claude peut utiliser ta connexion Claude locale.</p>
        </div>
      )}
    </>
  );
}
