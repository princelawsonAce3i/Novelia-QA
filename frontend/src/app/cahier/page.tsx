import { Suspense } from 'react';
import { Chargement } from '@/components/ui';
import { Cahier } from '@/features/Cahier';

export const metadata = { title: 'Cahier de test | Novelia QA' };

export default function Page() {
  return (
    <Suspense fallback={<Chargement />}>
      <Cahier />
    </Suspense>
  );
}
