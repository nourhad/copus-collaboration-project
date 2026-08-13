"""
Journalisation des echanges du chatbot dans MongoDB (donnees semi-structurees :
la forme d'un tour varie selon les agents declenches -- un plan a une etape avec
une liste de chercheurs n'a pas la meme forme qu'un profil unique ou une strategie
-- ce qui se modelise mal en tables relationnelles fixes, contrairement a
scopus_data.db qui reste le bon choix pour les donnees structurees chercheurs/
publications).

Best-effort et non-bloquant : si MongoDB n'est pas disponible (dev local sans
Docker, par exemple), la journalisation est silencieusement desactivee -- elle
ne doit jamais faire echouer une requete /agent.
"""

import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

_collection = None
_disabled = False


def _get_collection():
    global _collection, _disabled
    if _disabled or _collection is not None:
        return _collection

    try:
        import pymongo

        uri = os.environ.get("MONGODB_URI", "mongodb://localhost:27017")
        client = pymongo.MongoClient(uri, serverSelectionTimeoutMS=1500)
        client.admin.command("ping")
        db_name = os.environ.get("MONGODB_DB", "scopus_chatbot")
        _collection = client[db_name]["conversation_logs"]
    except Exception:
        _disabled = True
        _collection = None

    return _collection


def log_turn(
    question: str,
    context: Optional[Dict[str, Any]],
    plan: List[Dict[str, Any]],
    steps: List[Dict[str, Any]],
    answer: Optional[str],
) -> None:
    """Enregistre un echange complet (question, plan, resultats par etape, reponse
    de synthese). Echoue silencieusement si MongoDB est indisponible."""
    collection = _get_collection()
    if collection is None:
        return

    try:
        collection.insert_one({
            "timestamp": datetime.now(timezone.utc),
            "question": question,
            "context": context,
            "plan": plan,
            "steps": [
                {
                    "agent": s.get("agent"),
                    "success": s.get("success"),
                    "error": s.get("error"),
                    "n_results": len(s["data"]) if isinstance(s.get("data"), list) else (1 if s.get("data") else 0),
                }
                for s in steps
            ],
            "answer": answer,
        })
    except Exception:
        pass


def get_recent_turns(limit: int = 20) -> List[Dict[str, Any]]:
    """Derniers echanges journalises, plus recents en premier. Liste vide si
    MongoDB est indisponible (pas une erreur : c'est une source secondaire,
    l'assistant doit rester utilisable sans elle)."""
    collection = _get_collection()
    if collection is None:
        return []

    try:
        docs = list(collection.find({}, {"_id": 0}).sort("timestamp", -1).limit(limit))
        for doc in docs:
            doc["timestamp"] = doc["timestamp"].isoformat()
        return docs
    except Exception:
        return []
