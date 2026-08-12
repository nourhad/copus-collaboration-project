"""Agent : recommandations de collaboration INTER-laboratoire precalculees (TF-IDF + graphe de co-auteurs reels)."""

from insights_service import get_collaboration_recommendations_for_researcher

NAME = "collaboration"
DESCRIPTION = (
    "Suggere des partenaires de collaboration INTER-LABORATOIRE precalcules (TF-IDF + "
    "graphe de co-auteurs reels) pour UN chercheur nomme explicitement. A utiliser "
    "plutot que co_researcher si la question insiste sur la collaboration entre "
    "laboratoires differents."
)
PARAMS = {
    "researcher_name": {"description": "Nom du chercheur mentionne dans la question", "required": True},
}


def run(question: str, params: dict) -> dict:
    name = params.get("researcher_name")
    if not name:
        return {"success": False, "data": None, "error": "Nom de chercheur manquant dans la question"}

    results = get_collaboration_recommendations_for_researcher(name, top_k=5)
    if not results:
        return {"success": False, "data": None, "error": f"Aucune recommandation trouvee pour '{name}'"}
    return {"success": True, "data": results, "error": None}
