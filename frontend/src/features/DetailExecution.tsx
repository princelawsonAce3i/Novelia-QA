'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Chiffres, Repartition } from '@/components/Compteur';
import { Alerte, BoutonsRapport, Chargement, Entete, Etiquette, Vide } from '@/components/ui';
import { useDonnees } from '@/hooks/useDonnees';
import { useJournal } from '@/hooks/useJournal';
import { api } from '@/services/api';
import type { Execution, PageExploree } from '@/types';
import { bilan, dateHeure, duree, estActive, TYPES } from '@/utils/format';

const RESULTATS = { ok: ['Conforme', 'ok'], ko: ['Non conforme', 'ko'], nv: ['Non vérifié', 'alerte'] } as const;

export function DetailExecution() {
  const id = Number(useSearchParams().get('id'));
  if (!id) return <Vide titre="Aucun test choisi"><p><Link href="/executions/">Voir tous les rapports</Link></p></Vide>;
  return <Detail key={id} id={id} />;
}

function Detail({ id }: { id: number }) {
  const { donnees: e, erreur, relire } = useDonnees(() => api.execution(id), 5000);
  const lignes = useJournal(id, relire);
  const [pages, setPages] = useState<PageExploree[]>([]);
  const exploration = e && !estActive(e) ? e.liens.exploration : undefined;
  useEffect(() => {
    if (exploration) api.pagesExplorees(exploration).then(setPages, () => setPages([]));
  }, [exploration]);

  if (!e) return erreur ? <Alerte>{erreur}</Alerte> : <Chargement />;
  const active = estActive(e);
  const [texte, ton] = bilan(e);
  return (
    <>
      <Entete titre={e.profil_nom} texte={[`${TYPES[e.type]} n° ${e.id}`, dateHeure(e.debut), duree(e)].filter(Boolean).join(', ')}>
        {!active && <BoutonsRapport execution={e} principal />}
        {e.type === 'enregistrement' && !active && <Link className="bouton" href={`/cahier/?id=${e.profil_id}`}>Retour au cahier</Link>}
        {e.proposition_id && !active && <Link className="bouton" href={`/propositions/?id=${e.proposition_id}`}>Voir les tests proposés</Link>}
      </Entete>
      <Alerte>{erreur}</Alerte>
      <section className={`bilan ${ton}`} aria-live="polite">
        <strong>{texte}</strong>
        <p>{active ? "Chrome s'ouvre sur ce PC pendant le test. Tu peux suivre l'avancement ci-dessous." : e.verdict?.texte || e.recommandation}</p>
      </section>

      {active && <div className="progression" aria-hidden><span /></div>}
      {!active && <Resultats e={e} />}

      {active && <Journal lignes={lignes} suivre />}

      {!!e.cahier?.length && (
        <section className="bloc">
          <h2>Cahier de test ({e.cahier.length} cas)</h2>
          <div className="carte tableau">
            <table>
              <thead><tr><th>N°</th><th>Scénario</th><th>Résultat attendu</th><th>Résultat</th></tr></thead>
              <tbody>
                {e.cahier.map((c) => (
                  <tr key={c.numero}>
                    <td className="ligne"><strong>{c.numero}</strong></td>
                    <td>{c.scenario}</td>
                    <td>{c.attendu}</td>
                    <td><Etiquette ton={RESULTATS[c.etat][1]}>{RESULTATS[c.etat][0]}</Etiquette>{c.detail && <small>{c.detail}</small>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {pages.length > 0 && (
        <section>
          <h2>Pages visitées ({pages.length})</h2>
          <ul className="pages">
            {[...pages].sort((a, b) => Number(b.etat === 'KO') - Number(a.etat === 'KO')).map((p) => (
              <li key={p.route}>
                <a href={`/rapports/${id}/${p.capture}`} target="_blank" rel="noreferrer" title={p.problemes.join('\n')}>
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={`/rapports/${id}/${p.capture}`} alt="" loading="lazy" />
                  <span>{p.route}</span>
                  <Etiquette ton={p.etat === 'OK' ? 'ok' : p.etat === 'KO' ? 'ko' : 'neutre'}>
                    {p.etat === 'OK' ? 'Sans problème' : p.etat === 'KO' ? 'Problème' : 'En partie'}</Etiquette>
                </a>
              </li>
            ))}
          </ul>
        </section>
      )}

      {!active && (
        <details className="carte technique">
          <summary>Détails techniques</summary>
          <p className="actions">
            {Object.entries(e.liens).map(([nom, url]) => <a key={nom} href={url} target="_blank" rel="noreferrer">{nom}</a>)}
          </p>
          {e.recommandation && <p>{e.recommandation}</p>}
          {e.details.map((d) => <div key={d.test} className="echec"><strong>{d.test}</strong><pre>{d.message}</pre></div>)}
          <Journal lignes={lignes} />
        </details>
      )}
    </>
  );
}

function Resultats({ e }: { e: Execution }) {
  const cas = e.cahier ?? [];
  const parts = cas.length
    ? [{ valeur: cas.filter((c) => c.etat === 'ok').length, texte: 'conformes', ton: 'vert' },
      { valeur: cas.filter((c) => c.etat === 'ko').length, texte: 'non conformes', ton: 'rouge' },
      { valeur: cas.filter((c) => c.etat === 'nv').length, texte: 'non vérifiés', ton: 'orange' }]
    : [{ valeur: e.reussis, texte: 'réussis', ton: 'vert' }, { valeur: e.echecs, texte: 'en échec', ton: 'rouge' },
      { valeur: e.ignores, texte: 'ignorés', ton: 'orange' }];
  if (e.type === 'generation_ia' || !parts.some((p) => p.valeur)) return null;
  // Chiffres du rapport : contrôles automatiques et cas du cahier, sans les zéros
  const tuiles = e.chiffres?.length
    ? e.chiffres.filter((c, i) => i < 2 || c.valeur)
    : parts.map((p) => ({ ...p, texte: `contrôles ${p.texte}` }));
  return (
    <section className="bloc">
      <Chiffres tuiles={tuiles} />
      <Repartition parts={e.chiffres?.length ? e.chiffres.filter((c) => ['vert', 'rouge', 'orange'].includes(c.ton)) : parts} />
    </section>
  );
}

function Journal({ lignes, suivre }: { lignes: string[]; suivre?: boolean }) {
  const ref = useRef<HTMLPreElement>(null);
  useEffect(() => {
    const j = ref.current;
    // Ne pas ramener en bas quelqu'un qui relit le début
    if (suivre && j && j.scrollHeight - j.scrollTop - j.clientHeight < 400) j.scrollTop = j.scrollHeight;
  }, [lignes, suivre]);
  return <pre ref={ref} className="journal" tabIndex={0} aria-label="Journal du test">{lignes.join('\n') || 'En attente du journal'}</pre>;
}
