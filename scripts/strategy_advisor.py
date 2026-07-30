"""
Conseiller en Strategie (MVP, limite aux donnees disponibles).

IMPORTANT - ce qui N'EST PAS couvert : les recommandations de REVUES a fort impact
necessitent des metriques de revues (CiteScore/SJR via Scopus Serial Title API), non
collectees dans ce pipeline. Cette brique se limite a ce que les donnees permettent :

1. Verifie sur nos donnees si la collaboration (inter-labo, connue de notre graphe)
   est associee a plus de citations -> justifie ou non "collabore pour progresser".
2. Identifie les sujets a la fois EMERGENTS (voir dashboard_data.json) et bien cites
   -> "sujets porteurs" au sens strict (donnees, pas intuition).
3. Pour chaque chercheur : sa position (percentile h-index/citations dans le
   recensement), les sujets porteurs qui recoupent son propre profil TF-IDF, et son
   meilleur partenaire de collaboration recommande (reprend collaboration_recommendations.csv).

Sortie: data/output/strategy_recommendations.csv (une ligne par chercheur)
        + impression d'un resume des constats generaux (collaboration/citations, sujets porteurs)
"""

import csv
import json
from itertools import combinations
from pathlib import Path

import numpy as np

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "output"


def to_int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def load_data():
    rows = json.loads((DATA_DIR / "dataset_scopus_final.json").read_text(encoding="utf-8"))
    dashboard = json.loads((DATA_DIR / "dashboard_data.json").read_text(encoding="utf-8"))
    profiles = json.loads((DATA_DIR / "researcher_profiles.json").read_text(encoding="utf-8"))
    coauthors_by_pub = json.loads((DATA_DIR / "coauthors_by_pub.json").read_text(encoding="utf-8"))
    return rows, dashboard, profiles, coauthors_by_pub


def researcher_meta_from_rows(rows):
    meta = {}
    for r in rows:
        name = r["enseignant_chercheur"]
        if name not in meta:
            meta[name] = {
                "author_id": r.get("author_id"),
                "laboratoire": r.get("laboratoire"),
                "equipe": r.get("equipe"),
                "h_index": to_int(r.get("h_index")),
                "citation_count": to_int(r.get("citation_count")),
            }
    return meta


def main():
    rows, dashboard, profiles, coauthors_by_pub = load_data()
    researcher_meta = researcher_meta_from_rows(rows)
    known_author_ids = {m["author_id"]: n for n, m in researcher_meta.items() if m["author_id"]}

    # --- Constat 1: collaboration interne (>=2 chercheurs connus) vs citations ---
    pub_internal_coauthor_count = {}
    for scopus_id, authors in coauthors_by_pub.items():
        matched = {a["authid"] for a in authors if a.get("authid") in known_author_ids}
        pub_internal_coauthor_count[scopus_id] = len(matched)

    solo_cites, collab_cites = [], []
    for r in rows:
        sid = r.get("scopus_id")
        cb = r.get("citedby_count")
        if not sid or cb is None:
            continue
        n_internal = pub_internal_coauthor_count.get(sid, 0)
        if n_internal >= 2:
            collab_cites.append(to_int(cb))
        else:
            solo_cites.append(to_int(cb))

    avg_solo = np.mean(solo_cites) if solo_cites else 0
    avg_collab = np.mean(collab_cites) if collab_cites else 0

    print("=== Constat 1: collaboration inter-chercheurs (recensement) vs citations ===")
    print(f"  Publications avec 1 seul auteur connu du recensement : {len(solo_cites)}, moyenne citations = {avg_solo:.1f}")
    print(f"  Publications co-signees par >=2 chercheurs du recensement : {len(collab_cites)}, moyenne citations = {avg_collab:.1f}")
    if avg_collab > avg_solo:
        ratio = (avg_collab / avg_solo - 1) * 100 if avg_solo else 0
        print(f"  -> Sur nos donnees, la co-publication interne est associee a +{ratio:.0f}% de citations en moyenne.")
    else:
        print("  -> Sur nos donnees, pas d'avantage citationnel net a la co-publication interne.")

    # --- Constat 2: sujets porteurs = emergents ET bien cites ---
    topic_citations = {}
    for r in rows:
        cb = r.get("citedby_count")
        title = (r.get("title") or "").lower()
        kw = (r.get("authkeywords") or "").lower()
        text = title + " " + kw
        if cb is None:
            continue
        for topic in dashboard["emerging_topics"]:
            term = topic["terme"]
            if term in text:
                topic_citations.setdefault(term, []).append(to_int(cb))

    porteurs = []
    for topic in dashboard["emerging_topics"]:
        term = topic["terme"]
        cites = topic_citations.get(term, [])
        avg_cite = np.mean(cites) if cites else 0
        porteurs.append({"terme": term, "croissance": topic["croissance"], "citations_moyennes": round(avg_cite, 1), "n_pubs": len(cites)})
    porteurs.sort(key=lambda t: -(t["croissance"] * (1 + t["citations_moyennes"])))

    print("\n=== Constat 2: sujets porteurs (emergents + bien cites) ===")
    for t in porteurs[:8]:
        print(f"  {t['terme']:<25} croissance=x{t['croissance']:<6} citations_moy={t['citations_moyennes']:<6} (n={t['n_pubs']})")

    # --- Recommandations par chercheur ---
    h_indices = [m["h_index"] for m in researcher_meta.values()]
    h_indices_sorted = sorted(h_indices)

    def percentile(v):
        if not h_indices_sorted:
            return 0
        import bisect
        rank = bisect.bisect_left(h_indices_sorted, v)
        return round(100 * rank / len(h_indices_sorted), 1)

    # meilleur partenaire recommande par chercheur (depuis collaboration_recommendations.csv)
    best_partner = {}
    rec_path = DATA_DIR / "collaboration_recommendations.csv"
    if rec_path.exists():
        with rec_path.open(encoding="utf-8") as f:
            for row in csv.DictReader(f):
                for a, b in [(row["chercheur_1"], row["chercheur_2"]), (row["chercheur_2"], row["chercheur_1"])]:
                    if a not in best_partner:
                        best_partner[a] = (b, row["similarite_thematique"])

    top_porteur_terms = {t["terme"] for t in porteurs[:15]}

    out_rows = []
    for name, meta in researcher_meta.items():
        profile = profiles.get(name, {})
        own_terms = set(profile.get("top_termes", []))
        aligned_topics = own_terms & top_porteur_terms
        partner, sim = best_partner.get(name, ("", ""))

        out_rows.append({
            "enseignant_chercheur": name,
            "laboratoire": meta["laboratoire"],
            "h_index": meta["h_index"],
            "percentile_h_index_recensement": percentile(meta["h_index"]),
            "citation_count": meta["citation_count"],
            "sujets_porteurs_alignes_avec_profil": "; ".join(sorted(aligned_topics)) or "-",
            "partenaire_collaboration_suggere": partner,
            "similarite_partenaire": sim,
        })

    out_rows.sort(key=lambda r: -r["h_index"])
    out_path = DATA_DIR / "strategy_recommendations.csv"
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        writer.writeheader()
        writer.writerows(out_rows)

    porteurs_path = DATA_DIR / "sujets_porteurs.csv"
    with porteurs_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(porteurs[0].keys()))
        writer.writeheader()
        writer.writerows(porteurs)

    print(f"\n-> {out_path} ({len(out_rows)} chercheurs)")
    print(f"-> {porteurs_path} ({len(porteurs)} sujets)")
    print("\nNOTE: pas de recommandation de revues (CiteScore/SJR non collecte) - voir TRACE.md.")


if __name__ == "__main__":
    main()
