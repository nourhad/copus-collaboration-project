# Trace du pipeline — Analyse bibliométrique & collaboration (FSBM et etablissements associes)

Journal chronologique des étapes réalisées, décisions prises et incidents rencontrés.
Chaque étape référence le(s) script(s) dans `scripts/` et les fichiers produits dans `data/output/`.

## Contexte

Objectif : construire un dataset bibliométrique (Scopus) pour 215 enseignants-chercheurs
(recensés dans `data/input/membrecoco.json`, avec établissement/laboratoire/équipe),
puis l'exploiter pour un outil interne de suggestion de collaborations inter-laboratoires
(premier cas d'usage priorisé parmi 4 envisagés : tableau de bord de tendances, moteur de
collaboration, conseiller stratégique, assistant de recherche sémantique).

Authentification API Elsevier : `X-ELS-APIKey` (clé développeur, obligatoire) +
`X-ELS-Insttoken` (token institutionnel, complémentaire — élargit l'accès mais ne remplace
pas la clé). Voir `README.md` pour la configuration.

## Étape 1 — Collecte des données Scopus (`scripts/build_scopus_dataset.py`)

Pour chaque chercheur : Author Search API (identification) → Author Retrieval API
(h-index, document_count, citation_count) → Scopus Search API (liste des publications :
titre, mots-clés auteurs, domaines, citations) → Abstract Retrieval API (résumé, un appel
par publication).

**Incident 1** : premier run complet a planté (`AttributeError: 'NoneType' object has no
attribute 'get'`) — l'API renvoie parfois une clé JSON présente mais valant `null` au lieu
d'absente, ce que `.get(cle, {})` ne protège pas. Corrigé par un fallback explicite
(`response.get(...) or {}`) dans `get_abstract()` et `get_author_metrics()`.

**Incident 2** : les chercheurs pour qui l'auteur Scopus n'était pas trouvé étaient
silencieusement exclus du dataset (`continue` avant tout `append`), alors que l'intention
était de conserver une ligne avec les seules métadonnées du recensement. Corrigé : une
ligne est désormais ajoutée même sans `author_id`.

**Résultat run complet (215 chercheurs, avec résumés)** :
- 5 708 lignes (publications), 192/215 chercheurs identifiés sur Scopus, 23 non trouvés
- Après correction de l'incident 2 et retraitement des 23 manquants
  (`scripts/merge_missing.py` puis `scripts/merge_final.py`) : **5 731 lignes, 215/215
  chercheurs couverts** → `data/output/dataset_scopus_final.json` / `.csv`

## Étape 2 — Contrôle qualité (`scripts/qc_dataset.py`)

Objectif : détecter les homonymies (mauvais `author_id` associé à un chercheur), en
comparant le nombre de publications récupérées au `document_count` déclaré par Scopus, et
en cherchant les `author_id` partagés entre plusieurs chercheurs.

**Résultat** : 0 flag sur 192 chercheurs identifiés. Seul écart notable : SAMIR.CHTITA
(301 publications déclarées, 200 récupérées — plafond `max_records=200` du script, pas une
erreur de matching). Rapport complet : `data/output/qc_report.csv`.

## Étape 3 — Profils d'expertise par chercheur (`scripts/build_expertise_profiles.py`)

Vectorisation TF-IDF (unigrammes + bigrammes, stop-words FR/EN) du texte agrégé
(titre + résumé + mots-clés) de toutes les publications de chaque chercheur.

**Résultat** : matrice (215 × 20000) sauvegardée en `.npz` (scipy sparse), noms alignés
dans `profiles_names.json`, termes les plus représentatifs par chercheur dans
`researcher_profiles.json`. Vérification manuelle : les top-termes correspondent bien au
domaine de l'équipe déclarée (ex. ABDELAZIZ.MARZAK → "iot", "internet things", cohérent
avec son équipe "Système intelligents et IOT").

## Étape 4 — Co-auteurs par publication (`scripts/fetch_coauthors.py`)

Nécessaire pour construire le graphe des collaborations *existantes* entre les 215
chercheurs (prérequis du moteur de recommandation : ne pas suggérer une collaboration qui
existe déjà). Un appel Scopus Search par publication unique (~4 300 publications non
dédupliquées au sein du dataset final), champ `author`.

**Incident 1** : premier run a planté après ~750/4315 requêtes
(`urllib3.exceptions.ReadTimeoutError` non intercepté). Le script sauvegardait déjà une
checkpoint toutes les 50 publications (`data/output/coauthors_by_pub.json`), donc pas de
perte de travail. Corrigé : `get_coauthors()` intercepte désormais toute
`requests.exceptions.RequestException` et retente (backoff progressif), checkpoint resserré
à toutes les 25 publications.

**Incident 2 (critique, silencieux)** : le run relancé s'est terminé "avec succès"
(4315/4315) mais **toutes les entrées étaient vides** — aucune erreur visible dans les logs.
Cause : la requête `query=f"SCOPUS_ID({raw_id})"` n'est pas une syntaxe valide de l'API
Scopus Search (retourne HTTP 400 `INVALID_INPUT`), et le code traitait tout statut hors
200/429/401 comme "pas de résultat" (`return []`) sans logguer l'erreur — d'où l'échec
totalement silencieux. Diagnostiqué en testant la requête isolément avec `curl`-équivalent
Python. Corrigé : format `EID(2-s2.0-{raw_id})` (vérifié manuellement, retourne bien la
liste d'auteurs), et ajout d'un log `[warn]` pour tout statut HTTP inattendu afin qu'un futur
échec de ce type soit visible immédiatement. Le fichier vide a été supprimé et le run relancé
depuis zéro avec la requête corrigée.

**Résultat run corrigé** : 4315/4315 publications avec liste d'auteurs correctement peuplée
(vérifié : 0 entrée vide, contre 4315/4315 vides dans le run buggé) →
`data/output/coauthors_by_pub.json`.

## Étape 5 — Graphe de collaboration + recommandations (`scripts/collaboration_recommendations.py`)

Graphe construit en ne retenant, pour chaque publication, que les co-auteurs dont le
`authid` Scopus correspond à un `author_id` connu parmi les 215 chercheurs (évite tout
matching approximatif par nom).

**Résultat** :
- **352 collaborations existantes** détectées entre chercheurs du recensement
  (`data/output/collaboration_existing_edges.csv`, pondérées par nb de publications
  communes)
- **52 chercheurs isolés** (aucune co-publication connue avec un autre chercheur du
  recensement)
- **200 recommandations** de collaboration inter-laboratoires générées par similarité
  cosinus des profils TF-IDF, en excluant les paires déjà connectées dans le graphe
  (`data/output/collaboration_recommendations.csv`)

Exemples de recommandations en tête de classement (cohérence thématique vérifiée
manuellement) :
- ABDESLAM.ELASSYRY (Ingénierie et Matériaux) ↔ MOHAMMED.BELGHITI (Chimie Physique des
  Matériaux Appliqués) — termes communs : inhibition de corrosion, DFT, adsorption
- NAWAL.SAEL / FAOUZIA.BENABBOU / MOHAMED.AZZOUAZI / SOUFIANE.ARDCHIR (IA & Systèmes /
  Technologie de l'Information) — cluster thématique autour de sentiment analysis, machine
  learning, détection de fraude, répété sur plusieurs paires → bon candidat de consortium
  multi-labo plutôt que simple paire (voir "Prochaines étapes")

## Étape 6 — Consortiums multi-laboratoires (`scripts/consortium_suggestions.py`)

Clustering thématique (KMeans, k=20) des profils TF-IDF, en ne retenant comme suggestion
que les clusters mélangeant ≥ 2 laboratoires et ≥ 3 membres (un cluster mono-labo n'est pas
une suggestion utile : ces chercheurs travaillent probablement déjà ensemble).

**Résultat** : 14 consortiums candidats sur 20 clusters. Exemple : cluster de 32 chercheurs
sur 3 laboratoires autour de "cloud / IoT / machine learning" (IA & Systèmes, Technologie de
l'Information, et un 3e labo), densité de collaboration interne encore faible (0.17) →
marge de collaboration réelle. Sortie : `data/output/consortium_suggestions.csv`.

## Étape 7 — Tableau de Bord des Tendances (`scripts/trends_dashboard_data.py` + `render_dashboard.py`)

- **Volumétrie annuelle** : 1978→2026, croissance nette depuis ~2015.
- **Sujets émergents** : comparaison de fréquence de termes (titre + mots-clés) entre
  2019-2022 (1721 pubs) et 2023-2026 (2344 pubs), seuil min. 8 occurrences récentes. Top
  sujets : "molecular docking" (×27.7), "ADME"/"virtual screening" (chimie/pharmaco
  computationnelle), "federated learning", "hydrogen storage".
- **Réseau de collaboration** : export nodes/edges (163 chercheurs connectés, 352
  collaborations), coloré par laboratoire (top 7 + "Autres" pour rester dans la palette
  catégorielle à 8 emplacements du skill dataviz).
- Dashboard HTML autonome généré et publié en Artifact (stat tiles, courbe annuelle, barres
  des sujets émergents, réseau force-directed sur canvas, vues tables en repli
  accessibilité, thèmes clair/sombre).

## Étape 8 — Conseiller en Stratégie (`scripts/strategy_advisor.py`)

**Limite assumée** : pas de recommandation de revues à fort impact (nécessiterait les
métriques CiteScore/SJR via la Scopus Serial Title API, non collectées dans ce pipeline —
à cadrer séparément si prioritaire).

Ce qui est couvert, à partir des données déjà collectées :
- **Constat testé sur les données** (pas supposé) : la co-publication entre ≥ 2 chercheurs
  du recensement n'est PAS associée à plus de citations sur ce corpus (15.7 citations
  moyennes en solo vs 11.7 en co-publication interne) — résultat contre-intuitif à
  communiquer tel quel plutôt que de l'écarter.
- **Sujets porteurs** : intersection sujets émergents × bien cités (ex. "hydrogen storage"
  ×17 croissance, 23.4 citations moyennes) → `data/output/sujets_porteurs.csv`.
- **Par chercheur** : percentile h-index dans le recensement, sujets porteurs qui recoupent
  son propre profil TF-IDF, meilleur partenaire de collaboration suggéré (repris de
  l'étape 5) → `data/output/strategy_recommendations.csv`.

## Étape 9 — Assistant de Recherche Sémantique (`scripts/semantic_search.py`)

Architecture hybride décidée avec l'utilisateur : BM25 (`rank_bm25`) pour la présélection
lexicale (top 30), puis reranking sémantique par un LLM (Claude, Anthropic Messages API en
appel HTTP direct, pas de SDK) sur ces 30 candidats, avec justification courte par résultat.

Sans `ANTHROPIC_API_KEY` définie, le script bascule automatiquement sur les résultats BM25
bruts (fonctionnel, testé : requête "hydrogen storage materials" → résultats pertinents et
correctement classés). Le reranking LLM n'a pas été testé en conditions réelles faute de clé
API disponible dans cette session — à valider quand une clé sera fournie.

## Prochaines étapes (non commencées)

- Tester le reranking LLM en conditions réelles (`ANTHROPIC_API_KEY`).
- Collecter les métriques de revues (Serial Title API) pour compléter le Conseiller en
  Stratégie avec des recommandations de revues à fort impact.
- Interface web unifiée regroupant les 4 briques (aujourd'hui : scripts CLI + CSV + un
  dashboard HTML statique) plutôt que des exports séparés.

## Décisions en attente / pour discussion avec l'utilisateur

- Pour l'Assistant de Recherche Sémantique (use case 4, non commencé) : architecture
  hybride décidée — recherche lexicale (BM25) pour la présélection, puis reranking
  sémantique par LLM sur les 20-30 meilleurs résultats. Pas encore implémenté.
- Le Conseiller en Stratégie (use case 3) nécessite des données externes non collectées
  (métriques de revues : CiteScore/SJR via Scopus Serial Title API) — à cadrer plus tard.
