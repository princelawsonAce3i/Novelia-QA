# Novelia QA / QA Auto

Tests automatisés lecture seule d'applications web (Novelia et autres), en Python + Playwright, dans Google Chrome visible.

## Service QA Auto (page web + API)

```powershell
.\lancer_serveur.ps1
```

Ouvre http://127.0.0.1:8800 (accessible depuis ce PC uniquement).
1. Crée un **profil** : URL, compte, pack (« Générique » pour toute appli, « Novelia » pour ajouter les tests Novelia).
   Le mot de passe est chiffré avec Windows (DPAPI) dans `%USERPROFILE%\qa-runs\qa.db` et n'est jamais réaffiché.
2. Clique **▶ Lancer** : Chrome s'ouvre, le journal défile en direct, puis le résultat, le rapport et les captures s'affichent.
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
| GET | `/api/executions/{id}/flux` | journal en direct (SSE) |

Tests : `tests/generique/` (toute application : verrou, connexion avec détection automatique du formulaire,
exploration du menu, formulaires et recherches) et `tests/novelia/` (page de connexion et tableau de bord Novelia).

## Découverte automatique

Le bouton **🧭 Découvrir** explore l'application au lieu de rejouer des tests écrits d'avance.
Il répond à la question « que sait-on faire sur cette application ? » avant « est-ce que ça marche ? ».

- Se connecte avec le compte du profil (sélecteurs du profil, sinon détection du formulaire).
- Décrit chaque écran : actions, formulaires et champs, tableaux, dialogues, titres.
- **Clique** les actions sans risque (liens, onglets, boutons d'ouverture, étapes, recherche),
  et **jamais** les envois, suppressions, paiements, déconnexions.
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
python -m qa_service.decouverte --url https://192.168.1.94 --login-url https://192.168.1.94/#/login `
  --utilisateur ... --mot-de-passe ... --pages 20 --actions 8 --profondeur 2 --sortie rapports/decouverte
```

Budget de la découverte lancée depuis le service (variables d'environnement) :
`QA_DECOUVERTE_PAGES` (défaut 20), `QA_DECOUVERTE_ACTIONS` (8), `QA_DECOUVERTE_PROFONDEUR` (2),
`QA_DECOUVERTE_VISIBLE=1` pour voir Chrome (sinon sans fenêtre).

## Deux modes : règles, puis IA

**Mode 1, les règles (sans IA)** : `tests/generique/test_03_formulaires.py`, qui s'appuie sur `tests/outils/decouverte.py`.
Le moteur ouvre chaque formulaire et génère lui-même ses cas de test :
- R1 : un champ obligatoire vide ;
- R2 : un e-mail invalide, un nombre négatif, une mauvaise longueur, des lettres dans un champ numérique ;
- R3 : le bouton Annuler n'envoie rien ;
- R4 : une création `QA-AUTO-…` (seulement si le verrou est levé) ;
- R5 : la recherche ;
- R6 : les compteurs ;
- R7 : un même libellé obligatoire ici mais facultatif ailleurs.

Les cas R1 à R3 bloquent toujours les écritures, même quand le verrou est levé. Le résultat est dans `formulaires.json`.

**Mode 2, l'IA** : le bouton « ✨ Générer (IA) », ou le passage automatique.
- L'agent choisi dans le profil (**OpenCode** ou **l'API Claude**) explore le site avec Playwright MCP, puis écrit `plan.md` et des `test_*.py` dans `tests/propositions/prop_<n>/`.
- QA Auto ouvre la session lui-même (`storage_state`, supprimé à la fin). **L'agent ne reçoit jamais le mot de passe.**
- Le verrou est appliqué au navigateur de l'agent par un **proxy mitmproxy** (`qa_service/ia/proxy_verrou.py`) : les écritures reçoivent 403 et sont notées dans `proxy.json`.
- Les permissions de l'agent : lire et écrire dans son dossier, et utiliser le navigateur. Le reste est refusé (commandes, web, autres dossiers, autres serveurs MCP).
- Dans « Propositions » : **Essayer** rejoue les tests une fois. **Accepter** les copie dans `tests/packs/profil_<id>/`, qui sont ensuite rejoués à chaque exécution, sans IA. **Rejeter** les écarte.

**Passage automatique** (`qa_service/escalade.py`), à la fin d'une exécution. L'IA est recommandée si :
- la connexion a échoué ;
- moins de 3 pages ont été découvertes ;
- un parcours en plusieurs étapes a été détecté.

Selon le mode du profil :
- en mode `auto`, une génération est mise en file, une seule à la fois par profil ;
- en mode `regles`, c'est seulement une suggestion ;
- en mode `ia`, la génération a lieu à chaque exécution.

**Verrou par profil** : il ne peut être retiré que si le profil est coché « environnement de test » (la page et l'API le refusent sinon). Les « écritures toujours interdites » (par exemple la validation de paiement) restent bloquées dans tous les cas.

## Règle n°1 : rien n'est enregistré sur le site

Le fichier `conftest.py` contient un **verrou lecture seule** actif sur tous les tests :

- toute requête `POST`, `PUT`, `PATCH` ou `DELETE` est **bloquée avant de partir** vers le serveur ;
- seule exception : la requête de connexion, pendant le clic sur « Connexion » ;
- les boîtes « Êtes-vous sûr ? » sont annulées automatiquement ;
- la liste des requêtes bloquées et autorisées est écrite dans `rapports/verrou_lecture_seule.txt`.

Si une page utilise un `POST` juste pour **lire** (une recherche par exemple), il sera bloqué.
Après vérification, on peut l'autoriser via `NOVELIA_POST_LECTURE` dans `.env`.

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
.\lancer_tests.ps1 tests\test_03_navigation.py         # un seul fichier
.\lancer_tests.ps1 --slowmo 800                        # plus lent, pour suivre
```

## Les tests

| Fichier | Contenu | Compte |
|---|---|---|
| `test_00_verrou.py` | Prouve que POST/PUT/PATCH/DELETE sont bien bloqués | Non |
| `test_01_page_connexion.py` | Page de connexion, bouton désactivé si formulaire incomplet, lien « mot de passe oublié » | Non |
| `test_02_connexion.py` | Connexion réussie, aucune erreur à l'arrivée | Oui |
| `test_03_navigation.py` | Ouvre chaque page du menu, capture, relève les erreurs HTTP et JavaScript | Oui |

## Anomalies connues

Listées dans `ERREURS_CONNUES` (`conftest.py`) : rappelées en fin d'exécution, sans faire échouer les tests.

- `GET /backend/actuator/info` répond **401** à chaque chargement de la page de connexion.

## Bugs relevés (10/12/2026)

- **Tableau de bord, 403 « Invalid CSRF Token »** sur les statistiques `/backend/ordres-virements/chart/*` et `/stats/*`.
  Systématique à l'arrivée après connexion et après un F5, puis aléatoire aux changements de période.
  Les compteurs affichés ne sont donc pas fiables (`test_04_tableau_de_bord.py`).
- **Module SEGUCE, HTTP 502** sur 5 pages : factures, dfu-processed, dfu-inprocess, xls, fact-historics (`test_03_navigation.py`).

## Développer

Tests de l'outil lui-même (sans compte réel ; la découverte est testée sur un site local) :

```powershell
pytest -c tests_service/pytest.ini tests_service
```

- `qa_service/decouverte/` : moteur de découverte (classification des actions, empreinte d'écran, graphe,
  minage des parcours, score, verrou réseau).
- `tests_service/fixtures/site/` : site de démonstration (liens, tableaux, formulaires dépliés) pour ces tests.
- `schemas/run-v1.schema.json` : format versionné du résumé `run.json` écrit à la fin de chaque exécution.
- `qa_service/coffre.py` : coffre de secrets (DPAPI par défaut ; `QA_SECRET_STORE` pour changer d'implémentation).
- `qa_service/schema_run.py` : construction et validation du résumé d'exécution.
- Dépendances épinglées dans `requirements.txt` : une mise à jour se décide, elle ne s'impose pas.

## Résultats

Dossier `rapports/` du projet, ou celui indiqué par `NOVELIA_RAPPORTS` dans `.env`.

- `rapports/rapport.html` : rapport des tests
- `rapports/captures/<date>/` : une capture par page
- `rapports/pages_decouvertes.txt` : pages trouvées dans le menu
- `rapports/verrou_lecture_seule.txt` : requêtes bloquées et autorisées
- `rapports/artefacts/` : captures automatiques des tests en échec
