'use client';

import { useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { ClipboardList, Compass, Lock, LockOpen, Pencil, Play, Plus, Sparkles, Trash2 } from 'lucide-react';
import { Chiffres } from '@/components/Compteur';
import { Alerte, BoutonsRapport, Chargement, Confirmation, Entete, Etiquette, Vide } from '@/components/ui';
import { FormulaireProfil } from '@/features/FormulaireProfil';
import { useDonnees } from '@/hooks/useDonnees';
import { api } from '@/services/api';
import type { CasDeTest, Execution, Profil } from '@/types';
import { bilan, dateHeure, estActive, TYPES } from '@/utils/format';

type Ouverte = { vue: 'formulaire' | 'supprimer' | 'generer'; profil: Profil | null } | null;

export function Applications() {
  const router = useRouter();
  const { donnees, erreur, relire } = useDonnees(
    async () => {
      const profils = await api.profils();
      const cahiers = await Promise.all(profils.map((p) => api.cahier(p.id).catch(() => ({ donnees: '', cas: [] }))));
      return { profils, executions: await api.executions(), cahiers: Object.fromEntries(profils.map((p, i) => [p.id, cahiers[i].cas])) };
    }, 5000);
  const [ouverte, setOuverte] = useState<Ouverte>(null);
  const [echec, setEchec] = useState('');
  const [occupe, setOccupe] = useState(false);

  async function agir(action: () => Promise<number | null | void>) {
    setOccupe(true);
    setEchec('');
    try {
      const id = await action();
      setOuverte(null);
      if (id) router.push(`/execution/?id=${id}`);
      else relire();
    } catch (e) {
      setOuverte(null);
      setEchec((e as Error).message);
    } finally {
      setOccupe(false);
    }
  }

  const profil = ouverte?.profil;
  return (
    <>
      <Entete titre="Applications" texte="Choisis une application, lance le test, puis lis le rapport.">
        <button type="button" className="bouton principal" onClick={() => setOuverte({ vue: 'formulaire', profil: null })}>
          <Plus aria-hidden /> Ajouter une application</button>
      </Entete>
      <Alerte>{echec || erreur}</Alerte>
      {!donnees && !erreur && <Chargement />}
      {!!donnees?.profils.length && <Tableau donnees={donnees} />}
      {donnees?.profils.length === 0 && (
        <Vide titre="Aucune application">
          <p>Ajoute la première avec son adresse et un compte de test.</p>
        </Vide>
      )}
      <ul className="applications">
        {donnees?.profils.map((p) => (
          <li key={p.id} className="carte">
            <div className="carte-titre">
              <div>
                <h2>{p.nom}</h2>
                <p>{p.url}</p>
              </div>
              <div className="actions">
              {p.verrou
                ? <Etiquette ton="ok"><Lock aria-hidden /> Lecture seule</Etiquette>
                : <Etiquette ton="alerte"><LockOpen aria-hidden /> Écritures permises</Etiquette>}
              <button type="button" className="icone" aria-label={`Modifier ${p.nom}`} title="Modifier"
                onClick={() => setOuverte({ vue: 'formulaire', profil: p })}><Pencil aria-hidden /></button>
              <button type="button" className="icone" aria-label={`Supprimer ${p.nom}`} title="Supprimer"
                onClick={() => setOuverte({ vue: 'supprimer', profil: p })}><Trash2 aria-hidden /></button>
              </div>
            </div>
            <DernierResultat execution={donnees.executions.find((e) => e.profil_id === p.id)} />
            {!!donnees.cahiers[p.id]?.length && (
              <p className="cahier-resume">
                <ClipboardList aria-hidden /> {donnees.cahiers[p.id].length} cas au cahier de test,{' '}
                {donnees.cahiers[p.id].filter((c) => c.en_place).length} déjà automatisé(s)
              </p>
            )}
            <div className="actions">
              <button type="button" className="bouton principal" disabled={occupe}
                onClick={() => agir(async () => (await api.lancer(p.id)).id)}><Play aria-hidden /> Lancer le test</button>
              <button type="button" className="bouton" disabled={occupe} title="Parcourt le site et dresse la carte des écrans"
                onClick={() => agir(async () => (await api.decouvrir(p.id)).id)}><Compass aria-hidden /> Découvrir</button>
              <button type="button" className="bouton" disabled={occupe} title="L'IA explore le site et propose des tests métier"
                onClick={() => setOuverte({ vue: 'generer', profil: p })}><Sparkles aria-hidden /> Générer avec l&apos;IA</button>
              <Link className="bouton" href={`/cahier/?id=${p.id}`}><ClipboardList aria-hidden /> Cahier de test</Link>
            </div>
          </li>
        ))}
      </ul>

      {ouverte?.vue === 'formulaire' && (
        <FormulaireProfil profil={ouverte.profil} fermer={() => setOuverte(null)} enregistre={() => { setOuverte(null); relire(); }} />
      )}
      {ouverte?.vue === 'supprimer' && profil && (
        <Confirmation titre={`Supprimer ${profil.nom} ?`} action="Supprimer" danger occupe={occupe} fermer={() => setOuverte(null)}
          valider={() => agir(() => api.supprimerProfil(profil.id))}
          texte={<p>Ses réglages, ses règles métier, son cahier de test et son mot de passe seront effacés. Ses rapports restent dans l&apos;historique.</p>} />
      )}
      {ouverte?.vue === 'generer' && profil && (
        <Confirmation titre={`Générer des tests pour ${profil.nom}`} action="Générer" occupe={occupe} fermer={() => setOuverte(null)}
          valider={() => agir(async () => (await api.generer(profil.id)).execution_id)}
          texte={<>
            <p>L&apos;agent {profil.agent_ia === 'claude' ? 'Claude' : 'OpenCode'} va explorer l&apos;application dans Chrome et écrire des tests. Tu pourras les essayer avant de les accepter.</p>
            <p><strong>Le contenu des écrans est envoyé au fournisseur de l&apos;IA.</strong> Vérifie que c&apos;est permis pour cette application.</p>
            <p>{profil.verrou ? "Le verrou reste actif : rien n'est enregistré sur le site." : 'Le verrou est levé : des données de test peuvent être créées.'}
              {!profil.regles_metier && " Aucune règle métier n'est renseignée : l'IA ne pourra faire que des hypothèses."}</p>
          </>} />
      )}
    </>
  );
}

function Tableau({ donnees }: { donnees: { profils: Profil[]; executions: Execution[]; cahiers: Record<number, CasDeTest[]> } }) {
  const cas = Object.values(donnees.cahiers).flat();
  const termines = donnees.executions.filter((e) => !estActive(e) && e.type !== 'generation_ia');
  const conformes = termines.filter((e) => e.verdict?.couleur === 'vert').length;
  return (
    <Chiffres tuiles={[
      { valeur: donnees.profils.length, texte: donnees.profils.length > 1 ? 'applications suivies' : 'application suivie', ton: 'bleu' },
      { valeur: cas.length, texte: 'cas au cahier de test', ton: 'marine' },
      { valeur: cas.filter((c) => c.en_place).length, texte: 'cas automatisés', ton: 'vert', detail: 'rejoués à chaque test' },
      { valeur: termines.length, texte: 'tests réalisés', ton: 'orange', detail: termines.length ? `${conformes} sans problème` : 'aucun pour l’instant' },
    ]} />
  );
}

function DernierResultat({ execution }: { execution?: Execution }) {
  if (!execution) return <p className="dernier">Jamais testée.</p>;
  const [texte, ton] = bilan(execution);
  return (
    <div className="dernier">
      <div>
        <Etiquette ton={ton}>{texte}</Etiquette>
        <Link href={`/execution/?id=${execution.id}`}>{TYPES[execution.type]} n° {execution.id}, {dateHeure(execution.debut)}</Link>
      </div>
      {!estActive(execution) && <div className="actions"><BoutonsRapport execution={execution} /></div>}
    </div>
  );
}
