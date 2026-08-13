# Scopus Collaboration Project

Agent conversationnel de recherche scientifique appliqué aux enseignants-chercheurs recensés
dans `data/input/membrecoco.json` : pipeline de collecte bibliométrique (API Scopus/Elsevier),
puis couche RAG multi-agents (recherche de chercheurs/publications, co-chercheurs, consortiums,
tendances, stratégie de carrière, collaboration inter-laboratoire) exposée via une API FastAPI
et une interface Streamlit.

Voir [`TRACE.md`](TRACE.md) pour le journal détaillé du pipeline batch (étapes 1-9, incidents et
corrections). Ce README couvre l'installation et l'utilisation des deux couches.

## Structure

```
scripts/
  build_scopus_dataset.py     # Collecte Scopus: auteur, metriques, publications, resumes
  qc_dataset.py                # Controle qualite (detection d'homonymies)
  merge_missing.py             # (one-off) isole les chercheurs non trouves au 1er run
  merge_final.py               # (one-off) fusionne le run principal + le rattrapage
  build_expertise_profiles.py  # Profils TF-IDF par chercheur
  fetch_coauthors.py           # Co-auteurs par publication (graphe de collaboration)
  collaboration_recommendations.py  # Graphe existant + recommandations inter-labo
  consortium_suggestions.py    # Suggestions de consortiums multi-labo (clustering)
  trends_dashboard_data.py     # Donnees du tableau de bord (tendances, reseau)
  render_dashboard.py          # Genere dashboard.html (autonome) depuis dashboard_data.json
  strategy_advisor.py          # Conseiller strategique (constats + sujets porteurs)
  semantic_search.py           # Prototype CLI initial (BM25 + reranking LLM) - remplace par db_service.py/orchestrator.py
  evaluate_search.py           # Evaluation Hit@1/Hit@5 sur eval_questions.json
data/
  input/membrecoco.json        # Recensement source (etablissement/labo/equipe/chercheur)
  output/                      # Tous les fichiers generes (voir TRACE.md)

models.py                      # Schema SQLAlchemy (SQLite) : chercheurs, competences, publications
migrate.py                     # Charge data/output/*.json/csv dans scopus_data.db
generate_embeddings.py         # Embeddings chercheurs (batch + dedup par hash de contenu)
generate_publication_embeddings.py  # Embeddings publications (titre + resume)
db_service.py                  # Recherche hybride embeddings+BM25, resolution floue des noms
insights_service.py            # Pont de lecture vers les CSV du pipeline batch (consortiums, etc.)
llm_client.py                  # Client bas niveau OpenRouter (call_llm)
rag_service.py                 # Prompt + reponse RAG pour la recherche simple (/ask)
orchestrator.py                # Planification (regles + LLM), execution des agents, synthese
agents/                        # 8 agents specialises, un par cas d'usage (interface commune)
conversation_logger.py         # Journalisation des echanges dans MongoDB (best-effort)
api_app.py                     # API FastAPI (endpoints /search, /agent, /ask, ...)
app_proto.py                   # Interface Streamlit (chat "Assistant" + outils manuels)
run_app.py                     # Lance API + interface ensemble, ouvre le navigateur
eval_questions.json            # Jeu de questions de reference (mots-cles attendus)
```

## Prérequis

```bash
pip install -r requirements.txt
```

Variables d'environnement (jamais commitées — voir `.gitignore`) :

```bash
export SCOPUS_API_KEY="ta_cle_dev_elsevier"      # obligatoire pour la collecte, https://dev.elsevier.com
export SCOPUS_INSTTOKEN="ton_insttoken"          # optionnel, complement institutionnel
export OPENROUTER_API_KEY="ta_cle_openrouter"    # obligatoire pour le chatbot (planif./synthese LLM)
```

PowerShell :
```powershell
$env:SCOPUS_API_KEY = "ta_cle_dev_elsevier"
$env:SCOPUS_INSTTOKEN = "ton_insttoken"
$env:OPENROUTER_API_KEY = "ta_cle_openrouter"
```

Sans `OPENROUTER_API_KEY`, le chatbot reste utilisable (recherche hybride embeddings+BM25,
résolution floue des noms, tous les agents) mais sans planification LLM ni synthèse en langage
naturel — l'orchestrateur retombe alors sur ses règles et affiche les résultats bruts.

`MONGODB_URI` (optionnelle, défaut `mongodb://localhost:27017`) active la journalisation des
échanges (question, agent déclenché, réponse) dans MongoDB — voir
[`conversation_logger.py`](conversation_logger.py). Sans MongoDB accessible, le chatbot reste
utilisable à l'identique : la journalisation échoue silencieusement plutôt que de bloquer une
requête.

## Utilisation — pipeline batch (collecte et analyses)

```bash
# 1. Collecte complete (long, consomme le quota API)
python scripts/build_scopus_dataset.py --limit 5   # test rapide d'abord
python scripts/build_scopus_dataset.py               # run complet

# 2. Controle qualite
python scripts/qc_dataset.py

# 3. Profils d'expertise par chercheur
python scripts/build_expertise_profiles.py

# 4. Co-auteurs (pour le graphe de collaboration)
python scripts/fetch_coauthors.py

# 5. Graphe de collaboration + recommandations inter-labo
python scripts/collaboration_recommendations.py

# 6. Consortiums multi-labo
python scripts/consortium_suggestions.py

# 7. Tableau de bord des tendances (donnees + rendu HTML autonome)
python scripts/trends_dashboard_data.py
python scripts/render_dashboard.py   # -> dashboard.html a la racine du projet

# 8. Conseiller en strategie
python scripts/strategy_advisor.py

# 9. Prototype CLI initial (remplace par le chatbot ci-dessous, garde a titre de reference)
python scripts/semantic_search.py "votre question en langage naturel" --topk 10
```

Chaque script est reprenable / idempotent sur erreur réseau (checkpoints périodiques pour
`fetch_coauthors.py`).

## Utilisation — chatbot (API + interface)

Une fois le pipeline batch exécuté au moins une fois (`data/output/*.json`/`*.csv` présents) :

```bash
# 1. Construire la base SQLite a partir des donnees du pipeline
python migrate.py

# 2. Generer les embeddings (batch + dedup, quelques dizaines de secondes)
python generate_embeddings.py               # chercheurs
python generate_publication_embeddings.py   # publications

# 3. Lancer l'API et l'interface ensemble (ouvre le navigateur automatiquement)
python run_app.py
```

`run_app.py` démarre l'API FastAPI sur `http://127.0.0.1:8000` et l'interface Streamlit sur
`http://127.0.0.1:8501`. Pour les lancer séparément (utile en développement) :

```bash
python -m uvicorn api_app:app --host 127.0.0.1 --port 8000
python -m streamlit run app_proto.py --server.port 8501
```

L'interface Streamlit s'ouvre sur un onglet **Assistant** (chat en langage naturel, routé
automatiquement vers le bon agent) et un onglet **Recherche manuelle avancée** (accès direct à
chaque outil : co-chercheurs, publications, consortiums, tendances, stratégie, collaboration).

### Avec Docker

Les étapes 1-2 ci-dessus (base + embeddings) doivent avoir été faites au moins une fois en local
au préalable — les conteneurs montent `scopus_data.db` et `data/` en volume plutôt que de les
regénérer au démarrage.

```bash
# Cle OpenRouter dans un fichier .env a la racine (jamais commite, deja dans .gitignore)
echo "OPENROUTER_API_KEY=ta_cle_openrouter" > .env

docker compose up -d --build
```

Trois services démarrent : `mongo` (journalisation des conversations), `api` (FastAPI, port 8000,
attend que `mongo` soit sain) et `app` (Streamlit, port 8501, communique avec `api` via le réseau
interne Docker Compose — pas besoin de configurer `API_BASE_URL`/`MONGODB_URI` manuellement,
`docker-compose.yml` s'en charge). Le premier démarrage télécharge le modèle d'embeddings
(~500 Mo, mis en cache dans le volume `hf_cache` pour les démarrages suivants) : compter
1-2 minutes avant que `api` passe `healthy` et que `app` démarre à son tour.

```bash
docker compose logs -f        # suivre les deux services
docker compose down           # arreter et supprimer les conteneurs
```

Note technique : le `Dockerfile` installe explicitement la variante CPU-only de PyTorch
(`--index-url https://download.pytorch.org/whl/cpu`) — sans ça, pip installe par défaut la
variante CUDA (plusieurs Go de bibliothèques NVIDIA inutiles ici, aucun GPU n'étant utilisé).

### Évaluer la qualité de la recherche et du routage

```bash
python scripts/evaluate_search.py   # Hit@1/Hit@5 sur eval_questions.json (recherche de chercheurs)
python scripts/evaluate_agents.py   # routage + donnees sur eval_agents.json (les 8 agents)
```

## État d'avancement

Pipeline batch complet et validé (215/215 chercheurs, 5 708 publications) : profils
d'expertise, graphe de collaboration, consortiums, tendances, stratégie de carrière — voir
[`TRACE.md`](TRACE.md) pour le détail étape par étape.

Couche chatbot fonctionnelle : recherche hybride embeddings (index vectoriel FAISS) + BM25,
8 agents spécialisés, orchestrateur (règles + LLM + résolution floue des noms), persistance
polyglotte (SQLite pour les données structurées chercheurs/publications, MongoDB pour les logs
de conversation semi-structurés), déploiement Docker Compose (3 services), API + interface
testées de bout en bout (navigateur + evaluate_agents.py, 19/19 en routage+données). Limites
connues :
- 23/215 chercheurs sans compétences indexées (lacune de la collecte en amont, non corrigée) ;
- la synthèse LLM finale (réponse en langage naturel) reste parfois indisponible (modèle
  gratuit rate-limité) — les données brutes s'affichent toujours en repli.

Notes techniques complémentaires : [`rapport_technique.html`](rapport_technique.html) (état du
code, architecture), [`rapport_experimentation.html`](rapport_experimentation.html) (résultats
mesurés Hit@1/Hit@5 et routage 8 agents, méthodologie, limites), et un rapport d'architecture RAG
dédié (embeddings, tokenisation, bases vectorielles, chunking, déploiement) disponible en artefact
séparé.

## Sécurité

Ne jamais committer de clé API. `SCOPUS_API_KEY`, `SCOPUS_INSTTOKEN` et `OPENROUTER_API_KEY`
doivent rester en variables d'environnement locales (jamais dans le code ni dans un commit).
