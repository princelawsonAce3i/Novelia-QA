import type { Metadata } from 'next';
import type { ReactNode } from 'react';
import { Apparition } from '@/components/Apparition';
import { Navigation } from '@/components/Navigation';
import '@/styles/novelia.css';

export const metadata: Metadata = {
  title: 'Novelia QA',
  description: 'Tests automatiques des applications ACE3I',
};

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="fr">
      <body>
        <a className="evitement" href="#contenu">Aller au contenu</a>
        <Navigation />
        <main id="contenu"><Apparition>{children}</Apparition></main>
      </body>
    </html>
  );
}
