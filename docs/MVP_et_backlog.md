# [Tests auto] MVP et backlog produit

*Version 1 du 11/12/2026, proposition à valider en équipe.*

**Légende de l'état actuel :** ✅ fait (prototype) · 🟡 partiel · ⬜ à faire

---

## 1. Objectif et point de départ

**Le problème.** Les applications internes (Novelia, Katabank, etc.) sont trop grosses pour être testées entièrement à la main.

**L'objectif du MVP.** Donner l'URL et un compte d'une application → l'outil la parcourt seul dans Chrome → il produit un rapport clair de ce qui marche et de ce qui est cassé, **sans jamais modifier les données** du site.

**Ce qui existe déjà (prototype).**
- Une page web locale et une API : profils, bouton Lancer, journal en direct, historique.
- Les tests génériques :
  - le verrou en lecture seule ;
  - la connexion automatique ;
  - l'exploration du menu ;
  - les tests de formulaires par règles.
- Le moteur de découverte P1 : graphe des écrans, clics sûrs, parcours candidats, score de complétude.
- Le coffre de secrets (DPAPI) et un `run.json` versionné.
- Un mode IA expérimental : OpenCode ou Claude, avec un proxy de verrou et des propositions à valider.

**Ce que le prototype a déjà trouvé.**
- **Novelia :**
  - 5 pages SEGUCE en erreur 502 ;
  - une erreur CSRF 403 sur les statistiques du tableau de bord ;
  - une erreur 401 sur `actuator/info`.
- **Katabank :**
  - une incohérence du champ « Prénom » entre création et modification ;
  - une erreur 502 quand on cherche une référence de facture inconnue.

---

## 2. Périmètre du MVP

**Le principe directeur : simple.** Une URL, un compte, un bouton, un rapport.

### Dans le MVP
1. Créer un **profil d'application** (nom, URL, compte), avec le mot de passe chiffré sur le PC.
2. **Lancer** un test en un clic. Chrome est visible et la progression s'affiche en direct.
3. Un **verrou lecture seule** : aucune donnée créée, modifiée ou supprimée sur le site.
4. **La connexion automatique**, avec détection du formulaire.
5. **L'exploration automatique** de toutes les pages accessibles, avec une capture par page.
6. **Les contrôles automatiques** :
   - erreurs serveur (4xx et 5xx) ;
   - erreurs JavaScript ;
   - pages blanches ;
   - formulaires (champs obligatoires, formats, longueurs, bouton Annuler) ;
   - recherche et compteurs.
7. **Un rapport clair en français** : ✅ ou ❌ par page et par formulaire, une phrase d'explication, une capture.
8. **Un historique** des exécutions, avec la possibilité de rouvrir un rapport.

### Hors MVP (lots suivants)
- La génération de tests par l'IA (OpenCode ou Claude) et la validation des propositions.
- Les tests en écriture (création de données `QA-AUTO-…`) sur un environnement de test.
- L'export PDF ou Excel du rapport, et l'envoi par e-mail.
- La planification (exécution la nuit), les exécutions en parallèle, un serveur partagé.
- Plusieurs utilisateurs ou équipes (tenant), et des droits par rôle.
- L'intégration à la CI/CD (GitLab).

---

## 3. Besoins

### Fonctionnels
| # | Besoin |
|---|---|
| BF1 | Enregistrer plusieurs applications à tester (profils). |
| BF2 | Lancer un test sans connaissance technique. |
| BF3 | Voir l'avancement en direct. |
| BF4 | Obtenir la liste des pages en erreur, avec preuve (capture et message). |
| BF5 | Savoir quels formulaires acceptent des saisies invalides. |
| BF6 | Distinguer les anomalies connues (déjà signalées) des nouvelles. |
| BF7 | Retrouver les résultats des exécutions passées. |
| BF8 | Ne jamais gêner les autres testeurs (aucune écriture). |

### Techniques et non fonctionnels
| # | Besoin |
|---|---|
| BT1 | Tourne sur le PC du testeur (Windows), avec Chrome visible. |
| BT2 | Python, Playwright et pytest ; le service en FastAPI, écoute sur 127.0.0.1 uniquement. |
| BT3 | Les mots de passe sont chiffrés (DPAPI) et jamais affichés, journalisés ni envoyés ailleurs. |
| BT4 | Toute requête POST, PUT, PATCH ou DELETE est bloquée, sauf la connexion et les « POST de lecture » déclarés. |
| BT5 | Fonctionne sur n'importe quelle application web (générique), sans code spécifique obligatoire. |
| BT6 | Un format de résultat stable (`run.json` versionné) pour le rapport et les futurs exports. |
| BT7 | Une exécution complète en moins de 15 minutes sur une application de taille moyenne (environ 30 pages). |
| BT8 | Installation documentée en moins de 30 minutes sur un nouveau PC. |

---

## 4. Priorisation (MoSCoW)

Valeur et complexité : 1 = faible, 3 = forte.

| Fonctionnalité | Valeur | Complexité | Priorité | État |
|---|---|---|---|---|
| Verrou lecture seule | 3 | 1 | **Must** | ✅ |
| Profils + mot de passe chiffré | 3 | 1 | **Must** | ✅ |
| Lancer + journal en direct | 3 | 1 | **Must** | ✅ |
| Connexion automatique | 3 | 2 | **Must** | ✅ |
| Exploration des pages + captures | 3 | 2 | **Must** | ✅ |
| Rapport clair en français | 3 | 2 | **Must** | 🟡 rapport technique seulement |
| Contrôles de formulaires par règles | 3 | 2 | **Must** | ✅ |
| Simplification de la page (retrait des options IA) | 2 | 1 | **Must** | ⬜ |
| Moteur de découverte P1 branché sur « Lancer » | 3 | 3 | **Should** | 🟡 existe en ligne de commande |
| Anomalies connues (nouvelles ou déjà vues) | 2 | 1 | **Should** | 🟡 |
| Comparaison avec l'exécution précédente | 2 | 2 | **Should** | ⬜ |
| Export PDF du rapport | 2 | 2 | Could | ⬜ |
| Génération de tests par l'IA | 2 | 3 | Could | 🟡 expérimental |
| Tests en écriture sur un environnement de test | 2 | 2 | Could | 🟡 |
| Planification, CI/CD, multi-utilisateurs | 1 | 3 | Won't (MVP) | ⬜ |

---

## 5. Backlog : epics, user stories et critères d'acceptation

### EPIC 1 : Gestion des applications à tester
**US 1.1 (Must, ✅)**
*En tant que testeur, je veux enregistrer une application (nom, URL, compte), pour la tester sans ressaisir le compte à chaque fois.*
- Le profil est créé avec un nom, une URL en http(s), un utilisateur et un mot de passe.
- Le mot de passe est chiffré. Il n'apparaît jamais dans l'API, la page, les journaux ni les rapports.
- En modification, un mot de passe laissé vide conserve l'ancien.

**US 1.2 (Must, ✅)**
*En tant que testeur, je veux modifier ou supprimer un profil.*
- La suppression demande une confirmation et efface le mot de passe chiffré.

**Tâches techniques :** simplifier le formulaire (nom, URL, compte et une case « Verrou ») et déplacer le reste dans « Options avancées » ; vérifier qu'aucun mot de passe n'apparaît dans `qa.db`, les runs ni les journaux.

### EPIC 2 : Sécurité, ne rien modifier sur le site
**US 2.1 (Must, ✅)**
*En tant que responsable QA, je veux qu'aucun test ne crée, modifie ou supprime de données, pour ne pas gêner les autres testeurs.*
- Toute requête POST, PUT, PATCH ou DELETE est bloquée avant de partir, sauf pendant la connexion.
- Les fenêtres « Êtes-vous sûr ? » sont annulées automatiquement.
- Le rapport liste les requêtes bloquées et les requêtes autorisées (`verrou.json`).
- Un test dédié prouve que le verrou est actif à chaque exécution.

**US 2.2 (Should, ✅)**
*En tant que testeur, je veux déclarer des « POST de lecture » (statistiques, recherche) pour que ces pages se chargent.*
- Seules les URL déclarées passent. Elles apparaissent dans le rapport.

### EPIC 3 : Lancement et suivi
**US 3.1 (Must, ✅)**
*En tant que testeur, je veux lancer un test en un clic et voir Chrome travailler.*
- Le bouton « Lancer » ouvre Chrome en mode visible.
- Une seule exécution tourne à la fois ; les suivantes attendent dans la file.

**US 3.2 (Must, ✅)**
*En tant que testeur, je veux suivre la progression en direct.*
- Le journal s'affiche ligne à ligne, et le statut final (terminé ou erreur) s'affiche à la fin.

### EPIC 4 : Exploration automatique
**US 4.1 (Must, ✅)**
*En tant que testeur, je veux que l'outil se connecte tout seul.*
- Le formulaire de connexion est détecté sans configuration sur Novelia et Katabank.
- En cas d'échec, le rapport affiche une capture et un message clair.

**US 4.2 (Must, ✅ / 🟡)**
*En tant que testeur, je veux que toutes les pages accessibles soient visitées.*
- Chaque page du menu est ouverte. Le test attend la fin du chargement, puis prend une capture.
- La page est classée OK ou KO : erreur serveur, page blanche, retour à l'écran de connexion.
- 🟡 Brancher le moteur P1 (graphe, clics sûrs, score de complétude) pour aller au-delà des liens du menu. Le score est affiché dans le rapport.

### EPIC 5 : Contrôles automatiques (mode règles)
**US 5.1 (Must, ✅)**
*En tant que testeur, je veux savoir quels formulaires acceptent des saisies invalides.*
- Pour chaque formulaire, l'outil essaie :
  - chaque champ obligatoire laissé vide ;
  - un e-mail invalide ;
  - un nombre négatif ;
  - une longueur fausse ;
  - des lettres dans un champ numérique.
- Le cas est KO si la saisie part au serveur ; il est OK si elle est refusée côté page.
- Le bouton « Annuler » ne doit rien envoyer.

**US 5.2 (Must, ✅)**
*En tant que testeur, je veux vérifier la recherche et les compteurs des listes.*
- Une valeur existante est retrouvée ; une valeur inexistante donne une liste vide.
- Un compteur « N au total » correspond au nombre de lignes affichées.

**US 5.3 (Should, ✅)**
*En tant que testeur, je veux être alerté des incohérences entre formulaires.*
- Exemple : un même libellé obligatoire dans un formulaire mais facultatif dans un autre. Il est signalé en avertissement.

### EPIC 6 : Rapport
**US 6.1 (Must, ⬜)**
*En tant que testeur ou chef de projet, je veux un rapport simple en français.*
- Une page de synthèse donne le nombre de pages ✅ et ❌, le nombre de formulaires ✅ et ❌, et la liste des problèmes.
- Chaque problème a une phrase compréhensible, la page concernée et une capture cliquable.
- Le rapport est construit à partir de `run.json`. Il s'ouvre depuis l'historique.

**US 6.2 (Should, 🟡)**
*En tant que testeur, je veux distinguer les anomalies déjà connues des nouvelles.*
- Les anomalies déclarées dans le profil apparaissent comme « connues » et ne font pas échouer l'exécution.

**US 6.3 (Should, ⬜)**
*En tant que chef de projet, je veux voir ce qui a changé depuis la dernière exécution.*
- Le rapport indique les nouvelles erreurs, les erreurs corrigées et celles qui sont toujours présentes.

### EPIC 7 : Historique
**US 7.1 (Must, ✅)**
*En tant que testeur, je veux retrouver mes exécutions passées.*
- L'historique affiche la date, le profil, le statut, le résultat et les liens vers les rapports.

### EPIC 8 (hors MVP) : IA et extensions
- **US 8.1 (🟡 expérimental).** L'IA explore un parcours complexe (un assistant de paiement, par exemple) et propose des tests, validés par un humain avant d'être ajoutés.
- **US 8.2 (⬜).** Des tests en écriture `QA-AUTO-…`, uniquement sur un profil marqué « environnement de test ».
- **US 8.3 (⬜).** L'export PDF, la planification, l'intégration CI/CD et le mode multi-utilisateurs.

---

## 6. Roadmap proposée (sprints de 2 semaines)

| Lot | Contenu | Résultat attendu |
|---|---|---|
| **Sprint 0 (fait)** | Prototype : verrou, connexion, exploration, formulaires, page web, moteur P1, coffre | Démontré sur Novelia et Katabank |
| **Sprint 1 : MVP « simple »** | Simplifier la page (EPIC 1, tâches techniques) ; masquer le mode IA ; écrire le rapport en français (US 6.1) ; installation documentée (BT8) | Un testeur non technique lance un test et lit le rapport seul |
| **Sprint 2 : MVP fiable** | Brancher le moteur P1 sur « Lancer » (US 4.2) ; anomalies connues (US 6.2) ; respect des 15 minutes (BT7) ; campagne sur Novelia, Katabank et une troisième application | **MVP livré** |
| **Sprint 3 : après MVP** | Comparaison entre exécutions (US 6.3) ; export PDF ; tests en écriture sur un environnement de test (US 8.2) | Suivi des régressions |
| **Sprint 4 et suivants** | L'IA pour les parcours complexes (US 8.1), la planification, la CI/CD | Couverture métier approfondie |

---

## 7. Points à valider et risques

**À valider en équipe :**
- le périmètre MVP ci-dessus (l'IA est-elle bien hors MVP ?) ;
- la liste des applications de la campagne de validation (Novelia, Katabank, et une troisième ?) ;
- le format du rapport attendu par les chefs de projet.

**Risques :**
- **Applications très dynamiques** : certains écrans ne s'atteignent pas par les liens. Réponse : le moteur P1 (clics sûrs), puis l'IA plus tard.
- **Statistiques et recherches en POST** : elles sont bloquées par le verrou tant qu'elles ne sont pas déclarées. Réponse : la liste des POST de lecture par profil.
- **Environnements instables** : un serveur Novelia injoignable ou des 502 faussent les résultats. Réponse : reprise automatique et anomalies connues.
- **Limite Windows de 260 caractères** sur les chemins. Réponse : installer l'outil dans un dossier court (par exemple `C:\Users\<nom>\Novelia-QA`).
