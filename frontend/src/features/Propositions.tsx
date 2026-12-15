'use client';

import { useState } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { ArrowLeft, Check, Play, X } from 'lucide-react';
import { Alerte, Chargement, Entete, Etiquette, Vide } from '@/components/ui';
import { useDonnees } from '@/hooks/useDonnees';
import { api } from '@/services/api';
import { dateHeure, STATUTS_PROPOSITION } from '@/utils/format';

export function Propositions() {
  const id = Number(useSearchParams().get('id'));
  return id ? <Detail key={id} id={id} /> : <Liste />;
}

function Liste() {
  const { donnees, erreur } = useDonnees(api.propositions, 5000);
  return (
    <>
      <Entete titre="Tests proposés" texte="Tests écrits par l'IA. Ils ne sont rejoués qu'après ton accord." />
      <Alerte>{erreur}</Alerte>
      {!donnees && !erreur && <Chargement />}
      {donnees?.length === 0 && (
        <Vide titre="Aucune proposition">
          <p>Utilise « Générer avec l&apos;IA » depuis la page <Link href="/">Applications</Link>.</p>
        </Vide>
      )}
      {!!donnees?.length && (
        <div className="carte tableau">
          <table>
            <thead><tr><th>N°</th><th>Application</th><th>Date</th><th>Origine</th><th>Statut</th></tr></thead>
            <tbody>
              {donnees.map((p) => {
                const [texte, ton] = STATUTS_PROPOSITION[p.statut];
                return (
                  <tr key={p.id}>
                    <td><Link href={`/propositions/?id=${p.id}`}>{p.id}</Link></td>
                    <td><strong>{p.profil_nom}</strong><small>{p.agent === 'claude' ? 'Claude' : 'OpenCode'}</small></td>
                    <td className="ligne">{dateHeure(p.creation)}</td>
                    <td>{p.raison}</td>
                    <td><Etiquette ton={ton}>{texte}</Etiquette></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function Detail({ id }: { id: number }) {
  const router = useRouter();
  const { donnees: p, erreur, relire } = useDonnees(() => api.proposition(id), 5000);
  const [message, setMessage] = useState('');
  const [echec, setEchec] = useState('');
  const [occupe, setOccupe] = useState(false);

  async function agir(action: () => Promise<string | void>) {
    setOccupe(true);
    setEchec('');
    try {
      setMessage((await action()) || '');
      relire();
    } catch (e) {
      setEchec((e as Error).message);
    } finally {
      setOccupe(false);
    }
  }

  if (!p) return erreur ? <Alerte>{erreur}</Alerte> : <Chargement />;
  const [texte, ton] = STATUTS_PROPOSITION[p.statut];
  const fichiers = Object.entries(p.fichiers);
  const bloquees = p.proxy?.requetes.filter((r) => r.decision === 'bloquée').length ?? 0;
  return (
    <>
      <Link href="/propositions/" className="retour"><ArrowLeft aria-hidden /> Toutes les propositions</Link>
      <Entete titre={`Proposition n° ${p.id}`} texte={`${p.profil_nom}, ${dateHeure(p.creation)}`}>
        {(p.statut === 'a_valider' || p.statut === 'acceptee') && (
          <button type="button" className="bouton" disabled={occupe}
            onClick={() => agir(async () => { router.push(`/execution/?id=${(await api.essayer(id)).id}`); })}><Play aria-hidden /> Essayer</button>
        )}
        {p.statut === 'a_valider' && (
          <>
            <button type="button" className="bouton" disabled={occupe}
              onClick={() => agir(async () => { await api.rejeter(id); })}><X aria-hidden /> Rejeter</button>
            <button type="button" className="bouton principal" disabled={occupe}
              onClick={() => agir(async () => `${(await api.accepter(id)).fichiers.length} fichier(s) ajouté(s). Ces tests seront rejoués à chaque lancement.`)}>
              <Check aria-hidden /> Accepter</button>
          </>
        )}
      </Entete>
      <Alerte>{echec || erreur}</Alerte>
      <section className={`bilan ${ton}`} aria-live="polite">
        <strong>{texte}</strong>
        <p>{message || `Origine : ${p.raison}.`}
          {p.proxy && ` Pendant l'exploration, ${bloquees} écriture(s) bloquée(s) par le verrou.`}</p>
        {p.execution_id && <Link href={`/execution/?id=${p.execution_id}`}>Voir le journal de l&apos;agent</Link>}
      </section>
      {p.cahier.length > 0 && p.statut !== 'en_cours' && (
        <div className="carte tableau">
          <table>
            <thead><tr><th>N°</th><th>Scénario</th><th>Résultat attendu</th><th>Test</th></tr></thead>
            <tbody>
              {p.cahier.map((c) => (
                <tr key={c.numero}>
                  <td className="ligne"><strong>{c.numero}</strong></td>
                  <td>{c.scenario}</td>
                  <td>{c.attendu}</td>
                  <td><Etiquette ton={c.ecrit ? 'ok' : 'alerte'}>{c.ecrit ? 'Écrit' : 'Pas de test'}</Etiquette>{!c.ecrit && <small>{c.raison}</small>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {fichiers.length === 0 && <Vide titre="Aucun fichier produit pour l'instant" />}
      {fichiers.sort(([a], [b]) => Number(b === 'plan.md') - Number(a === 'plan.md')).map(([nom, contenu]) => (
        <details key={nom} className="carte technique" open={nom === 'plan.md'}>
          <summary>{nom === 'plan.md' ? "Plan de test de l'IA" : nom}</summary>
          <pre>{contenu}</pre>
        </details>
      ))}
    </>
  );
}
