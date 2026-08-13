"""
Orchestrateur multi-agents (agent "maitre" planificateur + agents executants).

Le maitre recoit une question en langage naturel et produit un PLAN : une sequence
de 1 a MAX_PLAN_STEPS etapes {"agent": ..., "params": ...}, chacune deleguee a
l'agent (module de agents/) responsable du cas d'usage. La plupart des questions
donnent un plan a une seule etape (cas simple) ; un plan a plusieurs etapes n'est
utile que si la question combine plusieurs cas d'usage (ex: "trouve des chercheurs
en IA et donne aussi les sujets porteurs").

Garde-fous imposes par la latence/rate-limit du LLM gratuit (chaque etape = un appel
LLM potentiel, deja observe a 15-20s avec des 429 frequents en usage rapproche) :
  - MAX_PLAN_STEPS borne le nombre d'etapes executees
  - chaque etape est executee dans un try/except : une etape en echec n'annule pas
    les autres, elle est juste rapportee comme telle
  - la synthese finale (reponse en langage naturel combinant tous les resultats)
    n'est tentee que si au moins une etape a reussi

Contexte conversationnel : voir CONTEXT_FIELDS. Le contexte est mis a jour apres
CHAQUE etape du plan (pas seulement a la fin), pour que les etapes suivantes du
MEME plan puissent deja s'en servir (ex: etape 1 trouve un chercheur, etape 2
"ses co-chercheurs" reutilise ce nom).

Si la planification LLM echoue (pas de cle configuree, appel qui echoue, reponse
non parsable), on se rabat sur un plan a une seule etape utilisant l'agent
researcher_search par defaut plutot que d'echouer completement.
"""

import json
import re
from typing import Any, Dict, List, Optional

from llm_client import call_llm
from agents import (
    researcher_search_agent,
    publication_search_agent,
    co_researcher_agent,
    consortium_agent,
    trends_agent,
    strategy_agent,
    collaboration_agent,
    researcher_profile_agent,
)

AGENT_REGISTRY = {
    m.NAME: m
    for m in (
        researcher_search_agent,
        publication_search_agent,
        co_researcher_agent,
        consortium_agent,
        trends_agent,
        strategy_agent,
        collaboration_agent,
        researcher_profile_agent,
    )
}

DEFAULT_AGENT = researcher_search_agent.NAME
MAX_PLAN_STEPS = 3

CONTEXT_FIELDS = ("researcher_name", "laboratoire", "etablissement")
EMPTY_CONTEXT = {field: None for field in CONTEXT_FIELDS}


# --------------------------------------------------------------------------
# Routage par regles (filet de securite avant le LLM)
# --------------------------------------------------------------------------
#
# Le planificateur LLM (modele gratuit) s'est revele parfois peu fiable en usage
# reel (ex: "quelle strategie pour X" ou "et ses co-chercheurs ?" routes a tort
# vers researcher_search). Pour les intentions non-ambigues identifiables par
# mots-cles, on court-circuite le LLM et on route directement. Si aucune regle
# ne matche, on retombe sur la planification LLM (question complexe/combinee ou
# formulation imprevue).

_NAME_PATTERN = re.compile(r"\b[A-Z]{2,}(?:\.[A-Z]{2,})+\b")

# Formulations generiques de type "qui est X", "profil de X", "chercheur X" : servent
# de secours pour extraire un nom quand il n'est pas au format strict PRENOM.NOM (ex:
# fautes de frappe, nom en minuscules, prenom+nom separes par un espace). Le texte
# capture est ensuite resolu via resolve_researcher_name() (correspondance floue) au
# niveau des agents/services, donc pas besoin qu'il soit exact ici.
_NAME_QUERY_PATTERNS = (
    re.compile(r"qui\s+est\s+(.+?)\s*\??$", re.IGNORECASE),
    re.compile(r"profil\s+de\s+(.+?)\s*\??$", re.IGNORECASE),
    re.compile(r"parle[- ]moi\s+de\s+(.+?)\s*\??$", re.IGNORECASE),
    # "publications/articles de X" = nom d'auteur attendu, pas un sujet (peu ambigu,
    # donc actif meme hors du repli generique "pour/avec X"). S'arrete avant une
    # clause "sur/concernant ..." (ex: "publication de X sur le cancer") au lieu
    # d'exiger que le nom soit tout en fin de phrase.
    re.compile(
        r"(?:publications?|articles?)\s+de\s+([a-zà-ÿ.\-]+(?:\s+[a-zà-ÿ.\-]+){0,2}?)"
        r"(?=\s+(?:sur|concernant|au\s+sujet\s+de|à\s+propos\s+de)\b|\s*\??$)",
        re.IGNORECASE,
    ),
    # "chercheur X" = nom propre attendu juste apres -- mais pas "chercheur de/en/du
    # informatique" (une description de domaine, pas un nom : cette formulation doit
    # plutot passer par la recherche semantique classique).
    re.compile(
        r"chercheu(?:r|se)\s+(?!de\b|des\b|du\b|d['’]|en\b|sur\b|dans\b|pour\b)"
        r"([a-zà-ÿ.\-]+(?:\s+[a-zà-ÿ.\-]+){0,2})\s*\??$",
        re.IGNORECASE,
    ),
)

# Secours generique, utilise UNIQUEMENT quand un mot-cle de cas d'usage a deja
# matche (strategie/co-chercheurs/collaboration) et qu'il exige un nom : la question
# suit alors tres probablement un tour "pour X"/"avec X" ou X est bien un nom (ex:
# "quelle strategie pour ibnhmar"). Ne PAS l'utiliser dans le repli generique "aucune
# regle ne matche", ou "chercheurs pour intelligence artificielle" serait a tort
# interprete comme un nom de chercheur au lieu d'une recherche par domaine.
_GENERIC_TRAILING_NAME_PATTERN = re.compile(
    r"(?:pour|avec)\s+([a-zà-ÿ.\-]+(?:\s+[a-zà-ÿ.\-]+){0,2})\s*\??$", re.IGNORECASE
)

_RULES = (
    (re.compile(r"strat[ée]gie|carri[èe]re", re.IGNORECASE), "strategy"),
    (
        re.compile(r"inter[- ]?laborat", re.IGNORECASE),
        "collaboration",
    ),
    (
        re.compile(
            r"co-?chercheurs?|co-?auteurs?|collaborateurs?\s+potentiels?|"
            r"(?:pourrait|pourrais|peut|pourra)\s+collaborer|collaborer\s+avec",
            re.IGNORECASE,
        ),
        "co_researcher",
    ),
    (re.compile(r"consortiums?", re.IGNORECASE), "consortium"),
    (re.compile(r"sujets?\s+porteurs?|tendances?\s+de\s+recherche", re.IGNORECASE), "trends"),
    (re.compile(r"publications?|articles?", re.IGNORECASE), "publication_search"),
)


def _extract_researcher_name(question: str) -> Optional[str]:
    match = _NAME_PATTERN.search(question)
    return match.group(0) if match else None


def _extract_name_query(question: str, include_generic: bool = False) -> Optional[str]:
    """Extrait un nom (eventuellement approximatif) via des tournures de phrase
    courantes, en secours quand le format strict PRENOM.NOM n'est pas trouve.
    include_generic active le repli "pour X"/"avec X", reserve aux regles qui
    exigent deja un nom (cf. _GENERIC_TRAILING_NAME_PATTERN)."""
    patterns = _NAME_QUERY_PATTERNS + ((_GENERIC_TRAILING_NAME_PATTERN,) if include_generic else ())
    for pattern in patterns:
        match = pattern.search(question)
        if match:
            candidate = match.group(1).strip(" ?.!")
            if candidate:
                return candidate
    return None


def _rule_based_plan(question: str, context: Dict[str, Any]) -> Optional[List[Dict[str, Any]]]:
    """
    Tente de router directement via mots-cles, sans appel LLM. Retourne un plan
    a une etape si une regle matche ET (si l'agent requiert un nom de chercheur)
    qu'un nom est disponible dans la question ou le contexte. Retourne None sinon
    (l'appelant doit alors se rabattre sur la planification LLM).
    """
    for pattern, agent_name in _RULES:
        if not pattern.search(question):
            continue

        agent_module = AGENT_REGISTRY[agent_name]
        params: Dict[str, Any] = {}

        if "researcher_name" in agent_module.PARAMS:
            required = agent_module.PARAMS["researcher_name"]["required"]
            # Le repli generique "pour X"/"avec X" n'est fiable que lorsque l'agent
            # EXIGE un nom (strategie/co-chercheurs/collaboration) : la question a de
            # bonnes chances de nommer une personne. Pour un parametre optionnel
            # (ex: publication_search), "pour X" decrit souvent un sujet, pas un nom
            # (ex: "articles ... pour le cancer" ne doit pas capturer "le cancer").
            name = (
                _extract_researcher_name(question)
                or _extract_name_query(question, include_generic=required)
                or context.get("researcher_name")
            )
            if name:
                params["researcher_name"] = name
            elif required:
                # Mot-cle reconnu mais aucun nom disponible nulle part : pas assez
                # sur pour router aveuglement, on laisse le LLM tenter mieux.
                return None

        return [{"agent": agent_name, "params": params}]

    # Aucun cas d'usage specifique reconnu : si la question ressemble a une demande
    # de profil ("qui est X", "chercheur X"...), router directement plutot que de
    # laisser le LLM (peu fiable) deviner a l'aveugle.
    name_query = _extract_name_query(question)
    if name_query:
        return [{"agent": researcher_profile_agent.NAME, "params": {"name_query": name_query}}]

    return None


# --------------------------------------------------------------------------
# Planification
# --------------------------------------------------------------------------

def _build_planning_prompt(question: str, context: Dict[str, Any]) -> str:
    agents_desc = []
    for name, module in AGENT_REGISTRY.items():
        params_desc = ", ".join(
            f'{p} ({"requis" if spec["required"] else "optionnel"}): {spec["description"]}'
            for p, spec in module.PARAMS.items()
        ) or "aucun parametre"
        agents_desc.append(f"- \"{name}\": {module.DESCRIPTION}\n  Parametres: {params_desc}")
    agents_block = "\n".join(agents_desc)

    context_active = {k: v for k, v in context.items() if v}
    context_block = (
        f"Contexte de la conversation (valeurs mentionnees precedemment) : {context_active}\n"
        f"Si la question fait reference implicite a ce contexte (ex: 'et lui ?', 'celui-ci', "
        f"ou omet un nom/labo deja donne avant), reutilise ces valeurs dans les parametres.\n\n"
        if context_active else ""
    )

    return (
        f"{context_block}"
        f"Question de l'utilisateur : \"{question}\"\n\n"
        f"Voici les agents disponibles :\n{agents_block}\n\n"
        f"Construis un PLAN pour repondre a la question : une liste d'etapes, chacune "
        f"appelant un agent avec ses parametres. La grande majorite des questions ne "
        f"necessitent qu'UNE SEULE etape — n'utilise plusieurs etapes QUE si la question "
        f"combine explicitement plusieurs besoins differents (ex: chercheurs ET sujets "
        f"porteurs). Maximum {MAX_PLAN_STEPS} etapes.\n\n"
        f"Reponds UNIQUEMENT avec un objet JSON de cette forme exacte, sans texte autour :\n"
        f'{{"plan": [{{"agent": "<nom_agent>", "params": {{...}}}}, ...]}}\n'
        f"Si un parametre optionnel n'est pas present, mets sa valeur a null. "
        f"Si aucun agent ne convient clairement, utilise un plan a une etape avec "
        f"\"{DEFAULT_AGENT}\"."
    )


def _parse_plan(raw: str) -> Optional[List[Dict[str, Any]]]:
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None

    if not isinstance(parsed, dict):
        return None
    plan = parsed.get("plan")
    if not isinstance(plan, list) or not plan:
        return None

    valid_steps = []
    for step in plan:
        if isinstance(step, dict) and step.get("agent") in AGENT_REGISTRY:
            step.setdefault("params", {})
            valid_steps.append(step)
    return valid_steps or None


def plan(question: str, context: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """
    Retourne une liste d'etapes [{"agent": <nom>, "params": {...}}, ...].
    Se rabat sur un plan a une etape (DEFAULT_AGENT) si la planification LLM
    n'est pas disponible ou echoue.
    """
    context = context or {}

    rule_plan = _rule_based_plan(question, context)
    if rule_plan is not None:
        return rule_plan

    raw = call_llm(
        [{"role": "user", "content": _build_planning_prompt(question, context)}],
        max_tokens=500,
    )
    if raw is None:
        return [{"agent": DEFAULT_AGENT, "params": {}}]

    parsed = _parse_plan(raw)
    if parsed is None:
        return [{"agent": DEFAULT_AGENT, "params": {}}]

    return parsed[:MAX_PLAN_STEPS]


# --------------------------------------------------------------------------
# Contexte conversationnel
# --------------------------------------------------------------------------

def _merge_context_into_params(params: Dict[str, Any], context: Dict[str, Any],
                                agent_module) -> Dict[str, Any]:
    """Comble les parametres manquants (null/absents) avec les valeurs de contexte disponibles."""
    merged = dict(params)
    for field in CONTEXT_FIELDS:
        if field in agent_module.PARAMS and not merged.get(field) and context.get(field):
            merged[field] = context[field]
    return merged


def _update_context(context: Dict[str, Any], agent_name: str, params: Dict[str, Any],
                     result: Dict[str, Any]) -> Dict[str, Any]:
    """Deduit le nouveau contexte a partir des parametres utilises et du resultat de l'agent."""
    updated = dict(context)

    for field in CONTEXT_FIELDS:
        if params.get(field):
            updated[field] = params[field]

    # Si une recherche de chercheurs a reussi, le premier resultat devient le chercheur
    # "courant" pour permettre des questions de suivi ("trouve ses co-chercheurs").
    if agent_name == researcher_search_agent.NAME and result["success"] and result["data"]:
        updated["researcher_name"] = result["data"][0]["name"]

    # Idem pour un profil consulte directement (nom resolu, potentiellement corrige
    # d'une faute de frappe) : les questions de suivi doivent reutiliser le nom exact.
    if agent_name == researcher_profile_agent.NAME and result["success"] and result["data"]:
        updated["researcher_name"] = result["data"]["name"]

    return updated


# --------------------------------------------------------------------------
# Synthese finale
# --------------------------------------------------------------------------

def _summarize_step_for_synthesis(agent_name: str, data: Any, max_items: int = 6) -> str:
    """Formate le resultat d'une etape en texte court, pour le prompt de synthese."""
    if agent_name in ("researcher_search", "co_researcher"):
        score_key = "score" if agent_name == "researcher_search" else "compatibility_score"
        lines = [
            f"- {r['name']} ({r.get('laboratoire', 'N/A')}), score={r.get(score_key, 0):.2f}, "
            f"competences: {', '.join(r.get('skills', [])[:4])}"
            for r in data[:max_items]
        ]
        return "\n".join(lines)

    if agent_name == "publication_search":
        lines = []
        for p in data[:max_items]:
            line = f"- \"{p['title']}\" par {p.get('researcher_name', 'N/A')} ({p.get('laboratoire', 'N/A')})"
            abstract = (p.get("abstract") or "").strip()
            if abstract:
                snippet = abstract[:280] + ("..." if len(abstract) > 280 else "")
                line += f"\n  Resume : {snippet}"
            lines.append(line)
        # Toutes les publications d'un seul et meme auteur (recherche cible plutot que
        # par sujet) : le nom demande dans la question a pu etre corrige (faute de
        # frappe) -- on le precise pour eviter que la synthese ne le "redecouvre" a
        # tort comme une non-correspondance en comparant les deux chaines de texte.
        authors = {p.get("researcher_name") for p in data}
        if len(authors) == 1:
            author = authors.pop()
            note = (
                f"(Note : ces publications appartiennent toutes a {author} -- c'est le "
                f"chercheur identifie a partir du nom donne dans la question, y compris "
                f"si celui-ci etait mal orthographie ou incomplet.)"
            )
            return note + "\n" + "\n".join(lines)
        return "\n".join(lines)

    if agent_name == "consortium":
        return "\n".join(
            f"- Consortium {c['consortium_id']}: {c['nb_membres']} membres, "
            f"{c['nb_laboratoires']} laboratoires, themes: {c['termes_partages']}"
            for c in data[:max_items]
        )

    if agent_name == "trends":
        return "\n".join(f"- {s['terme']} (croissance {s['croissance']:.1f})" for s in data[:max_items])

    if agent_name == "strategy":
        return (
            f"- {data['enseignant_chercheur']} ({data['laboratoire']}), h-index {data['h_index']}, "
            f"sujets alignes: {data.get('sujets_porteurs_alignes_avec_profil') or 'aucun'}, "
            f"partenaire suggere: {data.get('partenaire_collaboration_suggere') or 'aucun'}"
        )

    if agent_name == "collaboration":
        return "\n".join(
            f"- {p['partenaire']} ({p['laboratoire']}), similarite {p['similarite_thematique']:.2f}, "
            f"termes communs: {p['termes_communs']}"
            for p in data[:max_items]
        )

    if agent_name == "researcher_profile":
        matched_from = data.get("matched_from_query")
        note = (
            f"(Note : le nom '{matched_from}' donne dans la question correspond bien a "
            f"{data['name']} dans notre base -- correction automatique d'une faute de "
            f"frappe/format, ce n'est pas une non-correspondance.)\n"
            if matched_from and matched_from.strip().lower() != data["name"].lower()
            else ""
        )
        return note + (
            f"- {data['name']} ({data.get('laboratoire', 'N/A')}, {data.get('etablissement', 'N/A')}), "
            f"h-index {data.get('h_index')}, publications {data.get('n_publications')}, "
            f"competences: {', '.join(data.get('skills', [])[:8]) or 'aucune'}"
        )

    return str(data)[:500]


def _synthesize(question: str, steps: List[Dict[str, Any]]) -> Optional[str]:
    """
    Genere une reponse en langage naturel combinant les resultats de toutes les
    etapes reussies. Retourne None si aucune etape n'a reussi ou si le LLM est
    indisponible (l'appelant doit alors afficher les resultats bruts).
    """
    successful = [s for s in steps if s["success"] and s["data"]]
    if not successful:
        return None

    blocks = []
    for s in successful:
        summary = _summarize_step_for_synthesis(s["agent"], s["data"])
        blocks.append(f"[Resultats de l'agent {s['agent']}]\n{summary}")
    context_text = "\n\n".join(blocks)

    prompt = (
        f"Question de l'utilisateur : \"{question}\"\n\n"
        f"Voici les resultats obtenus (base de 215 chercheurs, universite marocaine) :\n\n"
        f"{context_text}\n\n"
        f"Redige une reponse courte et coherente en francais qui repond a la question en "
        f"t'appuyant UNIQUEMENT sur ces resultats. Si plusieurs types de resultats sont "
        f"presents, articule-les naturellement plutot que de les lister separement. "
        f"Cite les noms/labos/themes precis. Si les donnees ne permettent pas de repondre "
        f"pleinement, dis-le."
    )

    return call_llm([{"role": "user", "content": prompt}], max_tokens=800)


# --------------------------------------------------------------------------
# Point d'entree principal
# --------------------------------------------------------------------------

def handle(question: str, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Planifie puis execute chaque etape du plan, en mettant a jour le contexte au
    fur et a mesure. Retourne :
      {
        "plan": [{"agent": str, "params": {...}}, ...],
        "steps": [{"agent": str, "success": bool, "data": ..., "error": ...}, ...],
        "answer": Optional[str],   # synthese en langage naturel (si LLM dispo et >=1 succes)
        "context": Dict,           # contexte mis a jour, a renvoyer au tour suivant
      }
    """
    context = {**EMPTY_CONTEXT, **(context or {})}

    if not question or not question.strip():
        return {"plan": [], "steps": [], "answer": None, "error": "Question vide", "context": context}

    question = question.strip()
    steps_plan = plan(question, context)

    executed_steps = []
    for step in steps_plan:
        agent_name = step["agent"]
        agent_module = AGENT_REGISTRY[agent_name]
        params = _merge_context_into_params(step.get("params", {}), context, agent_module)

        try:
            result = agent_module.run(question, params)
        except Exception as e:
            result = {"success": False, "data": None, "error": f"Erreur interne de l'agent: {e}"}

        context = _update_context(context, agent_name, params, result)

        executed_steps.append({
            "agent": agent_name,
            "success": result["success"],
            "data": result["data"],
            "error": result["error"],
        })

    answer = _synthesize(question, executed_steps)

    return {
        "plan": steps_plan,
        "steps": executed_steps,
        "answer": answer,
        "context": context,
    }
