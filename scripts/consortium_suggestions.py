"""
Suggestions de CONSORTIUMS multi-laboratoires (extension du moteur de collaboration).

Principe: clustering thematique (KMeans sur profils TF-IDF) des chercheurs, puis on ne
retient comme "consortium candidat" que les clusters qui melangent au moins 2 laboratoires
differents (un cluster mono-labo n'est pas une suggestion utile: ces chercheurs travaillent
deja probablement ensemble).

Sortie: data/output/consortium_suggestions.csv
  un consortium par ligne: labos representes, membres, termes communs, densite de
  collaboration existante interne (proportion de paires deja connectees dans le graphe)
"""

import csv
import json
from itertools import combinations
from pathlib import Path

import networkx as nx
import numpy as np
import scipy.sparse as sp
from sklearn.cluster import KMeans

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "output"
N_CLUSTERS = 20
MIN_LABS_IN_CLUSTER = 2
MIN_MEMBERS = 3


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


def build_existing_graph(researcher_meta):
    known_author_ids = {m["author_id"]: n for n, m in researcher_meta.items() if m["author_id"]}
    coauthors_by_pub = json.loads((DATA_DIR / "coauthors_by_pub.json").read_text(encoding="utf-8"))
    graph = nx.Graph()
    graph.add_nodes_from(researcher_meta.keys())
    for authors in coauthors_by_pub.values():
        matched = {known_author_ids[a["authid"]] for a in authors if a.get("authid") in known_author_ids}
        for n1, n2 in combinations(sorted(matched), 2):
            graph.add_edge(n1, n2)
    return graph


def main():
    researcher_meta = load_researcher_meta()
    graph = build_existing_graph(researcher_meta)

    matrix = sp.load_npz(DATA_DIR / "profiles_matrix.npz")
    names = json.loads((DATA_DIR / "profiles_names.json").read_text(encoding="utf-8"))
    profiles = json.loads((DATA_DIR / "researcher_profiles.json").read_text(encoding="utf-8"))

    valid_idx = [i for i, n in enumerate(names) if profiles.get(n, {}).get("n_publications_avec_texte", 0) > 0]
    valid_names = [names[i] for i in valid_idx]
    sub_matrix = matrix[valid_idx]

    kmeans = KMeans(n_clusters=N_CLUSTERS, random_state=42, n_init=10)
    labels = kmeans.fit_predict(sub_matrix)

    clusters = {}
    for name, label in zip(valid_names, labels):
        clusters.setdefault(int(label), []).append(name)

    rows = []
    for cluster_id, members in clusters.items():
        labs = {researcher_meta[m]["laboratoire"] for m in members}
        if len(labs) < MIN_LABS_IN_CLUSTER or len(members) < MIN_MEMBERS:
            continue

        pairs = list(combinations(members, 2))
        n_existing = sum(1 for m1, m2 in pairs if graph.has_edge(m1, m2))
        density = n_existing / len(pairs) if pairs else 0.0

        term_sets = [set(profiles[m]["top_termes"]) for m in members]
        common_terms = set.intersection(*term_sets) if term_sets else set()
        if not common_terms:
            # a defaut de termes communs a TOUS, prendre les termes les plus frequents dans le cluster
            from collections import Counter
            counter = Counter()
            for s in term_sets:
                counter.update(s)
            common_terms = {t for t, c in counter.most_common(6)}

        avg_h = np.mean([
            int(researcher_meta[m]["h_index"]) for m in members
            if researcher_meta[m]["h_index"] not in (None, "")
        ]) if members else 0

        rows.append({
            "consortium_id": cluster_id,
            "nb_membres": len(members),
            "nb_laboratoires": len(labs),
            "laboratoires": " | ".join(sorted(labs)),
            "membres": " | ".join(sorted(members)),
            "termes_partages": ", ".join(sorted(common_terms)),
            "densite_collaboration_existante": f"{density:.2f}",
            "h_index_moyen": f"{avg_h:.1f}",
        })

    rows.sort(key=lambda r: (r["nb_laboratoires"], r["nb_membres"]), reverse=True)

    out_path = DATA_DIR / "consortium_suggestions.csv"
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else [
            "consortium_id", "nb_membres", "nb_laboratoires", "laboratoires",
            "membres", "termes_partages", "densite_collaboration_existante", "h_index_moyen",
        ])
        writer.writeheader()
        writer.writerows(rows)

    print(f"{len(clusters)} clusters thematiques (k={N_CLUSTERS}), "
          f"{len(rows)} consortiums candidats (>= {MIN_LABS_IN_CLUSTER} labos, >= {MIN_MEMBERS} membres)")
    print(f"-> {out_path}\n")
    print("Top consortiums (par nb de labos / membres):")
    for r in rows[:8]:
        print(f"  #{r['consortium_id']}: {r['nb_membres']} membres, {r['nb_laboratoires']} labos, "
              f"densite collab existante={r['densite_collaboration_existante']} "
              f"[{r['termes_partages'][:60]}]")


if __name__ == "__main__":
    main()
