"""Agent : recommandation strategique precalculee pour un chercheur nomme."""

from insights_service import get_strategy_for_researcher

NAME = "strategy"
DESCRIPTION = (
    "Donne une recommandation strategique de carriere (positionnement, sujets porteurs "
    "alignes, partenaire suggere) pour UN chercheur nomme explicitement "
    "(ex: 'quelle strategie pour SAMIR.CHTITA')."
)
PARAMS = {
    "researcher_name": {"description": "Nom du chercheur mentionne dans la question", "required": True},
}


def run(question: str, params: dict) -> dict:
    name = params.get("researcher_name")
    if not name:
        return {"success": False, "data": None, "error": "Nom de chercheur manquant dans la question"}

    result = get_strategy_for_researcher(name)
    if result is None:
        return {"success": False, "data": None, "error": f"Aucune recommandation trouvee pour '{name}'"}
    return {"success": True, "data": result, "error": None}
