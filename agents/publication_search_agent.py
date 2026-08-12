"""Agent : recherche de publications, par sujet OU par auteur precis."""

from db_service import get_publications_by_researcher, search_publications_by_similarity

NAME = "publication_search"
DESCRIPTION = (
    "Recherche des publications : soit par sujet dans les titres/resumes de TOUTES les "
    "publications (ex: 'quels articles parlent de blockchain'), soit les publications "
    "d'UN chercheur precis si son nom est mentionne (ex: 'les publications de X', "
    "meme avec un nom mal orthographie)."
)
PARAMS = {
    "researcher_name": {
        "description": "Nom (exact ou approximatif) du chercheur si la question porte sur SES publications, sinon null",
        "required": False,
    },
}


def run(question: str, params: dict) -> dict:
    researcher_name = params.get("researcher_name")
    if researcher_name:
        results = get_publications_by_researcher(researcher_name, top_k=10)
        if not results:
            return {"success": False, "data": None, "error": f"Aucune publication trouvee pour '{researcher_name}'"}
        return {"success": True, "data": results, "error": None}

    results = search_publications_by_similarity(question, top_k=10)
    return {"success": True, "data": results, "error": None}
