"""Agent : recherche semantique de chercheurs par domaine/competence."""

from db_service import search_by_similarity

NAME = "researcher_search"
DESCRIPTION = (
    "Recherche des chercheurs par domaine, competence ou sujet de recherche "
    "(ex: 'chercheurs en intelligence artificielle', 'qui travaille sur la corrosion')."
)
PARAMS = {
    "laboratoire": {"description": "Nom exact du laboratoire si mentionne, sinon null", "required": False},
    "etablissement": {"description": "Nom exact de l'etablissement si mentionne, sinon null", "required": False},
}


def run(question: str, params: dict) -> dict:
    results = search_by_similarity(
        question,
        top_k=10,
        laboratoire=params.get("laboratoire"),
        etablissement=params.get("etablissement"),
    )
    return {"success": True, "data": results, "error": None}
