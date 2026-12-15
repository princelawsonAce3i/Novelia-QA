/** Seul point de contact avec le backend. */
import type { CasDeTest, Execution, PageExploree, Profil, ProfilSaisi, Proposition, PropositionDetail } from '@/types';

type CahierDeTest = { donnees: string; cas: CasDeTest[] };

async function appeler<T>(url: string, methode = 'GET', corps?: unknown): Promise<T> {
  let reponse: Response;
  try {
    reponse = await fetch(url, {
      method: methode,
      headers: corps ? { 'Content-Type': corps instanceof Blob ? 'application/octet-stream' : 'application/json' } : undefined,
      body: corps instanceof Blob ? corps : corps ? JSON.stringify(corps) : undefined,
    });
  } catch {
    throw new Error("Le serveur Novelia QA ne répond pas. Vérifie qu'il est démarré.");
  }
  if (!reponse.ok) throw new Error(await messageErreur(reponse));
  return reponse.status === 204 ? (undefined as T) : reponse.json();
}

async function messageErreur(reponse: Response): Promise<string> {
  try {
    const { detail } = await reponse.json();
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) return detail.map((d) => `${d.loc?.at(-1) ?? 'champ'} : ${d.msg}`).join(' ; ');
  } catch {
    // réponse sans JSON : message générique ci-dessous
  }
  return `Le serveur a refusé la demande (erreur ${reponse.status}).`;
}

export const api = {
  profils: () => appeler<Profil[]>('/api/profils'),
  enregistrerProfil: (id: number | null, p: ProfilSaisi) =>
    appeler<Profil>(id ? `/api/profils/${id}` : '/api/profils', id ? 'PUT' : 'POST', p),
  supprimerProfil: (id: number) => appeler<void>(`/api/profils/${id}`, 'DELETE'),
  lancer: (id: number) => appeler<Execution>(`/api/profils/${id}/lancer`, 'POST'),
  decouvrir: (id: number) => appeler<Execution>(`/api/profils/${id}/decouvrir`, 'POST'),
  generer: (id: number) => appeler<Proposition>(`/api/profils/${id}/generer`, 'POST'),

  profil: (id: number) => appeler<Profil>(`/api/profils/${id}`),
  cahier: (id: number) => appeler<CahierDeTest>(`/api/profils/${id}/cahier`),
  lireCahier: (id: number, nom: string, contenu: Blob) =>
    appeler<{ cas: CasDeTest[] }>(`/api/profils/${id}/cahier/lire?nom=${encodeURIComponent(nom)}`, 'POST', contenu),
  enregistrerCahier: (id: number, c: CahierDeTest) => appeler<CahierDeTest>(`/api/profils/${id}/cahier`, 'PUT', c),
  enregistrerCas: (id: number, numero: string) => appeler<Execution>(`/api/profils/${id}/cahier/enregistrer`, 'POST', { numero }),
  genererCahier: (id: number, numeros: string[]) => appeler<Proposition>(`/api/profils/${id}/cahier/generer`, 'POST', { numeros }),

  executions: () => appeler<Execution[]>('/api/executions'),
  execution: (id: number) => appeler<Execution>(`/api/executions/${id}`),
  pagesExplorees: (url: string) => appeler<PageExploree[]>(url),

  propositions: () => appeler<Proposition[]>('/api/propositions'),
  proposition: (id: number) => appeler<PropositionDetail>(`/api/propositions/${id}`),
  essayer: (id: number) => appeler<Execution>(`/api/propositions/${id}/essayer`, 'POST'),
  accepter: (id: number) => appeler<{ fichiers: string[] }>(`/api/propositions/${id}/accepter`, 'POST'),
  rejeter: (id: number) => appeler<unknown>(`/api/propositions/${id}/rejeter`, 'POST'),

  secrets: () => appeler<{ secrets: Record<string, boolean> }>('/api/parametres'),
  definirSecret: (cle: string, valeur: string) => appeler<unknown>('/api/parametres', 'PUT', { cle, valeur }),
};
