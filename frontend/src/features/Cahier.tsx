'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { ArrowLeft, CircleDot, ClipboardPaste, FileUp, Sparkles, Trash2 } from 'lucide-react';
import { Alerte, Chargement, Confirmation, Entete, Etiquette, Fenetre, Vide } from '@/components/ui';
import { api } from '@/services/api';
import type { CasDeTest, Profil } from '@/types';

const FORMATS = '.pdf,.docx,.xlsx,.xlsm,.csv,.txt';
type Ouverte = 'coller' | 'generer' | 'supprimer' | null;

export function Cahier() {
  const id = Number(useSearchParams().get('id'));
  if (!id) return <Vide titre="Aucune application choisie"><p><Link href="/">Voir les applications</Link></p></Vide>;
  return <Contenu key={id} id={id} />;
}

function Contenu({ id }: { id: number }) {
  const router = useRouter();
  const [profil, setProfil] = useState<Profil | null>(null);
  const [cas, setCas] = useState<CasDeTest[]>([]);
  const [donnees, setDonnees] = useState('');
  const [choisis, setChoisis] = useState<Set<string>>(new Set());
  const [ouverte, setOuverte] = useState<Ouverte>(null);
  const [aEnregistrer, setAEnregistrer] = useState<CasDeTest | null>(null);
  const [texte, setTexte] = useState('');
  const [message, setMessage] = useState('');
  const [echec, setEchec] = useState('');
  const [occupe, setOccupe] = useState(false);

  const agir = useCallback(async (action: () => Promise<void>) => {
    setOccupe(true);
    setEchec('');
    setMessage('');
    try {
      await action();
    } catch (e) {
      setEchec((e as Error).message);
    } finally {
      setOuverte(null);
      setAEnregistrer(null);
      setOccupe(false);
    }
  }, []);

  useEffect(() => {
    agir(async () => {
      const [p, c] = await Promise.all([api.profil(id), api.cahier(id)]);
      setProfil(p);
      setCas(c.cas);
      setDonnees(c.donnees);
    });
  }, [agir, id]);

  async function enregistrer(nouveaux: CasDeTest[]) {
    const c = await api.enregistrerCahier(id, { donnees, cas: nouveaux });
    setCas(c.cas);
  }

  /** Un cas déjà présent est mis à jour, les autres sont ajoutés à la suite. */
  const importer = (nom: string, contenu: Blob) => agir(async () => {
    const { cas: lus } = await api.lireCahier(id, nom, contenu);
    const parNumero = new Map(cas.map((c) => [c.numero, c]));
    lus.forEach((c) => parNumero.set(c.numero, c));
    await enregistrer([...parNumero.values()]);
    setTexte('');
    setMessage(`${lus.length} cas lus et enregistrés. Relis-les, puis enregistre-les un par un, ou coche-les pour l'IA.`);
  });

  /** Enregistre après une correction, quand on quitte le champ. */
  const corriger = (numero: string, champ: 'scenario' | 'attendu', valeur: string) => {
    const avant = cas.find((c) => c.numero === numero);
    if (!avant || avant[champ] === valeur.trim() || !valeur.trim()) return;
    agir(() => enregistrer(cas.map((c) => (c.numero === numero ? { ...c, [champ]: valeur.trim() } : c))));
  };

  const basculer = (numero: string) => {
    const suite = new Set(choisis);
    if (!suite.delete(numero)) suite.add(numero);
    setChoisis(suite);
  };

  const supprimer = () => agir(async () => {
    await enregistrer(cas.filter((c) => !choisis.has(c.numero)));
    setChoisis(new Set());
  });

  if (!profil) return echec ? <Alerte>{echec}</Alerte> : <Chargement />;
  const tous = cas.length > 0 && choisis.size === cas.length;
  return (
    <>
      <Link href="/" className="retour"><ArrowLeft aria-hidden /> Applications</Link>
      <Entete titre={`Cahier de test ${profil.nom}`}
        texte="Dépose ton cahier ou tes exigences, puis enregistre chaque cas en le jouant une fois, ou laisse l'IA l'écrire.">
        <button type="button" className="bouton" disabled={occupe} onClick={() => setOuverte('coller')}>
          <ClipboardPaste aria-hidden /> Coller du texte</button>
        <label className={`bouton fichier ${cas.length ? '' : 'principal'}`}>
          <FileUp aria-hidden /> Importer un fichier
          <input type="file" className="cache" accept={FORMATS} disabled={occupe}
            onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = '';
              if (f) importer(f.name, f);
            }} />
        </label>
      </Entete>
      <Alerte>{echec}</Alerte>
      <p role="status" className={message ? 'succes' : 'cache'}>{message}</p>

      {cas.length === 0 ? (
        <Vide titre="Aucun cas de test">
          <p>Importe un PDF, un Word, un Excel ou un CSV avec un tableau « Scénario » et « Résultat attendu ».</p>
          <p>Sans tableau, colle tes exigences ou tes règles métier : une par ligne.</p>
        </Vide>
      ) : (
        <>
          <label className="carte donnees">
            Données de test (facultatif)
            <small>Aide l&apos;IA à trouver les bonnes données. N&apos;y mets jamais de mot de passe.</small>
            <textarea rows={2} maxLength={8000} defaultValue={donnees} placeholder="Facture impayée : FAC202600001. Client désactivé : …"
              onChange={(e) => setDonnees(e.target.value)} onBlur={() => agir(() => enregistrer(cas))} />
          </label>
          <div className="barre">
            <strong>{choisis.size ? `${choisis.size} cas choisis sur ${cas.length}` : `${cas.length} cas, aucun choisi`}</strong>
            <span className="pousse" />
            <button type="button" className="bouton danger" disabled={!choisis.size || occupe} onClick={() => setOuverte('supprimer')}>
              <Trash2 aria-hidden /> Retirer</button>
            <button type="button" className="bouton principal" disabled={!choisis.size || occupe} onClick={() => setOuverte('generer')}>
              <Sparkles aria-hidden /> Écrire avec l&apos;IA</button>
          </div>
          <div className="carte tableau">
            <table className="cas">
              <thead>
                <tr>
                  <th><input type="checkbox" aria-label="Choisir tous les cas" checked={tous}
                    onChange={() => setChoisis(tous ? new Set() : new Set(cas.map((c) => c.numero)))} /></th>
                  <th>N°</th><th>Scénario</th><th>Résultat attendu</th><th>Sans IA</th>
                </tr>
              </thead>
              <tbody>
                {cas.map((c) => (
                  <tr key={c.numero}>
                    <td><input type="checkbox" aria-label={`Choisir ${c.numero}`} checked={choisis.has(c.numero)}
                      onChange={() => basculer(c.numero)} /></td>
                    <td className="ligne"><strong>{c.numero}</strong>{c.en_place && <Etiquette ton="ok">Test en place</Etiquette>}</td>
                    {(['scenario', 'attendu'] as const).map((champ) => (
                      <td key={champ}>
                        <textarea key={c[champ]} rows={1} maxLength={2000} defaultValue={c[champ]}
                          aria-label={`${champ === 'scenario' ? 'Scénario' : 'Résultat attendu'} de ${c.numero}`}
                          onBlur={(e) => corriger(c.numero, champ, e.target.value)} />
                      </td>
                    ))}
                    <td><button type="button" className="bouton" disabled={occupe} onClick={() => setAEnregistrer(c)}
                      aria-label={`Enregistrer ${c.numero}`}><CircleDot aria-hidden /> {c.en_place ? 'Refaire' : 'Enregistrer'}</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {aEnregistrer && (
        <Confirmation titre={`Enregistrer ${aEnregistrer.numero}`} action="Ouvrir Chrome" occupe={occupe}
          fermer={() => setAEnregistrer(null)}
          valider={() => agir(async () => {
            router.push(`/execution/?id=${(await api.enregistrerCas(id, aEnregistrer.numero)).id}`);
          })}
          texte={<>
            <ol className="etapes">
              <li>Chrome s&apos;ouvre sur ce PC, déjà connecté.</li>
              <li>Joue le cas normalement : <strong>{aEnregistrer.scenario}</strong></li>
              <li>Clique sur <strong>Montrer le résultat attendu</strong> dans la barre en bas, puis sur le texte à vérifier, puis sur ✓.</li>
              <li>S&apos;il n&apos;apparaît pas, c&apos;est une anomalie : clique sur <strong>Il n&apos;est pas affiché</strong> et écris le texte attendu.</li>
              <li>Clique sur <strong>Terminer</strong>. Le test est rejoué une fois pour contrôle.</li>
            </ol>
            <p>Rien n&apos;est envoyé à une IA. {profil.verrou
              ? "Le verrou reste actif : rien n'est enregistré sur le site."
              : 'Tes clics sont réels et seront rejoués à chaque test : ne valide pas de paiement.'}</p>
          </>} />
      )}
      {ouverte === 'coller' && (
        <Fenetre titre="Coller des exigences" large fermer={() => setOuverte(null)}>
          <div className="corps">
            <label>
              Une exigence ou un cas par ligne
              <small>Avec un numéro et un résultat attendu, sépare par « | ». Un tableau copié depuis Excel marche aussi.</small>
              <textarea rows={10} value={texte} onChange={(e) => setTexte(e.target.value)}
                placeholder={'CT-01 | Payer avec un solde insuffisant | Message ERR-PAI-008, aucun débit\nLe total de la page est égal à la somme des factures'} />
            </label>
          </div>
          <footer>
            <button type="button" className="bouton" onClick={() => setOuverte(null)}>Annuler</button>
            <button type="button" className="bouton principal" disabled={!texte.trim() || occupe}
              onClick={() => importer('texte.txt', new Blob([texte]))}>Ajouter</button>
          </footer>
        </Fenetre>
      )}
      {ouverte === 'supprimer' && (
        <Confirmation titre={`Retirer ${choisis.size} cas du cahier ?`} action="Retirer" danger occupe={occupe}
          fermer={() => setOuverte(null)} valider={supprimer}
          texte={<p>Les tests déjà acceptés pour ces cas continuent d&apos;être rejoués.</p>} />
      )}
      {ouverte === 'generer' && (
        <Confirmation titre={`Écrire les tests de ${choisis.size} cas`} action="Écrire les tests" occupe={occupe}
          fermer={() => setOuverte(null)}
          valider={() => agir(async () => {
            const p = await api.genererCahier(id, [...choisis]);
            router.push(`/execution/?id=${p.execution_id}`);
          })}
          texte={<>
            <p>L&apos;IA va jouer chaque cas dans Chrome et écrire un test. Tu pourras les essayer avant de les accepter.</p>
            <p><strong>Ces cas et le contenu des écrans sont envoyés au fournisseur de l&apos;IA.</strong> Vérifie que c&apos;est permis pour cette application.</p>
            <p>{profil.verrou
              ? "Le verrou reste actif : les cas qui enregistrent des données seront marqués « non vérifiés »."
              : 'Le verrou est levé : des données de test peuvent être créées.'} La validation finale d&apos;un paiement n&apos;est jamais jouée.</p>
            {choisis.size > 10 && <p>Pour un premier essai, 5 à 10 cas suffisent : c&apos;est plus rapide et moins coûteux.</p>}
          </>} />
      )}
    </>
  );
}
