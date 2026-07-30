# Scopus Collaboration Project

Pipeline de collecte bibliométrique (API Scopus/Elsevier) et d'analyse pour un outil
interne de suggestion de collaborations inter-laboratoires, appliqué aux enseignants-chercheurs
recensés dans `data/input/membrecoco.json`.

Voir [`TRACE.md`](TRACE.md) pour le journal détaillé des étapes, incidents et corrections.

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
  semantic_search.py           # Assistant de recherche semantique (BM25 + reranking LLM)
data/
  input/membrecoco.json        # Recensement source (etablissement/labo/equipe/chercheur)
  output/                      # Tous les fichiers generes (voir TRACE.md)
```

## Prérequis

```bash
pip install -r requirements.txt
```

Variables d'environnement (jamais commitées — voir `.gitignore`) :

```bash
export SCOPUS_API_KEY="ta_cle_dev_elsevier"     # obligatoire, https://dev.elsevier.com
export SCOPUS_INSTTOKEN="ton_insttoken"          # optionnel, complement institutionnel
```

PowerShell :
```powershell
$env:SCOPUS_API_KEY = "ta_cle_dev_elsevier"
$env:SCOPUS_INSTTOKEN = "ton_insttoken"
```

## Utilisation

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

# 9. Assistant de recherche semantique
python scripts/semantic_search.py "votre question en langage naturel" --topk 10
# Optionnel: export ANTHROPIC_API_KEY=... pour activer le reranking semantique par LLM
```

Chaque script est reprenable / idempotent sur erreur réseau (checkpoints périodiques pour
`fetch_coauthors.py`).

## État d'avancement

Voir la section "Prochaines étapes" de [`TRACE.md`](TRACE.md). En résumé : dataset complet
et validé (215/215 chercheurs, 5731 publications), profils d'expertise construits, graphe de
collaboration en cours de constitution (récupération des co-auteurs).

## Sécurité

Ne jamais committer de clé API. `SCOPUS_API_KEY`, `SCOPUS_INSTTOKEN` et
`ANTHROPIC_API_KEY` (optionnelle, pour le reranking sémantique) doivent rester en
variables d'environnement locales.
