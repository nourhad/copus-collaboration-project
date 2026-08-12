"""Agent : profil complet d'un chercheur, avec tolerance aux fautes de frappe sur le nom."""

from db_service import get_researcher_profile

NAME = "researcher_profile"
DESCRIPTION = (
    "Affiche le profil complet d'UN chercheur nomme (laboratoire, equipe, h-index, "
    "competences), y compris si le nom est mal orthographie ou incomplet "
    "(ex: 'qui est SAMIR CHTITA', 'dit moi le chercheur ibnhmar', 'profil de BENLAHMAR')."
)
PARAMS = {
    "name_query": {"description": "Nom (ou fragment de nom, meme approximatif) du chercheur mentionne", "required": True},
}


def run(question: str, params: dict) -> dict:
    name_query = params.get("name_query")
    if not name_query:
        return {"success": False, "data": None, "error": "Nom de chercheur manquant dans la question"}

    profile = get_researcher_profile(name_query)
    if profile is None:
        return {"success": False, "data": None, "error": f"Aucun chercheur trouve ressemblant a '{name_query}'"}
    return {"success": True, "data": profile, "error": None}
