"""
Enrichit le dataset avec la liste des co-auteurs de chaque publication
(necessaire pour construire le graphe de collaborations existantes).

Lit dataset_scopus_final.json, appelle Scopus Search API par scopus_id
unique (field=author), et ecrit coauthors_by_pub.json:
  { "SCOPUS_ID:123": [{"authid": "...", "authname": "..."}, ...], ... }
"""

import json
import os
import sys
import time
from pathlib import Path

import requests

BASE_URL = "https://api.elsevier.com/content"
SESSION = requests.Session()


def build_headers():
    api_key = os.environ.get("SCOPUS_API_KEY")
    insttoken = os.environ.get("SCOPUS_INSTTOKEN")
    if not api_key:
        sys.exit("ERREUR: SCOPUS_API_KEY manquante.")
    headers = {"Accept": "application/json", "X-ELS-APIKey": api_key}
    if insttoken:
        headers["X-ELS-Insttoken"] = insttoken
    return headers


def get_coauthors(raw_id: str, headers: dict, retries: int = 5, backoff: float = 2.0):
    url = f"{BASE_URL}/search/scopus"
    # NB: "SCOPUS_ID(...)" n'est pas un champ de requete valide (400 INVALID_INPUT).
    # Le format correct pour cibler un document precis par son identifiant Scopus est EID.
    params = {"query": f"EID(2-s2.0-{raw_id})", "field": "author"}
    for attempt in range(1, retries + 1):
        try:
            resp = SESSION.get(url, params=params, headers=headers, timeout=30)
        except requests.exceptions.RequestException as e:
            wait = backoff * attempt
            print(f"  [network-error] {e.__class__.__name__}, pause {wait:.0f}s...")
            time.sleep(wait)
            continue
        if resp.status_code == 200:
            data = resp.json()
            entries = data.get("search-results", {}).get("entry", [])
            if not entries or "error" in entries[0]:
                return []
            authors = entries[0].get("author", [])
            return [
                {"authid": a.get("authid"), "authname": a.get("authname")}
                for a in authors
            ]
        if resp.status_code == 429:
            wait = backoff * attempt
            time.sleep(wait)
            continue
        if resp.status_code == 401:
            sys.exit("ERREUR 401 (auth).")
        print(f"  [warn] {resp.status_code} sur scopus_id={raw_id}: {resp.text[:150]}")
        return []
    return []


DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "output"


def main():
    headers = build_headers()
    rows = json.loads((DATA_DIR / "dataset_scopus_final.json").read_text(encoding="utf-8"))

    unique_ids = sorted({r["scopus_id"] for r in rows if r.get("scopus_id")})
    print(f"{len(unique_ids)} publications uniques a traiter")

    out_path = DATA_DIR / "coauthors_by_pub.json"
    result = {}
    if out_path.exists():
        result = json.loads(out_path.read_text(encoding="utf-8"))
        print(f"Reprise: {len(result)} deja traitees")

    for i, scopus_id in enumerate(unique_ids, 1):
        if scopus_id in result:
            continue
        raw_id = scopus_id.split(":", 1)[-1]
        result[scopus_id] = get_coauthors(raw_id, headers)
        if i % 25 == 0:
            print(f"[{i}/{len(unique_ids)}]")
            out_path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        time.sleep(0.25)

    out_path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    print(f"Termine: {len(result)} publications -> {out_path}")


if __name__ == "__main__":
    main()
