"""
Génération de réponse en langage naturel (RAG) à partir des résultats de recherche.
S'appuie sur llm_client.call_llm — voir ce module pour la gestion des cles/erreurs/retry.
"""

from typing import Any, Dict, List, Optional

from llm_client import call_llm


def _build_context(results: List[Dict[str, Any]], max_items: int = 8) -> str:
    blocks = []
    for i, r in enumerate(results[:max_items]):
        skills = ", ".join(r.get("skills", [])[:6])
        blocks.append(
            f"[{i}] {r['name']} — Laboratoire: {r.get('laboratoire') or 'N/A'} — "
            f"Etablissement: {r.get('etablissement') or 'N/A'} — H-index: {r.get('h_index') or 'N/A'} — "
            f"Competences: {skills}"
        )
    return "\n".join(blocks)


def generate_answer(question: str, results: List[Dict[str, Any]]) -> Optional[str]:
    """
    Génère une réponse en langage naturel citant les chercheurs pertinents.
    Retourne None si OPENROUTER_API_KEY n'est pas définie, s'il n'y a pas de
    résultats, ou si l'appel échoue (l'appelant doit alors afficher les
    résultats bruts).
    """
    if not results:
        return None

    context = _build_context(results)
    prompt = (
        f"Question de l'utilisateur : \"{question}\"\n\n"
        f"Voici des chercheurs trouves par recherche semantique dans notre base "
        f"(215 chercheurs, universite marocaine), avec leur laboratoire et competences :\n\n"
        f"{context}\n\n"
        f"Redige une reponse courte (4 a 6 phrases) en francais qui repond a la question "
        f"en t'appuyant UNIQUEMENT sur ces donnees. Cite les noms des chercheurs les plus "
        f"pertinents et leur laboratoire. Si les donnees ne permettent pas de repondre "
        f"precisement, dis-le. Ne mentionne pas les indices numeriques entre crochets."
    )

    # Certains modeles gratuits d'OpenRouter sont des modeles "reasoning" qui
    # consomment une partie du budget de tokens en raisonnement interne avant
    # de produire la reponse finale : on prevoit large pour eviter la troncature.
    return call_llm([{"role": "user", "content": prompt}], max_tokens=800)
