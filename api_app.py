import json
import re
from pathlib import Path
from typing import List, Dict, Any, Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from db_service import (
    search_by_similarity,
    get_available_filters,
    extract_filters,
    find_co_researchers,
    search_publications_by_similarity,
    _load_researcher_embeddings,
    _load_publication_embeddings,
    _load_researcher_bm25,
    _load_publication_bm25,
)
from rag_service import generate_answer
from insights_service import (
    get_sujets_porteurs,
    get_consortiums,
    get_strategy_for_researcher,
    get_collaboration_recommendations_for_researcher,
)
import conversation_logger
import orchestrator

app = FastAPI(title="Scopus Research API", version="0.3.0")
STOP_WORDS = {"le", "la", "les", "un", "une", "des", "du", "de", "et", "ou", "dans", "sur", "pour", "avec", "qui", "quel", "quels", "quelle", "quelles", "est", "sont", "chercheur", "chercheurs", "chercheuse", "chercheuses", "laboratoire", "laboratoires", "equipe", "equipes", "profil", "profils", "a", "an", "the", "and", "or", "of", "in", "on", "for", "with"}


@app.on_event("startup")
def warm_up_caches():
    """Pré-charge les index BM25 et les matrices d'embeddings au démarrage,
    pour que le premier utilisateur ne paie pas le coût de construction du cache."""
    _load_researcher_embeddings()
    _load_publication_embeddings()
    _load_researcher_bm25()
    _load_publication_bm25()


class QueryRequest(BaseModel):
    question: str
    laboratoire: Optional[str] = None
    etablissement: Optional[str] = None


class SearchResult(BaseModel):
    name: str
    laboratoire: str
    equipe: str
    etablissement: str
    h_index: Optional[int] = None
    n_publications: Optional[int] = None
    skills: List[str]
    score: float


class SearchResponse(BaseModel):
    question: str
    results: List[SearchResult]
    applied_filters: Dict[str, Optional[str]] = {}


class FiltersResponse(BaseModel):
    laboratoires: List[str]
    etablissements: List[str]


class CoResearcherResult(BaseModel):
    name: str
    laboratoire: str
    equipe: str
    etablissement: str
    h_index: Optional[int] = None
    n_publications: Optional[int] = None
    skills: List[str]
    compatibility_score: float
    shared_skills: List[str]


class CoResearcherResponse(BaseModel):
    researcher_name: str
    co_researchers: List[CoResearcherResult]


class PublicationResult(BaseModel):
    title: str
    abstract: Optional[str] = None
    cover_date: Optional[str] = None
    citedby_count: Optional[int] = None
    researcher_name: Optional[str] = None
    laboratoire: Optional[str] = None
    score: float


class PublicationSearchResponse(BaseModel):
    question: str
    results: List[PublicationResult]


class AskResponse(BaseModel):
    question: str
    answer: Optional[str] = None
    generated: bool
    results: List[SearchResult]
    applied_filters: Dict[str, Optional[str]] = {}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/filters", response_model=FiltersResponse)
def get_filters():
    """Retourne les filtres disponibles."""
    filters = get_available_filters()
    return FiltersResponse(
        laboratoires=filters["laboratoires"],
        etablissements=filters["etablissements"]
    )


def normalize_terms(text: str) -> List[str]:
    tokens = re.sub(r"[^a-z0-9]+", " ", text.lower()).split()
    return [t for t in tokens if len(t) > 2 and t not in STOP_WORDS]


@app.post("/search", response_model=SearchResponse)
def search(req: QueryRequest):
    if not req.question.strip():
        raise HTTPException(status_code=400, detail="Question vide")

    # Utiliser les filtres fournis ou les extraire automatiquement
    lab = req.laboratoire
    etab = req.etablissement
    
    # Utiliser la recherche sémantique depuis la base de données
    results = search_by_similarity(
        req.question.strip(),
        top_k=10,
        laboratoire=lab,
        etablissement=etab
    )
    
    # Convertir les résultats en objets SearchResult
    matches = [
        SearchResult(
            name=r["name"],
            laboratoire=r.get("laboratoire", ""),
            equipe=r.get("equipe", ""),
            etablissement=r.get("etablissement", ""),
            h_index=r.get("h_index"),
            n_publications=r.get("n_publications"),
            skills=r.get("skills", []),
            score=round(r["score"], 4)
        )
        for r in results
    ]
    
    applied_filters = {
        "laboratoire": lab,
        "etablissement": etab
    }
    
    return SearchResponse(
        question=req.question.strip(),
        results=matches,
        applied_filters=applied_filters
    )


@app.post("/ask", response_model=AskResponse)
def ask(req: QueryRequest):
    """
    Recherche des chercheurs pertinents puis génère une réponse en langage naturel
    avec citations (RAG), si OPENROUTER_API_KEY est configurée côté serveur.
    Sans clé API, `answer` est absent et `generated` vaut False : le client doit
    alors afficher la liste `results` brute (comportement de /search).
    """
    if not req.question.strip():
        raise HTTPException(status_code=400, detail="Question vide")

    lab = req.laboratoire
    etab = req.etablissement

    results = search_by_similarity(
        req.question.strip(),
        top_k=10,
        laboratoire=lab,
        etablissement=etab
    )

    answer = generate_answer(req.question.strip(), results)

    matches = [
        SearchResult(
            name=r["name"],
            laboratoire=r.get("laboratoire", ""),
            equipe=r.get("equipe", ""),
            etablissement=r.get("etablissement", ""),
            h_index=r.get("h_index"),
            n_publications=r.get("n_publications"),
            skills=r.get("skills", []),
            score=round(r["score"], 4)
        )
        for r in results
    ]

    return AskResponse(
        question=req.question.strip(),
        answer=answer,
        generated=answer is not None,
        results=matches,
        applied_filters={"laboratoire": lab, "etablissement": etab}
    )


@app.post("/co-researchers", response_model=CoResearcherResponse)
def get_co_researchers(req: QueryRequest):
    """Trouve les co-chercheurs potentiels basés sur compétences et H-index."""
    if not req.question.strip():
        raise HTTPException(status_code=400, detail="Nom de chercheur vide")
    
    # Utiliser la requête comme nom de chercheur
    results = find_co_researchers(req.question.strip(), top_k=10)
    
    # Convertir les résultats en objets CoResearcherResult
    matches = [
        CoResearcherResult(
            name=r["name"],
            laboratoire=r.get("laboratoire", ""),
            equipe=r.get("equipe", ""),
            etablissement=r.get("etablissement", ""),
            h_index=r.get("h_index"),
            n_publications=r.get("n_publications"),
            skills=r.get("skills", []),
            compatibility_score=round(r["compatibility_score"], 4),
            shared_skills=r.get("shared_skills", [])
        )
        for r in results
    ]
    
    return CoResearcherResponse(
        researcher_name=req.question.strip(),
        co_researchers=matches
    )


@app.post("/search-publications", response_model=PublicationSearchResponse)
def search_publications(req: QueryRequest):
    """Recherche sémantique directement sur les titres et résumés des publications."""
    if not req.question.strip():
        raise HTTPException(status_code=400, detail="Question vide")

    results = search_publications_by_similarity(req.question.strip(), top_k=10)

    matches = [
        PublicationResult(
            title=r["title"],
            abstract=r.get("abstract"),
            cover_date=r.get("cover_date"),
            citedby_count=r.get("citedby_count"),
            researcher_name=r.get("researcher_name"),
            laboratoire=r.get("laboratoire"),
            score=round(r["score"], 4)
        )
        for r in results
    ]

    return PublicationSearchResponse(
        question=req.question.strip(),
        results=matches
    )


@app.get("/sujets-porteurs")
def sujets_porteurs(top_n: int = 10):
    """Sujets en plus forte croissance (issus du pipeline batch trends_dashboard_data.py)."""
    return {"results": get_sujets_porteurs(top_n=top_n)}


@app.get("/consortiums")
def consortiums(laboratoire: Optional[str] = None, terme: Optional[str] = None, top_n: int = 10):
    """Suggestions de consortiums multi-laboratoires (issues de scripts/consortium_suggestions.py)."""
    return {"results": get_consortiums(laboratoire=laboratoire, terme=terme, top_n=top_n)}


@app.get("/strategie/{researcher_name}")
def strategie(researcher_name: str):
    """Recommandation stratégique precalculee pour un chercheur (scripts/strategy_advisor.py)."""
    result = get_strategy_for_researcher(researcher_name)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Aucune recommandation trouvee pour '{researcher_name}'")
    return result


@app.get("/collaboration-recommendations/{researcher_name}")
def collaboration_recommendations(researcher_name: str, top_k: int = 5):
    """
    Recommandations de collaboration INTER-LABORATOIRE precalculees (TF-IDF + graphe de
    co-auteurs reels, scripts/collaboration_recommendations.py). A distinguer de
    /co-researchers qui est calcule a la volee sur les competences et le h-index.
    """
    results = get_collaboration_recommendations_for_researcher(researcher_name, top_k=top_k)
    if not results:
        raise HTTPException(status_code=404, detail=f"Aucune recommandation trouvee pour '{researcher_name}'")
    return {"researcher_name": researcher_name, "results": results}


class AgentContext(BaseModel):
    researcher_name: Optional[str] = None
    laboratoire: Optional[str] = None
    etablissement: Optional[str] = None


class AgentRequest(BaseModel):
    question: str
    context: Optional[AgentContext] = None


@app.post("/agent")
def agent(req: AgentRequest):
    """
    Point d'entree unique : un agent "maitre" planifie (via LLM, OPENROUTER_API_KEY
    requise pour un vrai plan intelligent, sinon repli sur un plan a une etape avec
    l'agent researcher_search) une sequence de 1 a 3 etapes, chacune deleguee a
    l'agent responsable du cas d'usage. Une synthese finale combine les resultats
    de toutes les etapes reussies en une reponse en langage naturel.

    Reponse : {"plan": [...], "steps": [{"agent", "success", "data", "error"}, ...],
    "answer": Optional[str], "context": Dict}.

    Le champ `context` (optionnel, en entree) porte le contexte conversationnel du
    tour precedent (dernier chercheur/laboratoire/etablissement mentionne) — a
    renvoyer tel quel a chaque appel pour que les questions de suivi ("et lui ?")
    fonctionnent. La reponse renvoie un `context` mis a jour a reutiliser au tour
    suivant.
    """
    if not req.question.strip():
        raise HTTPException(status_code=400, detail="Question vide")

    context = req.context.model_dump() if req.context else None
    result = orchestrator.handle(req.question.strip(), context)

    conversation_logger.log_turn(
        question=req.question.strip(),
        context=context,
        plan=result.get("plan", []),
        steps=result.get("steps", []),
        answer=result.get("answer"),
    )

    return result


@app.get("/conversation-logs/recent")
def conversation_logs_recent(limit: int = 20):
    """
    Derniers echanges journalises dans MongoDB (question, plan, agents declenches,
    reponse) -- utile pour l'analyse d'usage reel, a distinguer des jeux de
    questions de reference statiques (eval_questions.json, eval_agents.json).
    Liste vide si MongoDB n'est pas configure/disponible (pas une erreur).
    """
    return {"results": conversation_logger.get_recent_turns(limit=limit)}
