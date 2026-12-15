import type { Execution, StatutExecution, StatutProposition, TypeExecution } from '@/types';

export type Ton = 'ok' | 'ko' | 'alerte' | 'info' | 'neutre';

export const STATUTS: Record<StatutExecution, [string, Ton]> = {
  en_attente: ['En attente', 'neutre'],
  en_cours: ['En cours', 'info'],
  termine: ['Terminé', 'ok'],
  erreur: ['Erreur', 'ko'],
  interrompu: ['Interrompu', 'alerte'],
};

export const STATUTS_PROPOSITION: Record<StatutProposition, [string, Ton]> = {
  en_cours: ['Génération en cours', 'info'],
  a_valider: ['À valider', 'alerte'],
  acceptee: ['Acceptée', 'ok'],
  rejetee: ['Rejetée', 'neutre'],
  echec: ['Échec', 'ko'],
};

export const TYPES: Record<TypeExecution, string> = {
  tests: 'Test',
  decouverte: 'Découverte',
  generation_ia: 'Génération IA',
  essai: 'Essai IA',
  enregistrement: 'Enregistrement',
};

const TONS = { rouge: 'ko', orange: 'alerte', vert: 'ok', bleu: 'info', gris: 'neutre' } as const;

export const estActive = (e: Execution) => e.statut === 'en_cours' || e.statut === 'en_attente';

/** Ce que l'utilisateur doit retenir d'une exécution. */
export function bilan(e: Execution): [string, Ton] {
  if (e.verdict && !estActive(e)) return [e.verdict.titre, TONS[e.verdict.couleur]];
  return STATUTS[e.statut];
}

export function dateHeure(iso: string | null): string {
  if (!iso) return 'Pas encore démarré';
  return new Date(iso).toLocaleString('fr-FR', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
}

export function duree(e: Execution): string {
  const { debut, fin } = e;
  if (!debut || (!fin && !estActive(e))) return ''; // interrompu : durée inconnue
  const s = Math.max(0, Math.round(((fin ? new Date(fin) : new Date()).getTime() - new Date(debut).getTime()) / 1000));
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, '0')} s`;
}
