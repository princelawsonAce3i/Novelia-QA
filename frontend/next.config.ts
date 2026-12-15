import type { NextConfig } from 'next';
import { PHASE_DEVELOPMENT_SERVER } from 'next/constants';

const BACKEND = 'http://127.0.0.1:8800';

// En production : fichiers statiques (dossier out/) servis par le backend Python, sans serveur Node.
// En développement (npm run dev) : les appels à l'API sont relayés vers le backend.
export default function config(phase: string): NextConfig {
  const commun: NextConfig = {
    trailingSlash: true,
    images: { unoptimized: true },
    turbopack: { root: import.meta.dirname },
  };
  if (phase === PHASE_DEVELOPMENT_SERVER) {
    return {
      ...commun,
      skipTrailingSlashRedirect: true,
      rewrites: async () => [
        { source: '/api/:chemin*', destination: `${BACKEND}/api/:chemin*` },
        { source: '/rapports/:chemin*', destination: `${BACKEND}/rapports/:chemin*` },
      ],
    };
  }
  return { ...commun, output: 'export' };
}
