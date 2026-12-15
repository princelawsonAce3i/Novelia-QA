import { Suspense } from 'react';
import { Chargement } from '@/components/ui';
import { Propositions } from '@/features/Propositions';

export const metadata = { title: 'Tests proposés | Novelia QA' };

export default function Page() {
  return (
    <Suspense fallback={<Chargement />}>
      <Propositions />
    </Suspense>
  );
}
