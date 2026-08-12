"""
Chaque module de ce package isole UN cas d'usage (une "etude de cas") derriere une
interface commune, pour que orchestrator.py puisse les traiter de maniere uniforme :

  NAME            : identifiant court utilise par l'orchestrateur et le LLM de routage
  DESCRIPTION     : phrase expliquant quand utiliser cet agent (injectee dans le prompt
                    de classification)
  PARAMS          : dict {nom_param: {"description": str, "required": bool}} — les
                    parametres que l'orchestrateur doit extraire de la question
  run(question, params) -> dict {"success": bool, "data": ..., "error": Optional[str]}

La logique metier elle-meme reste dans db_service.py / insights_service.py : ces
agents sont de fines couches d'adaptation, pas une reimplementation.
"""
