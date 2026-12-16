/** Données échangées avec le backend (voir backend/qa_service/validators.py). */
export type Profil = {
  id: number;
  nom: string;
  url: string;
  login_url: string;
  utilisateur: string;
  mot_de_passe: string; // « •••• » si enregistré, jamais la vraie valeur
  sel_user: string;
  sel_pass: string;
  sel_submit: string;
  post_lecture: string;
  texte_chargement: string;
  erreurs_connues: string;
  pack: 'generique' | 'novelia';
  lenteur: number;
  verrou: number;
  environnement_test: number;
  ecritures_interdites: string;
  mode: 'auto' | 'regles' | 'ia';
  agent_ia: 'opencode' | 'claude';
  modele_ia: string;
  regles_metier: string;
};

export type ProfilSaisi = Omit<Profil, 'id' | 'verrou' | 'environnement_test'> & {
  verrou: boolean;
  environnement_test: boolean;
};

export type StatutExecution = 'en_attente' | 'en_cours' | 'termine' | 'erreur' | 'interrompu';
export type TypeExecution = 'tests' | 'decouverte' | 'generation_ia' | 'essai' | 'enregistrement';
export type Couleur = 'rouge' | 'orange' | 'vert' | 'bleu' | 'gris';

export type Execution = {
  id: number;
  profil_id: number;
  profil_nom: string;
  statut: StatutExecution;
  type: TypeExecution;
  debut: string | null;
  fin: string | null;
  reussis: number;
  echecs: number;
  ignores: number;
  details: { test: string; message: string }[];
  recommandation: string;
  proposition_id: number | null;
  rapport: { page: string; pdf: string } | null;
  verdict: { couleur: Couleur; titre: string; texte: string } | null;
  liens: Record<string, string>;
  cahier?: ResultatCas[]; // seulement dans le détail d'une exécution
  chiffres?: { valeur: number; texte: string; ton: string }[]; // idem
};

export type PageExploree = {
  route: string;
  titre?: string;
  etat: 'OK' | 'KO' | 'VERROU';
  capture: string;
  problemes: string[];
  avertissements: string[];
};

export type CasDeTest = { numero: string; scenario: string; attendu: string; en_place?: boolean };
export type ResultatCas = CasDeTest & { etat: 'ok' | 'ko' | 'nv'; detail: string };

export type StatutProposition = 'en_cours' | 'a_valider' | 'acceptee' | 'rejetee' | 'echec';

export type Proposition = {
  id: number;
  profil_id: number;
  profil_nom: string;
  agent: string;
  statut: StatutProposition;
  creation: string;
  raison: string;
  execution_id: number | null;
};

export type PropositionDetail = Proposition & {
  fichiers: Record<string, string>;
  cahier: (CasDeTest & { ecrit: boolean; raison?: string })[];
  proxy: { verrou: boolean; requetes: { decision: string }[] } | null;
};
