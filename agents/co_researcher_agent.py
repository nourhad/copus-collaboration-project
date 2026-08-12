"""Agent : recommandation de co-chercheurs a la volee (competences + h-index)."""

from db_service import find_co_researchers

NAME = "co_researcher"
DESCRIPTION = (
    "Trouve des co-collaborateurs potentiels pour UN chercheur nomme explicitement, "
    "sur la base de la similarite de competences et du h-index "
    "(ex: 'avec qui pourrait collaborer ADIL.EDDIAI')."
)
PARAMS = {
    "researcher_name": {"description": "Nom du chercheur mentionne dans la question", "required": True},
}


def run(question: str, params: dict) -> dict:
    name = params.get("researcher_name")
    if not name:
        return {"success": False, "data": None, "error": "Nom de chercheur manquant dans la question"}

    results = find_co_researchers(name, top_k=5)
    if not results:
        return {"success": False, "data": None, "error": f"Aucun chercheur trouve pour '{name}'"}
    return {"success": True, "data": results, "error": None}
