"""
Prepare les donnees pour le Tableau de Bord des Tendances :
  - volumétrie annuelle de publications
  - sujets émergents (comparaison de frequence de termes periode recente vs anterieure)
  - reseau de collaboration (nodes/edges) exportable pour visualisation

Sortie: data/output/dashboard_data.json (une seule source pour le dashboard HTML)
"""

import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

import networkx as nx
from sklearn.feature_extraction.text import CountVectorizer, ENGLISH_STOP_WORDS

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "output"

FRENCH_STOPWORDS = {
    "le", "la", "les", "de", "des", "du", "un", "une", "et", "en", "dans", "sur",
    "pour", "par", "au", "aux", "ce", "ces", "cette", "son", "sa", "ses", "leur",
    "leurs", "nous", "vous", "ils", "elles", "est", "sont", "avec", "sans", "plus",
    "que", "qui", "dont", "ou", "mais", "donc", "or", "ni", "car", "se", "ne", "pas",
}
EXTRA_STOPWORDS = {
    "study", "results", "using", "based", "paper", "approach", "method", "methods",
    "analysis", "case", "used", "proposed", "novel", "also", "however", "propose",
}
STOPWORDS = list(set(ENGLISH_STOP_WORDS) | FRENCH_STOPWORDS | EXTRA_STOPWORDS)

RECENT_YEARS = {"2023", "2024", "2025", "2026"}
PRIOR_YEARS = {"2019", "2020", "2021", "2022"}
MIN_RECENT_COUNT = 8


def build_text(rec) -> str:
    parts = []
    if rec.get("title"):
        parts.append(str(rec["title"]))
    if rec.get("authkeywords"):
        parts.append(str(rec["authkeywords"]).replace("|", " "))
    return " ".join(parts)


def yearly_counts(rows):
    counts = Counter()
    for r in rows:
        cd = r.get("cover_date")
        if cd and len(cd) >= 4:
            counts[cd[:4]] += 1
    return dict(sorted(counts.items()))


def emerging_topics(rows):
    recent_texts, prior_texts = [], []
    for r in rows:
        cd = r.get("cover_date")
        if not cd or len(cd) < 4:
            continue
        year = cd[:4]
        text = build_text(r)
        if not text.strip():
            continue
        if year in RECENT_YEARS:
            recent_texts.append(text)
        elif year in PRIOR_YEARS:
            prior_texts.append(text)

    vectorizer = CountVectorizer(stop_words=STOPWORDS, ngram_range=(1, 2), min_df=2, max_features=5000)
    all_texts = recent_texts + prior_texts
    vectorizer.fit(all_texts)
    vocab = vectorizer.get_feature_names_out()

    recent_counts = vectorizer.transform(recent_texts).sum(axis=0).A1 if recent_texts else [0] * len(vocab)
    prior_counts = vectorizer.transform(prior_texts).sum(axis=0).A1 if prior_texts else [0] * len(vocab)

    n_recent = max(len(recent_texts), 1)
    n_prior = max(len(prior_texts), 1)

    topics = []
    for i, term in enumerate(vocab):
        rc, pc = int(recent_counts[i]), int(prior_counts[i])
        if rc < MIN_RECENT_COUNT:
            continue
        recent_rate = rc / n_recent
        prior_rate = pc / n_prior
        growth = (recent_rate - prior_rate) / (prior_rate + 0.001)
        topics.append({"terme": term, "occurrences_recentes": rc, "occurrences_anterieures": pc, "croissance": round(growth, 2)})

    topics.sort(key=lambda t: -t["croissance"])
    return topics[:30], len(recent_texts), len(prior_texts)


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
    return meta, rows


def build_network(researcher_meta):
    known_author_ids = {m["author_id"]: n for n, m in researcher_meta.items() if m["author_id"]}
    coauthors_by_pub = json.loads((DATA_DIR / "coauthors_by_pub.json").read_text(encoding="utf-8"))

    graph = nx.Graph()
    graph.add_nodes_from(researcher_meta.keys())
    for authors in coauthors_by_pub.values():
        matched = {known_author_ids[a["authid"]] for a in authors if a.get("authid") in known_author_ids}
        for n1, n2 in combinations(sorted(matched), 2):
            if graph.has_edge(n1, n2):
                graph[n1][n2]["weight"] += 1
            else:
                graph.add_edge(n1, n2, weight=1)

    # ne garder que les chercheurs connectes (isoles = pas informatif dans le viz reseau)
    connected_nodes = {n for n in graph.nodes if graph.degree(n) > 0}

    lab_counts = Counter(researcher_meta[n]["laboratoire"] for n in connected_nodes)
    top_labs = {lab for lab, _ in lab_counts.most_common(7)}

    nodes = []
    for n in connected_nodes:
        m = researcher_meta[n]
        lab = m["laboratoire"] if m["laboratoire"] in top_labs else "Autres"
        nodes.append({
            "id": n,
            "laboratoire": lab,
            "laboratoire_complet": m["laboratoire"],
            "h_index": int(m["h_index"]) if m["h_index"] not in (None, "") else 0,
            "degree": graph.degree(n),
        })

    edges = [{"source": u, "target": v, "weight": d["weight"]} for u, v, d in graph.edges(data=True)]

    return nodes, edges, sorted(top_labs)


def main():
    researcher_meta, rows = load_researcher_meta()

    yc = yearly_counts(rows)
    topics, n_recent, n_prior = emerging_topics(rows)
    nodes, edges, top_labs = build_network(researcher_meta)

    dashboard = {
        "yearly_counts": yc,
        "emerging_topics": topics,
        "topics_meta": {"n_publications_recentes": n_recent, "n_publications_anterieures": n_prior,
                         "periode_recente": sorted(RECENT_YEARS), "periode_anterieure": sorted(PRIOR_YEARS)},
        "network": {"nodes": nodes, "edges": edges, "top_laboratoires": top_labs},
        "stats": {
            "nb_chercheurs": len(researcher_meta),
            "nb_publications": len(rows),
            "nb_chercheurs_connectes": len(nodes),
            "nb_collaborations": len(edges),
        },
    }

    out_path = DATA_DIR / "dashboard_data.json"
    out_path.write_text(json.dumps(dashboard, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Annees couvertes: {min(yc)}-{max(yc)}")
    print(f"Sujets emergents: {len(topics)} (base: {n_recent} pubs recentes 2023-2026 vs {n_prior} pubs 2019-2022)")
    print(f"Reseau: {len(nodes)} chercheurs connectes, {len(edges)} collaborations, labos: {top_labs}")
    print(f"-> {out_path}")
    print("\nTop 10 sujets emergents:")
    for t in topics[:10]:
        print(f"  {t['terme']:<30} recent={t['occurrences_recentes']:<4} anterieur={t['occurrences_anterieures']:<4} croissance={t['croissance']}")


if __name__ == "__main__":
    main()
