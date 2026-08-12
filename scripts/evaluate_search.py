"""
Module d'evaluation : mesure la pertinence de la recherche hybride (BM25 + embeddings)
sur un jeu de questions de reference (eval_questions.json a la racine du projet).

Pour chaque question, on verifie si au moins un des mots-cles attendus apparait dans
les competences des chercheurs retournes, et a quel rang. C'est une mesure de pertinence
approximative (proxy), pas une verite terrain exacte : elle sert surtout a detecter les
regressions quand on modifie le moteur de recherche (poids BM25/embeddings, modele, etc.)

Usage:
  python scripts/evaluate_search.py
  python scripts/evaluate_search.py --top-k 10
"""

import argparse
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from db_service import search_by_similarity  # noqa: E402

EVAL_QUESTIONS_PATH = ROOT_DIR / "eval_questions.json"


def matches_expected(skills, expected_keywords):
    skills_text = " | ".join(skills).lower()
    return any(keyword.lower() in skills_text for keyword in expected_keywords)


def evaluate(top_k: int = 5):
    questions = json.loads(EVAL_QUESTIONS_PATH.read_text(encoding="utf-8"))

    hits_at_1 = 0
    hits_at_top_k = 0
    rows = []

    for q in questions:
        results = search_by_similarity(q["question"], top_k=top_k)
        expected = q["expected_keywords"]

        first_hit_rank = None
        for rank, r in enumerate(results, start=1):
            if matches_expected(r.get("skills", []), expected):
                first_hit_rank = rank
                break

        if first_hit_rank == 1:
            hits_at_1 += 1
        if first_hit_rank is not None:
            hits_at_top_k += 1

        top1_name = results[0]["name"] if results else "N/A"
        top1_score = f"{results[0]['score']:.3f}" if results else "N/A"

        rows.append({
            "question": q["question"],
            "first_hit_rank": first_hit_rank,
            "top1_name": top1_name,
            "top1_score": top1_score,
        })

    total = len(questions)
    print(f"{'Question':<55} {'Rang 1er hit':<14} {'Top-1':<25} {'Score':<8}")
    print("-" * 105)
    for row in rows:
        rank_display = str(row["first_hit_rank"]) if row["first_hit_rank"] else "AUCUN"
        question_display = (row["question"][:52] + "...") if len(row["question"]) > 55 else row["question"]
        print(f"{question_display:<55} {rank_display:<14} {row['top1_name']:<25} {row['top1_score']:<8}")

    print("-" * 105)
    print(f"\nHit@1  (bon resultat en 1ere position) : {hits_at_1}/{total} ({100*hits_at_1/total:.0f}%)")
    print(f"Hit@{top_k} (bon resultat dans le top-{top_k})      : {hits_at_top_k}/{total} ({100*hits_at_top_k/total:.0f}%)")

    failed = [r["question"] for r in rows if r["first_hit_rank"] is None]
    if failed:
        print(f"\nQuestions sans aucun resultat pertinent dans le top-{top_k} :")
        for q in failed:
            print(f"  - {q}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Evalue la pertinence de la recherche hybride.")
    parser.add_argument("--top-k", type=int, default=5, help="Nombre de resultats consideres par question")
    args = parser.parse_args()
    evaluate(top_k=args.top_k)
