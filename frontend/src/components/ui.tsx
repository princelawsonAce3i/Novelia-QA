'use client';

import { useEffect, useRef, type ReactNode } from 'react';
import { FileDown, FileText, X } from 'lucide-react';
import type { Execution } from '@/types';
import type { Ton } from '@/utils/format';

export function Etiquette({ ton, children }: { ton: Ton; children: ReactNode }) {
  return <span className={`etiquette ${ton}`}>{children}</span>;
}

export function Entete({ titre, texte, children }: { titre: string; texte?: string; children?: ReactNode }) {
  return (
    <header className="entete">
      <div>
        <h1>{titre}</h1>
        {texte && <p>{texte}</p>}
      </div>
      {children && <div className="actions">{children}</div>}
    </header>
  );
}

export function Alerte({ children }: { children: ReactNode }) {
  return children ? <p className="alerte" role="alert">{children}</p> : null;
}

export function Vide({ titre, children }: { titre: string; children?: ReactNode }) {
  return (
    <div className="vide">
      <strong>{titre}</strong>
      {children}
    </div>
  );
}

export function Chargement() {
  return <div className="chargement" role="status" aria-label="Chargement" />;
}

export function BoutonsRapport({ execution, principal }: { execution: Execution; principal?: boolean }) {
  if (!execution.rapport) return null;
  return (
    <>
      <a className={`bouton ${principal ? 'principal' : ''}`} href={execution.rapport.page} target="_blank" rel="noreferrer">
        <FileText aria-hidden /> Voir le rapport
      </a>
      <a className="bouton" href={execution.rapport.pdf} aria-label={`Télécharger le PDF du rapport ${execution.id}`}>
        <FileDown aria-hidden /> PDF
      </a>
    </>
  );
}

export function Fenetre({ titre, large, fermer, children }: {
  titre: string; large?: boolean; fermer: () => void; children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (d && !d.open) d.showModal();
  }, []);
  return (
    <dialog ref={ref} className={large ? 'large' : ''} aria-label={titre}
      onCancel={(e) => { e.preventDefault(); fermer(); }}>
      <header>
        <h2>{titre}</h2>
        <button type="button" className="icone" onClick={fermer} aria-label="Fermer"><X aria-hidden /></button>
      </header>
      {children}
    </dialog>
  );
}

export function Confirmation({ titre, texte, action, danger, occupe, fermer, valider }: {
  titre: string; texte: ReactNode; action: string; danger?: boolean; occupe?: boolean; fermer: () => void; valider: () => void;
}) {
  return (
    <Fenetre titre={titre} fermer={fermer}>
      <div className="corps">{texte}</div>
      <footer>
        <button type="button" className="bouton" onClick={fermer}>Annuler</button>
        <button type="button" className={`bouton ${danger ? 'danger' : 'principal'}`} onClick={valider} disabled={occupe}>{action}</button>
      </footer>
    </Fenetre>
  );
}
