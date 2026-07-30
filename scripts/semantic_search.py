"""
Assistant de Recherche Semantique — architecture hybride BM25 + reranking LLM.

1. BM25 (rank_bm25) sur le corpus titre+resume+mots-cles -> presele les ~30 publications
   les plus pertinentes lexicalement pour la requete.
2. Si ANTHROPIC_API_KEY est definie, un LLM (Claude) reclasse ces 30 resultats selon leur
   pertinence semantique reelle par rapport a la question posee, avec une courte
   justification. Sans cle, on affiche directement le top BM25 (fonctionnel mais moins fin
   sur les reformulations/synonymes/questions en langage naturel).

Usage:
  python scripts/semantic_search.py "quels travaux sur le hydrogen storage et les materiaux ?"
  python scripts/semantic_search.py "federated learning applications" --topk 5 --no-rerank
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

from rank_bm25 import BM25Okapi

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "output"
BM25_PRESELECT = 30

TOKEN_RE = re.compile(r"[a-zA-ZÀ-ÿ]{2,}")


def tokenize(text: str):
    return TOKEN_RE.findall(text.lower())


def load_corpus():
    rows = json.loads((DATA_DIR / "dataset_scopus_final.json").read_text(encoding="utf-8"))
    seen = {}
    for r in rows:
        sid = r.get("scopus_id")
        if not sid or sid in seen:
            continue
        text = " ".join(filter(None, [r.get("title"), r.get("abstract"), (r.get("authkeywords") or "").replace("|", " ")]))
        if not text.strip():
            continue
        seen[sid] = {
            "scopus_id": sid,
            "title": r.get("title"),
            "abstract": r.get("abstract"),
            "authkeywords": r.get("authkeywords"),
            "chercheur": r.get("enseignant_chercheur"),
            "citedby_count": r.get("citedby_count"),
            "cover_date": r.get("cover_date"),
            "text": text,
        }
    return list(seen.values())


def bm25_search(corpus, query, topk):
    tokenized = [tokenize(c["text"]) for c in corpus]
    bm25 = BM25Okapi(tokenized)
    scores = bm25.get_scores(tokenize(query))
    ranked_idx = sorted(range(len(corpus)), key=lambda i: -scores[i])[:topk]
    return [(corpus[i], float(scores[i])) for i in ranked_idx if scores[i] > 0]


def llm_rerank(query, candidates):
    """Reclasse les candidats BM25 avec Claude (Anthropic Messages API), sans dependance SDK."""
    import requests

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return None

    items_text = "\n\n".join(
        f"[{i}] Titre: {c['title']}\nResume: {(c['abstract'] or '')[:400]}\nMots-cles: {c['authkeywords'] or ''}"
        for i, (c, _score) in enumerate(candidates)
    )
    prompt = (
        f"Question de recherche: \"{query}\"\n\n"
        f"Voici {len(candidates)} publications presselectionnees par recherche lexicale (BM25). "
        f"Reclasse-les par pertinence SEMANTIQUE reelle par rapport a la question (pas juste "
        f"le recouvrement de mots). Reponds UNIQUEMENT en JSON, une liste d'objets "
        f'{{"index": <int>, "justification": "<une phrase>"}}, du plus au moins pertinent, '
        f"en excluant les publications hors sujet.\n\n{items_text}"
    )

    resp = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": "claude-sonnet-4-5-20250929",
            "max_tokens": 1500,
            "messages": [{"role": "user", "content": prompt}],
        },
        timeout=60,
    )
    if resp.status_code != 200:
        print(f"[warn] reranking LLM indisponible ({resp.status_code}), affichage du top BM25 brut", file=sys.stderr)
        return None

    content = resp.json()["content"][0]["text"]
    match = re.search(r"\[.*\]", content, re.DOTALL)
    if not match:
        return None
    try:
        ranking = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None

    reranked = []
    for entry in ranking:
        idx = entry.get("index")
        if idx is not None and 0 <= idx < len(candidates):
            c, score = candidates[idx]
            reranked.append((c, score, entry.get("justification", "")))
    return reranked


def main():
    parser = argparse.ArgumentParser(description="Recherche semantique dans les publications du recensement.")
    parser.add_argument("query", help="Question ou requete en langage naturel")
    parser.add_argument("--topk", type=int, default=10, help="Nombre de resultats finaux")
    parser.add_argument("--no-rerank", action="store_true", help="Desactive le reranking LLM meme si ANTHROPIC_API_KEY est definie")
    args = parser.parse_args()

    print("Chargement du corpus...", file=sys.stderr)
    corpus = load_corpus()
    print(f"{len(corpus)} publications indexees. Recherche BM25...", file=sys.stderr)

    candidates = bm25_search(corpus, args.query, BM25_PRESELECT)
    if not candidates:
        print("Aucun resultat.")
        return

    reranked = None if args.no_rerank else llm_rerank(args.query, candidates)

    print(f"\nRequete: \"{args.query}\"")
    if reranked:
        print(f"(reclasse par LLM, {len(reranked)}/{len(candidates)} retenus apres filtrage semantique)\n")
        for rank, (c, score, justification) in enumerate(reranked[: args.topk], 1):
            print(f"{rank}. {c['title']}")
            print(f"   {c['chercheur']} · {c['cover_date']} · {c['citedby_count']} citations · score BM25={score:.2f}")
            print(f"   -> {justification}\n")
    else:
        if not args.no_rerank and not os.environ.get("ANTHROPIC_API_KEY"):
            print("(ANTHROPIC_API_KEY non definie: resultats BM25 bruts, sans reranking semantique)\n")
        for rank, (c, score) in enumerate(candidates[: args.topk], 1):
            print(f"{rank}. {c['title']}  [score BM25={score:.2f}]")
            print(f"   {c['chercheur']} · {c['cover_date']} · {c['citedby_count']} citations")
            if c["abstract"]:
                print(f"   {c['abstract'][:200]}...")
            print()


if __name__ == "__main__":
    main()
