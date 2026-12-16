'use client';

import type { ReactNode } from 'react';
import { usePathname, useSearchParams } from 'next/navigation';
import { Suspense } from 'react';

function Contenu({ children }: { children: ReactNode }) {
  // Nouvelle clé à chaque page : l'animation d'entrée est rejouée
  const cle = usePathname() + '?' + useSearchParams().toString();
  return <div key={cle} className="page">{children}</div>;
}

export function Apparition({ children }: { children: ReactNode }) {
  return <Suspense fallback={<div className="page">{children}</div>}><Contenu>{children}</Contenu></Suspense>;
}
