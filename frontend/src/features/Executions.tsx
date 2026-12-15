'use client';

import Link from 'next/link';
import { Alerte, BoutonsRapport, Chargement, Entete, Etiquette, Vide } from '@/components/ui';
import { useDonnees } from '@/hooks/useDonnees';
import { api } from '@/services/api';
import { bilan, dateHeure, duree, TYPES } from '@/utils/format';

export function Executions() {
  const { donnees, erreur } = useDonnees(api.executions, 5000);
  return (
    <>
      <Entete titre="Rapports" texte="Tous les tests joués, du plus récent au plus ancien." />
      <Alerte>{erreur}</Alerte>
      {!donnees && !erreur && <Chargement />}
      {donnees?.length === 0 && (
        <Vide titre="Aucun rapport pour l'instant">
          <p>Lance un test depuis la page <Link href="/">Applications</Link> : son rapport arrivera ici.</p>
        </Vide>
      )}
      {!!donnees?.length && (
        <div className="carte tableau">
          <table>
            <thead><tr><th>N°</th><th>Application</th><th>Date</th><th>Durée</th><th>Résultat</th><th><span className="cache">Rapport</span></th></tr></thead>
            <tbody>
              {donnees.map((e) => {
                const [texte, ton] = bilan(e);
                return (
                  <tr key={e.id}>
                    <td><Link href={`/execution/?id=${e.id}`}>{e.id}</Link></td>
                    <td><strong>{e.profil_nom}</strong><small>{TYPES[e.type]}</small></td>
                    <td className="ligne">{dateHeure(e.debut)}</td>
                    <td className="ligne">{duree(e)}</td>
                    <td><Etiquette ton={ton}>{texte}</Etiquette></td>
                    <td><div className="actions"><BoutonsRapport execution={e} /></div></td>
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
