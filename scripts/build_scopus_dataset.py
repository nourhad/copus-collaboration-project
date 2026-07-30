"""
Construit un dataset bibliométrique Scopus a partir de membrecoco.json.

Pour chaque enseignant_chercheur:
  1. Author Search API  -> identifie l'auteur (author-id) par nom/prenom + affiliation
  2. Author Retrieval API -> h-index, document-count, citation-count
  3. Scopus Search API (AU-ID) -> liste des publications: title, authkeywords,
     subject-area (SUBJAREA), citedby-count
  4. Abstract Retrieval API (par publication) -> resume (dc:description)

Sortie: un fichier JSON (dataset_scopus.json) + un CSV plat (dataset_scopus.csv)
au niveau "publication" (une ligne par article, avec les metriques de l'auteur
repetees), pratique pour l'entrainement d'un modele.

Pre-requis:
  pip install requests
  variables d'environnement:
    SCOPUS_API_KEY      (obligatoire - cle Elsevier Developer, https://dev.elsevier.com)
    SCOPUS_INSTTOKEN    (optionnel - ton insttoken institutionnel)

Usage:
  python build_scopus_dataset.py --input membrecoco.json --output dataset_scopus --limit 5
"""

import argparse
import csv
import json
import os
import sys
import time
import unicodedata
from pathlib import Path

import requests

BASE_URL = "https://api.elsevier.com/content"
AFFIL_HINT = "Hassan II"  # utilise pour desambiguiser l'auteur (universite de rattachement)

SESSION = requests.Session()

REQUEST_COUNTS = {
    "search/author": 0,
    "author/author_id": 0,
    "search/scopus": 0,
    "abstract/scopus_id": 0,
}


def _endpoint_key(path: str) -> str:
    for key in REQUEST_COUNTS:
        if path.startswith(key):
            return key
    return path


def build_headers():
    api_key = os.environ.get("SCOPUS_API_KEY")
    insttoken = os.environ.get("SCOPUS_INSTTOKEN")
    if not api_key:
        sys.exit(
            "ERREUR: la variable d'environnement SCOPUS_API_KEY est manquante.\n"
            "Cree une app sur https://dev.elsevier.com pour obtenir une cle,\n"
            "puis: setx SCOPUS_API_KEY \"ta_cle\"  (PowerShell: $env:SCOPUS_API_KEY=\"ta_cle\")"
        )
    headers = {"Accept": "application/json", "X-ELS-APIKey": api_key}
    if insttoken:
        headers["X-ELS-Insttoken"] = insttoken
    return headers


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def split_name(enseignant_chercheur: str):
    # format observe: "PRENOM.NOM"
    parts = enseignant_chercheur.split(".", 1)
    if len(parts) != 2:
        return enseignant_chercheur, ""
    prenom, nom = parts
    return prenom.strip(), nom.strip()


def api_get(path: str, params: dict, headers: dict, retries: int = 3, backoff: float = 2.0):
    url = f"{BASE_URL}/{path}"
    key = _endpoint_key(path)
    REQUEST_COUNTS[key] = REQUEST_COUNTS.get(key, 0) + 1
    for attempt in range(1, retries + 1):
        resp = SESSION.get(url, params=params, headers=headers, timeout=30)
        if resp.status_code == 200:
            return resp.json()
        if resp.status_code == 429:
            wait = backoff * attempt
            print(f"  [rate-limited] pause {wait:.0f}s...")
            time.sleep(wait)
            continue
        if resp.status_code == 401:
            sys.exit(f"ERREUR 401 (auth) sur {url} — verifie SCOPUS_API_KEY / SCOPUS_INSTTOKEN.")
        # 404 / no result -> retourne None sans planter
        print(f"  [warn] {resp.status_code} sur {url}: {resp.text[:200]}")
        return None
    return None


def find_author_id(prenom: str, nom: str, headers: dict):
    query = f"AUTHLASTNAME({nom}) AND AUTHFIRST({prenom}) AND AFFIL({AFFIL_HINT})"
    data = api_get(
        "search/author",
        {"query": query, "count": 5},
        headers,
    )
    if not data:
        return None
    entries = data.get("search-results", {}).get("entry", [])
    if not entries or "error" in entries[0]:
        # retente sans le filtre d'affiliation
        query2 = f"AUTHLASTNAME({nom}) AND AUTHFIRST({prenom})"
        data = api_get("search/author", {"query": query2, "count": 5}, headers)
        entries = (data or {}).get("search-results", {}).get("entry", [])
        if not entries or "error" in entries[0]:
            return None
    return entries[0].get("dc:identifier", "").replace("AUTHOR_ID:", "")


def get_author_metrics(author_id: str, headers: dict):
    data = api_get(
        f"author/author_id/{author_id}",
        {"field": "h-index,document-count,citation-count,eid,preferred-name"},
        headers,
    )
    if not data:
        return {}
    responses = data.get("author-retrieval-response") or [{}]
    core = responses[0] if responses else {}
    coredata = core.get("coredata") or {}
    return {
        "author_id": author_id,
        "h_index": core.get("h-index"),
        "document_count": coredata.get("document-count"),
        "citation_count": coredata.get("citation-count"),
    }


def get_abstract(scopus_id: str, headers: dict):
    if not scopus_id:
        return None
    raw_id = scopus_id.split(":", 1)[-1]  # "SCOPUS_ID:85012345678" -> "85012345678"
    data = api_get(
        f"abstract/scopus_id/{raw_id}",
        {"field": "dc:description"},
        headers,
    )
    if not data:
        return None
    response = data.get("abstracts-retrieval-response") or {}
    core = response.get("coredata") or {}
    return core.get("dc:description")


def get_publications(author_id: str, headers: dict, max_records: int = 200, with_abstract: bool = True):
    pubs = []
    start = 0
    page_size = 25
    while start < max_records:
        data = api_get(
            "search/scopus",
            {
                "query": f"AU-ID({author_id})",
                "count": page_size,
                "start": start,
                "field": "dc:title,authkeywords,subject-area,citedby-count,prism:coverDate,dc:identifier",
            },
            headers,
        )
        if not data:
            break
        results = data.get("search-results", {})
        entries = results.get("entry", [])
        if not entries or "error" in entries[0]:
            break
        for e in entries:
            scopus_id = e.get("dc:identifier")
            abstract = get_abstract(scopus_id, headers) if with_abstract else None
            if with_abstract:
                time.sleep(0.3)  # 1 requete Abstract Retrieval en plus par article
            pubs.append({
                "scopus_id": scopus_id,
                "title": e.get("dc:title"),
                "abstract": abstract,
                "authkeywords": e.get("authkeywords"),
                "cover_date": e.get("prism:coverDate"),
                "citedby_count": e.get("citedby-count"),
                "subject_areas": [
                    sa.get("$", sa) if isinstance(sa, dict) else sa
                    for sa in e.get("subject-area", [])
                ] if isinstance(e.get("subject-area"), list) else e.get("subject-area"),
            })
        total = int(results.get("opensearch:totalResults", 0))
        start += page_size
        if start >= total:
            break
        time.sleep(0.3)  # respect du rate limit
    return pubs


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default=str(Path(__file__).resolve().parent.parent / "data" / "input" / "membrecoco.json"))
    parser.add_argument("--output", default=str(Path(__file__).resolve().parent.parent / "data" / "output" / "dataset_scopus"))
    parser.add_argument("--limit", type=int, default=None, help="limiter le nb de chercheurs (test)")
    parser.add_argument("--sleep", type=float, default=0.5, help="pause entre chercheurs (s)")
    parser.add_argument("--no-abstract", action="store_true", help="ne pas recuperer les resumes (plus rapide, moins de quota)")
    args = parser.parse_args()

    headers = build_headers()

    in_path = Path(args.input)
    membres = json.loads(in_path.read_text(encoding="utf-8"))["membres"]
    if args.limit:
        membres = membres[: args.limit]

    dataset = []
    for i, m in enumerate(membres, 1):
        name = m["enseignant_chercheur"]
        prenom, nom = split_name(name)
        print(f"[{i}/{len(membres)}] {name} ...")

        author_id = find_author_id(prenom, nom, headers)
        if not author_id:
            print("  -> auteur non trouve sur Scopus, ligne conservee sans donnees Scopus")
            dataset.append({**m})
            time.sleep(args.sleep)
            continue

        metrics = get_author_metrics(author_id, headers)
        pubs = get_publications(author_id, headers, with_abstract=not args.no_abstract)

        for pub in pubs:
            dataset.append({
                **{k: v for k, v in m.items()},
                **metrics,
                **pub,
            })

        if not pubs:
            # garder une ligne meme sans publication recuperee
            dataset.append({**m, **metrics})

        time.sleep(args.sleep)

    out_json = Path(f"{args.output}.json")
    out_csv = Path(f"{args.output}.csv")

    out_json.write_text(json.dumps(dataset, ensure_ascii=False, indent=2), encoding="utf-8")

    if dataset:
        fieldnames = sorted({k for row in dataset for k in row.keys()})
        with out_csv.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for row in dataset:
                writer.writerow(row)

    total_requests = sum(REQUEST_COUNTS.values())
    print(f"\nTermine: {len(dataset)} lignes -> {out_json} / {out_csv}")
    print(f"\nRequetes API consommees (total: {total_requests}):")
    for endpoint, count in REQUEST_COUNTS.items():
        print(f"  {endpoint:<22} {count}")


if __name__ == "__main__":
    main()
