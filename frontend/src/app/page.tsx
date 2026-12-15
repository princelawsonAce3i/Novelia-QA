import { Suspense } from 'react';
import { Chargement } from '@/components/ui';
import { Applications } from '@/features/Applications';

export const metadata = { title: 'Applications | Novelia QA' };

export default function Page() {
  return (
    <Suspense fallback={<Chargement />}>
      <Applications />
    </Suspense>
  );
}
