import { Suspense } from 'react';
import { Chargement } from '@/components/ui';
import { Executions } from '@/features/Executions';

export const metadata = { title: 'Rapports | Novelia QA' };

export default function Page() {
  return (
    <Suspense fallback={<Chargement />}>
      <Executions />
    </Suspense>
  );
}
