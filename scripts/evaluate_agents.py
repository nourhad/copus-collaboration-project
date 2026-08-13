"""
Evaluation des 8 agents + de l'orchestrateur (eval_agents.json a la racine du projet).

Contrairement a evaluate_search.py (qui ne teste que la recherche hybride
embeddings+BM25 d'un seul agent), ce script exerce le pipeline complet pour
chaque question :
  1. routage (orchestrator.plan()) -- le bon agent est-il choisi ? (regles ou LLM)
  2. execution de l'agent choisi avec les parametres extraits/fusionnes au contexte
  3. verification du resultat selon un "check" specifique au type de donnees
     (mots-cles attendus, auteur unique, champs requis, tri, resolution de nom...)

La synthese LLM finale (reponse en langage naturel) n'est PAS testee ici : elle
est non-deterministe et lente, ce n'est pas un signal fiable pour une regression.
On teste le routage et les donnees brutes, qui sont deterministes.

Usage:
  python scripts/evaluate_agents.py
"""

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

import orchestrator  # noqa: E402

EVAL_AGENTS_PATH = ROOT_DIR / "eval_agents.json"


def _check_nonempty(data, check):
    return bool(data)


def _check_keywords_in_skills(data, check):
    keywords = [k.lower() for k in check["keywords"]]
    for r in data:
        skills_text = " | ".join(r.get("skills", [])).lower()
        if any(k in skills_text for k in keywords):
            return True
    return False


def _check_keywords_in_text(data, check):
    keywords = [k.lower() for k in check["keywords"]]
    for p in data:
        text = f"{p.get('title', '')} {p.get('abstract', '')}".lower()
        if any(k in text for k in keywords):
            return True
    return False


def _check_all_same_author(data, check):
    if not data:
        return False
    expected = check["expected_author"]
    return all(p.get("researcher_name") == expected for p in data)


def _check_contains_in_field(data, check):
    if not data:
        return False
    field, keyword = check["field"], check["keyword"].lower()
    return any(keyword in str(item.get(field, "")).lower() for item in data)


def _check_sorted_desc(data, check):
    if not data:
        return False
    values = [item.get(check["field"]) for item in data]
    return values == sorted(values, reverse=True)


def _check_required_fields(data, check):
    if not data or not isinstance(data, dict):
        return False
    return all(data.get(f) not in (None, "") for f in check["fields"])


def _check_resolved_name(data, check):
    if not data or not isinstance(data, dict):
        return False
    return data.get("name") == check["expected_name"]


CHECKS = {
    "nonempty": _check_nonempty,
    "keywords_in_skills": _check_keywords_in_skills,
    "keywords_in_text": _check_keywords_in_text,
    "all_same_author": _check_all_same_author,
    "contains_in_field": _check_contains_in_field,
    "sorted_desc": _check_sorted_desc,
    "required_fields": _check_required_fields,
    "resolved_name": _check_resolved_name,
}


def run_case(case: dict) -> dict:
    question = case["question"]
    context = case.get("context") or {}
    expected_agent = case["expected_agent"]
    check = case["check"]

    full_context = {**orchestrator.EMPTY_CONTEXT, **context}
    plan = orchestrator.plan(question, full_context)
    step = plan[0]
    agent_name = step["agent"]
    agent_module = orchestrator.AGENT_REGISTRY[agent_name]
    params = orchestrator._merge_context_into_params(step.get("params", {}), full_context, agent_module)

    try:
        result = agent_module.run(question, params)
    except Exception as e:
        result = {"success": False, "data": None, "error": str(e)}

    routing_ok = agent_name == expected_agent
    data_ok = False
    if result["success"] and result["data"]:
        try:
            data_ok = CHECKS[check["type"]](result["data"], check)
        except Exception:
            data_ok = False

    return {
        "question": question,
        "expected_agent": expected_agent,
        "actual_agent": agent_name,
        "routing_ok": routing_ok,
        "data_ok": data_ok,
        "error": result.get("error"),
    }


def evaluate():
    cases = json.loads(EVAL_AGENTS_PATH.read_text(encoding="utf-8"))
    rows = [run_case(case) for case in cases]

    print(f"{'Question':<58} {'Attendu':<20} {'Obtenu':<20} {'Routage':<9} {'Donnees':<9}")
    print("-" * 118)
    for r in rows:
        q = (r["question"][:55] + "...") if len(r["question"]) > 58 else r["question"]
        routing_mark = "OK" if r["routing_ok"] else "FAIL"
        data_mark = "OK" if r["data_ok"] else "FAIL"
        print(f"{q:<58} {r['expected_agent']:<20} {r['actual_agent']:<20} {routing_mark:<9} {data_mark:<9}")
    print("-" * 118)

    total = len(rows)
    routing_hits = sum(1 for r in rows if r["routing_ok"])
    data_hits = sum(1 for r in rows if r["data_ok"])
    both_hits = sum(1 for r in rows if r["routing_ok"] and r["data_ok"])

    print(f"\nRoutage correct         : {routing_hits}/{total} ({100 * routing_hits / total:.0f}%)")
    print(f"Donnees conformes       : {data_hits}/{total} ({100 * data_hits / total:.0f}%)")
    print(f"Les deux (bout-en-bout) : {both_hits}/{total} ({100 * both_hits / total:.0f}%)")

    print("\nPar agent attendu :")
    agents = sorted(set(r["expected_agent"] for r in rows))
    for agent in agents:
        sub = [r for r in rows if r["expected_agent"] == agent]
        sub_ok = sum(1 for r in sub if r["routing_ok"] and r["data_ok"])
        print(f"  {agent:<22} {sub_ok}/{len(sub)}")

    failed = [r for r in rows if not (r["routing_ok"] and r["data_ok"])]
    if failed:
        print("\nEchecs :")
        for r in failed:
            reason = []
            if not r["routing_ok"]:
                reason.append(f"routage -> {r['actual_agent']} au lieu de {r['expected_agent']}")
            if not r["data_ok"]:
                err_suffix = f" ({r['error']})" if r["error"] else ""
                reason.append(f"donnees non conformes{err_suffix}")
            print(f"  - {r['question']} : {', '.join(reason)}")


if __name__ == "__main__":
    evaluate()
