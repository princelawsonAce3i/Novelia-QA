import { Suspense } from 'react';
import { Chargement } from '@/components/ui';
import { Reglages } from '@/features/Reglages';

export const metadata = { title: 'Réglages | Novelia QA' };

export default function Page() {
  return (
    <Suspense fallback={<Chargement />}>
      <Reglages />
    </Suspense>
  );
}
