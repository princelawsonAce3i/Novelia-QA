'use client';

import Image from 'next/image';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { AppWindow, FileText, KeyRound, Sparkles } from 'lucide-react';

const PAGES = [
  { href: '/', nom: 'Applications', Icone: AppWindow, aussi: [] as string[] },
  { href: '/executions/', nom: 'Rapports', Icone: FileText, aussi: ['/execution/'] },
  { href: '/propositions/', nom: 'Tests proposés', Icone: Sparkles, aussi: [] as string[] },
  { href: '/reglages/', nom: 'Réglages', Icone: KeyRound, aussi: [] as string[] },
];

export function Navigation() {
  const chemin = usePathname().replace(/\/?$/, '/');
  return (
    <aside className="navigation">
      <Link href="/" className="marque">
        <span className="logo"><Image src="/logo-ace3i.png" alt="ACE3I Africa" width={44} height={44} priority /></span>
        <span>Novelia QA</span>
      </Link>
      <nav aria-label="Menu principal">
        {PAGES.map(({ href, nom, Icone, aussi }) => (
          <Link key={href} href={href} aria-current={chemin === href || aussi.includes(chemin) ? 'page' : undefined}>
            <Icone aria-hidden /> {nom}
          </Link>
        ))}
      </nav>
      <p className="pied-menu">ACE3I Africa<br /><span>Tests automatiques des applications</span></p>
    </aside>
  );
}
