"""Agent : sujets porteurs (themes en plus forte croissance, pipeline batch precalcule)."""

from insights_service import get_sujets_porteurs

NAME = "trends"
DESCRIPTION = (
    "Liste les sujets/themes de recherche en plus forte croissance de citations et "
    "publications (ex: 'quels sont les sujets porteurs', 'quelles tendances emergent')."
)
PARAMS = {}


def run(question: str, params: dict) -> dict:
    results = get_sujets_porteurs(top_n=10)
    return {"success": True, "data": results, "error": None}
