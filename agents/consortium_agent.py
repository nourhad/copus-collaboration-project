"""Agent : suggestions de consortiums multi-laboratoires (pipeline batch precalcule)."""

from insights_service import get_consortiums

NAME = "consortium"
DESCRIPTION = (
    "Suggere des consortiums de recherche multi-laboratoires deja identifies par le "
    "pipeline (clusters thematiques melangeant au moins 2 laboratoires) "
    "(ex: 'quels consortiums possibles en intelligence artificielle')."
)
PARAMS = {
    "laboratoire": {"description": "Nom (meme partiel) d'un laboratoire a filtrer, sinon null", "required": False},
    "terme": {"description": "Terme/theme partage a filtrer, sinon null", "required": False},
}


def run(question: str, params: dict) -> dict:
    results = get_consortiums(
        laboratoire=params.get("laboratoire"),
        terme=params.get("terme"),
        top_n=5,
    )
    return {"success": True, "data": results, "error": None}
