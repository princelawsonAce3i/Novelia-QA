# Novelia QA

Tests automatisés lecture seule d'applications web (Novelia et autres), en Python + Playwright, dans Google Chrome visible.

## Organisation du projet

```
novelia-qa/
├── frontend/                    page web (Next.js, React, TypeScript)
│   ├── public/                  logo ACE3I
│   ├── src/
│   │   ├── app/                 une page par dossier : applications, executions, execution, propositions, reglages
│   │   ├── components/          menu, boutons, étiquettes, fenêtres
│   │   ├── features/            contenu de chaque page
│   │   ├── hooks/               données rafraîchies, journal en direct
│   │   ├── services/api.ts      seul point d'appel du backend
│   │   ├── styles/novelia.css   charte ACE3I
│   │   ├── types/               données échangées avec l'API
│   │   └── utils/               dates, statuts
│   └── out/                     page construite (non versionnée)
├── backend/                     API et logique métier (Python, FastAPI)
│   ├── qa_service/
│   │   ├── main.py              assemblage de l'application
│   │   ├── config.py            emplacement des dossiers
│   │   ├── validators.py        données acceptées par l'API
│   │   ├── routes/              adresses de l'API
│   │   ├── services/            exécutions, rapport, escalade, decouverte/, ia/
│   │   ├── models/              base SQLite
│   │   └── utils/               coffre de secrets
│   └── tests/                   tests de l'outil lui-même
├── automation/                  tests joués sur les applications (pytest, Playwright)
│   ├── conftest.py              verrou, connexion, captures
│   ├── helpers/                 lecture des écrans, session
│   ├── tests/                   generique/, novelia/, propositions/ (IA), packs/ (acceptés)
│   └── reports/                 résultats des lancements à la main (non versionné)
├── shared/schemas/              format commun du résumé run.json
├── docs/                        MVP et backlog
├── lancer_serveur.ps1           démarre la page et l'API
└── lancer_tests.ps1             lance les tests à la main
```

Le frontend et le backend sont servis par le même serveur : une seule commande suffit.
`lancer_serveur.ps1` construit la page si son code a changé (Node.js 20.9 ou plus est nécessaire pour cette étape seulement), puis le serveur Python la sert.

Pour modifier la page avec rechargement automatique : laisser le serveur tourner, puis `npm run dev` dans `frontend/` (http://localhost:3000).

## Service Novelia QA (page web + API)

```powershell
.\lancer_serveur.ps1
```

Ouvre http://127.0.0.1:8800 (accessible depuis ce PC uniquement).
1. Crée un **profil** : URL, compte, pack (« Générique » pour toute appli, « Novelia » pour ajouter les tests Novelia).
   Le mot de passe est chiffré avec Windows (DPAPI) dans `%USERPROFILE%\qa-runs\qa.db` et n'est jamais réaffiché.
2. Clique **Lancer le test** : Chrome s'ouvre, le journal défile en direct, puis le résultat, le rapport et les captures s'affichent.
3. Une seule exécution à la fois ; les autres attendent dans la file.

Résultats de chaque exécution : `%USERPROFILE%\qa-runs\runs\<n°>\`.

API :

| Méthode | Adresse | Rôle |
|---|---|---|
| GET / POST | `/api/profils` | lister / créer |
| PUT / DELETE | `/api/profils/{id}` | modifier (mot de passe vide = inchangé) / supprimer |
| POST | `/api/profils/{id}/lancer` | lancer les tests |
| POST | `/api/profils/{id}/decouvrir` | découverte automatique (lecture seule) |
| GET | `/api/executions`, `/api/executions/{id}` | historique, résultat |
| GET | `/api/executions/{id}/rapport`, `/api/executions/{id}/rapport.pdf` | rapport pour la direction (page, PDF) |
| GET | `/api/executions/{id}/flux` | journal en direct (SSE) |

Tests : `automation/tests/generique/` (toute application : verrou, connexion avec détection automatique du formulaire,
exploration du menu, formulaires et recherches) et `automation/tests/novelia/` (page de connexion et tableau de bord Novelia).

## Découverte automatique

Le bouton **🧭 Découvrir** explore l'application au lieu de rejouer des tests écrits d'avance.
Il répond à la question « que sait-on faire sur cette application ? » avant « est-ce que ça marche ? ».

- Se connecte avec le compte du profil (sélecteurs du profil, sinon détection du formulaire).
- Décrit chaque écran : actions, formulaires et champs, tableaux, dialogues, titres.
- **Ouvre toutes les adresses** des menus, même repliés, puis celles trouvées dans chaque page (une seule ligne par tableau).
- **Clique** ensuite les boutons sans risque (onglets, ouverture de formulaire, étapes, recherche),
  et **jamais** les envois, suppressions, paiements, déconnexions.
- Attend que les requêtes soient finies et que l'écran ne bouge plus avant de le décrire. Un menu déplié n'est pas un nouvel écran.
- Rejoue le chemin d'actions de chaque écran : les panneaux et formulaires dépliés, qui n'ont pas d'URL propre, sont donc explorés.
- Construit un graphe d'états et en extrait des **parcours candidats** (`consultation`, `formulaire`, `assistant`, `gestion`)
  avec criticité, confiance, oracle et source.
- Ne compte qu'une fois le même écran : les titres qui ne sont que des données
  (montants, compteurs, dates) et les tableaux encore en chargement ne créent pas de doublon.
- Calcule un **score de complétude** : couverture des actions sûres (40 %), des formulaires (20 %),
  stabilité (20 %), richesse des parcours (20 %). La stabilité ne compte que les erreurs du document ;
  les erreurs de requêtes de fond sont regroupées avec leur nombre d'occurrences.

Aucune écriture n'atteint le serveur : le verrou réseau du moteur bloque `POST`, `PUT`, `PATCH`, `DELETE`,
sauf la connexion et les POST de lecture déclarés dans le profil.

Artefacts, dans le dossier de l'exécution : `carte.json` (graphe), `parcours.json`, `decouverte.json`,
`verrou.json`, `captures/`.

En ligne de commande :

```powershell
cd backend
python -m qa_service.services.decouverte --url https://192.168.1.94 --login-url https://192.168.1.94/#/login `
  --utilisateur ... --mot-de-passe ... --pages 20 --actions 8 --profondeur 2 --sortie ../automation/reports/decouverte
```

Budget de la découverte lancée depuis le service (variables d'environnement) :
`QA_DECOUVERTE_PAGES` (défaut 150), `QA_DECOUVERTE_MINUTES` (15), `QA_DECOUVERTE_ACTIONS` (8), `QA_DECOUVERTE_PROFONDEUR` (2),
`QA_DECOUVERTE_VISIBLE=1` pour voir Chrome (sinon sans fenêtre).

## Deux modes : règles, puis IA

**Mode 1, les règles (sans IA)** : `automation/tests/generique/test_03_formulaires.py`, qui s'appuie sur `automation/helpers/decouverte.py`.
Le moteur ouvre chaque formulaire et génère lui-même ses cas de test :
- R1 : un champ obligatoire vide ;
- R2 : un e-mail invalide, un nombre négatif, une mauvaise longueur, des lettres dans un champ numérique ;
- R3 : le bouton Annuler n'envoie rien ;
- R4 : une création `QA-AUTO-…` (seulement si le verrou est levé) ;
- R5 : la recherche ;
- R6 : les compteurs ;
- R7 : un même libellé obligatoire ici mais facultatif ailleurs.

Les cas R1 à R3 bloquent toujours les écritures, même quand le verrou est levé. Le résultat est dans `formulaires.json`.

Avant ces cas, le formulaire est joué une fois avec des valeurs correctes (envoi bloqué aussi). Si rien ne part,
l'outil ne peut pas conclure : le formulaire est classé « non vérifié », jamais « conforme ».
Durée maximale du contrôle : `QA_FORMULAIRES_MINUTES` (20 par défaut) ; les pages restantes sont listées dans le rapport.

**Mode 2, l'IA** : le bouton « ✨ Générer (IA) », ou le passage automatique.
- L'agent choisi dans le profil (**OpenCode** ou **l'API Claude**) explore le site avec Playwright MCP, puis écrit `plan.md` et des `test_*.py` dans `automation/tests/propositions/prop_<n>/`.
- Novelia QA ouvre la session lui-même (`storage_state`, supprimé à la fin). **L'agent ne reçoit jamais le mot de passe.**
- Le verrou est appliqué au navigateur de l'agent par un **proxy mitmproxy** (`backend/qa_service/services/ia/proxy_verrou.py`) : les écritures reçoivent 403 et sont notées dans `proxy.json`.
- Les permissions de l'agent : lire et écrire dans son dossier, et utiliser le navigateur. Le reste est refusé (commandes, web, autres dossiers, autres serveurs MCP).
- Dans « Propositions » : **Essayer** rejoue les tests une fois. **Accepter** les copie dans `automation/tests/packs/profil_<id>/`, qui sont ensuite rejoués à chaque exécution, sans IA. **Rejeter** les écarte.

**Règles métier** : dans le profil, une règle par ligne, en phrases simples. L'agent les vérifie en priorité et écrit au moins
un test par règle (`test_rm1_…`). Un test qui échoue signale une règle non respectée. Sans règles, l'agent ne fait que des hypothèses.

**Cahier de test** : bouton du même nom sur chaque application. On importe un PDF, un Word, un Excel ou un CSV (tableau avec les colonnes
« Scénario » et « Résultat attendu »), ou on colle des exigences, une par ligne. On coche des cas, l'agent écrit un fichier
`test_cas_<numéro>.py` par cas, par lots de 8. Le rapport donne ensuite le résultat de chaque numéro : conforme, non conforme ou non vérifié.

**Enregistrer un cas, sans IA** : dans le cahier de test, bouton « Enregistrer ». Chrome s'ouvre déjà connecté, l'utilisateur joue le cas
une fois et montre le résultat attendu ; l'outil écrit le test, le range dans le pack de l'application et le rejoue une fois. Rien ne sort
du PC. Code : `automation/helpers/enregistreur.py` et `backend/qa_service/services/enregistrement.py` (fonction interne de Playwright :
relancer un enregistrement après chaque changement de version).

L'agent envoie le contenu des écrans au fournisseur du modèle choisi (champ « Modèle IA ») : vérifier que c'est permis pour l'application testée.

**Passage automatique** (`backend/qa_service/services/escalade.py`), à la fin d'une exécution. L'IA est recommandée si :
- la connexion a échoué (hors site injoignable et erreurs relevées après la connexion) ;
- moins de 3 pages ont été découvertes ;
- un parcours en plusieurs étapes a été détecté.

Selon le mode du profil :
- en mode `auto`, une génération est mise en file, une seule à la fois par profil ;
- en mode `regles`, c'est seulement une suggestion ;
- en mode `ia`, la génération a lieu à chaque exécution.

**Verrou par profil** : il ne peut être retiré que si le profil est coché « environnement de test » (la page et l'API le refusent sinon). Les « écritures toujours interdites » (par exemple la validation de paiement) restent bloquées dans tous les cas.

## Règle n°1 : rien n'est enregistré sur le site

Le fichier `automation/conftest.py` contient un **verrou lecture seule** actif sur tous les tests :

- toute requête `POST`, `PUT`, `PATCH` ou `DELETE` est **bloquée avant de partir** vers le serveur ;
- seule exception : la requête de connexion, pendant le clic sur « Connexion » ;
- les boîtes « Êtes-vous sûr ? » sont annulées automatiquement ;
- la liste des requêtes bloquées et autorisées est écrite dans `automation/reports/verrou_lecture_seule.txt`.

Si une page utilise un `POST` juste pour **lire** (une recherche par exemple), il sera bloqué.
Après vérification, on peut l'autoriser via `NOVELIA_POST_LECTURE` dans `.env`.

## Installer sur un autre PC

```powershell
.\preparer_paquet.ps1
```

Crée `dist\NoveliaQA.zip` : page déjà construite, sans mot de passe, rapport ni test enregistré. Sur l'autre PC : extraire,
double-cliquer sur `Installer Novelia QA`, puis sur le raccourci du bureau. Il faut Google Chrome et internet ; Node.js est inutile, sauf pour l'IA.

## Mise en place (une seule fois)

1. Copier `.env.example` en `.env`.
2. Ouvrir `.env` et renseigner `NOVELIA_USER` et `NOVELIA_PASSWORD`.

L'environnement Python est dans `%USERPROFILE%\.venvs\novelia-qa` (chemin court, pour éviter la limite de 260 caractères de Windows).
`lancer_tests.ps1` le recrée tout seul s'il manque.

## Lancer les tests

```powershell
.\lancer_tests.ps1
```

Variantes :

```powershell
.\lancer_tests.ps1 -m "not connexion"                 # sans le compte
.\lancer_tests.ps1 tests\generique\test_02_exploration.py  # un seul fichier
.\lancer_tests.ps1 --slowmo 800                        # plus lent, pour suivre
```

## Les tests

| Fichier | Contenu | Compte |
|---|---|---|
| `generique/test_00_verrou.py` | Prouve que POST/PUT/PATCH/DELETE sont bien bloqués | Non |
| `generique/test_01_connexion.py` | Page de connexion, puis connexion réussie | Oui |
| `generique/test_02_exploration.py` | Ouvre chaque page du menu, capture, relève les erreurs | Oui |
| `generique/test_03_formulaires.py` | Formulaires, recherches et compteurs (règles R1 à R7) | Oui |
| `novelia/` | Page de connexion et tableau de bord de Novelia | Selon le test |

## Anomalies connues

Listées dans `ERREURS_CONNUES` (`automation/conftest.py`) : rappelées en fin d'exécution, sans faire échouer les tests.

- `GET /backend/actuator/info` répond **401** à chaque chargement de la page de connexion.

## Bugs relevés (10/12/2026)

- **Tableau de bord, 403 « Invalid CSRF Token »** sur les statistiques `/backend/ordres-virements/chart/*` et `/stats/*`.
  Systématique à l'arrivée après connexion et après un F5, puis aléatoire aux changements de période.
  Les compteurs affichés ne sont donc pas fiables (`novelia/test_02_tableau_de_bord.py`).
- **Module SEGUCE, HTTP 502** sur 5 pages : factures, dfu-processed, dfu-inprocess, xls, fact-historics (`generique/test_02_exploration.py`).

## Développer

Tests de l'outil lui-même (sans compte réel ; la découverte est testée sur un site local) :

```powershell
python -m pytest -c backend/tests/pytest.ini backend/tests
```

- `backend/qa_service/services/decouverte/` : moteur de découverte (classification des actions, empreinte d'écran, graphe,
  minage des parcours, score, verrou réseau).
- `backend/tests/fixtures/` : sites de démonstration pour ces tests.
- `shared/schemas/run-v1.schema.json` : format versionné du résumé `run.json` écrit à la fin de chaque exécution.
- `backend/qa_service/utils/coffre.py` : coffre de secrets (DPAPI par défaut ; `QA_SECRET_STORE` pour changer d'implémentation).
- `backend/qa_service/services/schema_run.py` : construction et validation du résumé d'exécution.
- Dépendances épinglées dans `requirements.txt` : une mise à jour se décide, elle ne s'impose pas.

## Résultats

- Depuis la page web : `%USERPROFILE%\qa-runs\runs\<n°>\`, avec `rapport_direction.html` et `rapport_direction.pdf`.
- À la main : `automation/reports/`, ou le dossier indiqué par `NOVELIA_RAPPORTS` dans `.env`.
