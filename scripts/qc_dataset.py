"""
Controle qualite du dataset Scopus construit par build_scopus_dataset.py.

Detecte les chercheurs suspects (probable homonymie / mauvais author_id):
  - nb de publications recuperees tres different du document_count declare par Scopus
  - author_id trouve mais aucune publication recuperee alors que document_count > 0
  - plusieurs chercheurs du meme nom de famille pointant vers le meme author_id (doublon)

Sortie: qc_report.csv (un chercheur par ligne, trie par ecart decroissant)
"""

import csv
import json
from collections import defaultdict
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "output"
IN_PATH = DATA_DIR / "dataset_scopus_final.json"
OUT_PATH = DATA_DIR / "qc_report.csv"


def to_int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def main():
    rows = json.loads(IN_PATH.read_text(encoding="utf-8"))

    by_author = defaultdict(list)
    for r in rows:
        by_author[r["enseignant_chercheur"]].append(r)

    # detecter les author_id reutilises par plusieurs chercheurs
    author_id_to_names = defaultdict(set)
    for r in rows:
        aid = r.get("author_id")
        if aid:
            author_id_to_names[aid].add(r["enseignant_chercheur"])
    shared_ids = {aid: names for aid, names in author_id_to_names.items() if len(names) > 1}

    report = []
    for name, recs in by_author.items():
        first = recs[0]
        author_id = first.get("author_id")
        doc_count = to_int(first.get("document_count"))
        h_index = first.get("h_index")
        pubs_recuperees = sum(1 for r in recs if r.get("scopus_id"))

        ecart = None
        if doc_count is not None:
            ecart = pubs_recuperees - doc_count

        flags = []
        if not author_id:
            flags.append("AUTEUR_NON_TROUVE")
        if author_id and doc_count is not None and doc_count > 0 and pubs_recuperees == 0:
            flags.append("0_PUB_RECUPEREE_MALGRE_DOC_COUNT")
        if doc_count is not None and doc_count > 0 and ecart is not None and abs(ecart) > max(3, doc_count * 0.5):
            flags.append("ECART_IMPORTANT_DOC_COUNT")
        if author_id in shared_ids:
            flags.append(f"AUTHOR_ID_PARTAGE_AVEC:{'|'.join(shared_ids[author_id] - {name})}")

        report.append({
            "enseignant_chercheur": name,
            "laboratoire": first.get("laboratoire"),
            "equipe": first.get("equipe"),
            "author_id": author_id,
            "h_index": h_index,
            "document_count_scopus": doc_count,
            "publications_recuperees": pubs_recuperees,
            "ecart": ecart,
            "flags": "; ".join(flags),
        })

    report.sort(key=lambda r: (r["ecart"] is None, -(abs(r["ecart"]) if r["ecart"] is not None else 0)))

    with OUT_PATH.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(report[0].keys()))
        writer.writeheader()
        writer.writerows(report)

    n_flagged = sum(1 for r in report if r["flags"])
    print(f"{len(report)} chercheurs analyses, {n_flagged} avec au moins un flag.")
    print(f"Rapport: {OUT_PATH}")

    print("\nTop 15 ecarts:")
    for r in report[:15]:
        print(f"  {r['enseignant_chercheur']:<30} doc_count={r['document_count_scopus']} "
              f"recuperees={r['publications_recuperees']} ecart={r['ecart']} flags={r['flags']}")


if __name__ == "__main__":
    main()
