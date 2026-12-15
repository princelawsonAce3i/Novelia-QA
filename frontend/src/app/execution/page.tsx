import { Suspense } from 'react';
import { Chargement } from '@/components/ui';
import { DetailExecution } from '@/features/DetailExecution';

export const metadata = { title: 'Résultat du test | Novelia QA' };

export default function Page() {
  return (
    <Suspense fallback={<Chargement />}>
      <DetailExecution />
    </Suspense>
  );
}
