"""
Moteur de collaboration (MVP).

1. Construit le graphe des collaborations EXISTANTES entre les 215 chercheurs,
   a partir des co-auteurs partages sur une meme publication (data/output/coauthors_by_pub.json),
   en ne retenant que les co-auteurs identifiables (author_id connu dans notre recensement).
2. Calcule la similarite cosinus entre profils d'expertise TF-IDF (data/output/profiles_matrix.npz).
3. Recommande des paires de chercheurs de LABORATOIRES DIFFERENTS, avec forte similarite
   thematique, qui n'ont PAS deja collabore (absents du graphe existant).

Sorties (data/output/):
  - collaboration_existing_edges.csv   : collaborations deja connues (chercheur1, chercheur2, nb_pubs_communes)
  - collaboration_recommendations.csv  : paires recommandees, triees par similarite decroissante
"""

import csv
import json
from itertools import combinations
from pathlib import Path

import networkx as nx
import numpy as np
import scipy.sparse as sp
from sklearn.metrics.pairwise import cosine_similarity

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "output"

TOP_N_RECOMMENDATIONS = 200


def load_researcher_meta():
    rows = json.loads((DATA_DIR / "dataset_scopus_final.json").read_text(encoding="utf-8"))
    meta = {}
    for r in rows:
        name = r["enseignant_chercheur"]
        if name not in meta:
            meta[name] = {
                "author_id": r.get("author_id"),
                "laboratoire": r.get("laboratoire"),
                "equipe": r.get("equipe"),
                "h_index": r.get("h_index"),
            }
        elif not meta[name]["author_id"] and r.get("author_id"):
            meta[name]["author_id"] = r.get("author_id")
    return meta


def build_collaboration_graph(researcher_meta):
    known_author_ids = {
        m["author_id"]: name for name, m in researcher_meta.items() if m["author_id"]
    }

    coauthors_by_pub = json.loads((DATA_DIR / "coauthors_by_pub.json").read_text(encoding="utf-8"))

    graph = nx.Graph()
    graph.add_nodes_from(researcher_meta.keys())

    for scopus_id, authors in coauthors_by_pub.items():
        matched = {
            known_author_ids[a["authid"]]
            for a in authors
            if a.get("authid") in known_author_ids
        }
        for n1, n2 in combinations(sorted(matched), 2):
            if graph.has_edge(n1, n2):
                graph[n1][n2]["weight"] += 1
                graph[n1][n2]["publications"].append(scopus_id)
            else:
                graph.add_edge(n1, n2, weight=1, publications=[scopus_id])

    return graph


def save_existing_edges(graph):
    out_path = DATA_DIR / "collaboration_existing_edges.csv"
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["chercheur_1", "chercheur_2", "nb_publications_communes"])
        for n1, n2, data in sorted(graph.edges(data=True), key=lambda e: -e[2]["weight"]):
            writer.writerow([n1, n2, data["weight"]])
    return out_path


def load_profiles():
    matrix = sp.load_npz(DATA_DIR / "profiles_matrix.npz")
    names = json.loads((DATA_DIR / "profiles_names.json").read_text(encoding="utf-8"))
    profiles = json.loads((DATA_DIR / "researcher_profiles.json").read_text(encoding="utf-8"))
    return matrix, names, profiles


def generate_recommendations(graph, researcher_meta, matrix, names, profiles):
    valid_idx = [
        i for i, n in enumerate(names)
        if profiles.get(n, {}).get("n_publications_avec_texte", 0) > 0
    ]
    sim = cosine_similarity(matrix[valid_idx])

    candidates = []
    for a, i in enumerate(valid_idx):
        for b, j in enumerate(valid_idx):
            if b <= a:
                continue
            n1, n2 = names[i], names[j]
            m1, m2 = researcher_meta[n1], researcher_meta[n2]
            if m1["laboratoire"] == m2["laboratoire"]:
                continue  # on cible la collaboration INTER-labo
            if graph.has_edge(n1, n2):
                continue  # deja des co-publications connues
            score = sim[a, b]
            if score <= 0:
                continue
            common_terms = set(profiles[n1]["top_termes"]) & set(profiles[n2]["top_termes"])
            candidates.append((score, n1, n2, m1, m2, common_terms))

    candidates.sort(key=lambda c: -c[0])
    return candidates[:TOP_N_RECOMMENDATIONS]


def save_recommendations(candidates):
    out_path = DATA_DIR / "collaboration_recommendations.csv"
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "chercheur_1", "laboratoire_1", "equipe_1", "h_index_1",
            "chercheur_2", "laboratoire_2", "equipe_2", "h_index_2",
            "similarite_thematique", "termes_communs",
        ])
        for score, n1, n2, m1, m2, common_terms in candidates:
            writer.writerow([
                n1, m1["laboratoire"], m1["equipe"], m1["h_index"],
                n2, m2["laboratoire"], m2["equipe"], m2["h_index"],
                f"{score:.4f}", "; ".join(sorted(common_terms)),
            ])
    return out_path


def main():
    researcher_meta = load_researcher_meta()
    graph = build_collaboration_graph(researcher_meta)

    n_isolated = sum(1 for n in graph.nodes if graph.degree(n) == 0)
    print(f"Graphe de collaboration existant: {graph.number_of_nodes()} chercheurs, "
          f"{graph.number_of_edges()} collaborations connues, {n_isolated} chercheurs isoles")
    edges_path = save_existing_edges(graph)
    print(f"-> {edges_path}")

    matrix, names, profiles = load_profiles()
    candidates = generate_recommendations(graph, researcher_meta, matrix, names, profiles)
    rec_path = save_recommendations(candidates)
    print(f"{len(candidates)} recommandations generees -> {rec_path}")

    print("\nTop 10 recommandations:")
    for score, n1, n2, m1, m2, common_terms in candidates[:10]:
        print(f"  {score:.3f}  {n1} ({m1['laboratoire']})  <->  {n2} ({m2['laboratoire']})  "
              f"[{', '.join(list(common_terms)[:4])}]")


if __name__ == "__main__":
    main()
