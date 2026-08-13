from models import SessionLocal, Researcher, Skill, Publication
from typing import List, Dict, Any, Optional, Tuple
from sentence_transformers import SentenceTransformer
from rank_bm25 import BM25Okapi
import difflib
import faiss
import numpy as np
import re

from text_utils import normalize_text


# Charger le modèle une fois au démarrage
model = SentenceTransformer('sentence-transformers/distiluse-base-multilingual-cased-v2')

# Poids de la recherche hybride : score final = EMBEDDING_WEIGHT * similarité sémantique
# + BM25_WEIGHT * score mots-clés normalisé. L'embedding reste le signal principal
# (il comprend les synonymes/paraphrases), BM25 rattrape les correspondances exactes
# (acronymes, noms propres, termes techniques rares) que le modèle sémantique rate parfois.
EMBEDDING_WEIGHT = 0.65
BM25_WEIGHT = 0.35

# Cache des laboratoires et établissements disponibles
AVAILABLE_LABS = None
AVAILABLE_ETABS = None

# Cache des index BM25 (corpus tokenisé + ids alignés)
_RESEARCHER_BM25 = None
_RESEARCHER_BM25_IDS = None
_PUBLICATION_BM25 = None
_PUBLICATION_BM25_IDS = None

# Cache des matrices d'embeddings (évite de reparser le JSON et de recalculer la
# similarité chercheur par chercheur / publication par publication à chaque requête)
_RESEARCHER_EMB_MATRIX = None
_RESEARCHER_EMB_NORMS = None
_RESEARCHER_EMB_IDS = None
_RESEARCHER_META = None

_PUBLICATION_EMB_MATRIX = None
_PUBLICATION_EMB_NORMS = None
_PUBLICATION_EMB_IDS = None
_PUBLICATION_META = None

# Cache des index vectoriels FAISS (un par matrice d'embeddings ci-dessus)
_RESEARCHER_FAISS_INDEX = None
_PUBLICATION_FAISS_INDEX = None


def _build_faiss_index(matrix: np.ndarray, norms: np.ndarray) -> faiss.Index:
    """
    Construit un index vectoriel FAISS a partir d'une matrice d'embeddings deja chargee.
    Les vecteurs sont normalises avant indexation pour que le produit scalaire
    (IndexFlatIP) equivaille a la similarite cosinus utilisee partout ailleurs dans
    le projet.

    IndexFlatIP fait une recherche EXACTE (pas approximative) : a cette echelle
    (quelques milliers de vecteurs), c'est le bon choix -- memes resultats qu'un
    calcul brute-force numpy, mais via une vraie structure d'index plutot qu'un
    produit matriciel manuel. Si le corpus grossissait significativement, il
    suffirait de remplacer IndexFlatIP par un index approximatif (IndexHNSWFlat,
    IndexIVFFlat) sans changer l'appelant.
    """
    normalized = matrix / norms[:, None]
    normalized = np.ascontiguousarray(normalized, dtype=np.float32)
    index = faiss.IndexFlatIP(normalized.shape[1])
    index.add(normalized)
    return index


def _faiss_scores(index: faiss.Index, n_total: int, query_embedding: np.ndarray) -> np.ndarray:
    """
    Similarite cosinus de la requete contre tous les documents indexes, via FAISS,
    remise dans l'ordre d'origine des documents (meme forme qu'un calcul dense) pour
    rester compatible avec la fusion de score hybride (embeddings + BM25) existante.
    """
    query = query_embedding.astype(np.float32)
    query_norm = np.linalg.norm(query) or 1e-9
    query = (query / query_norm).reshape(1, -1)
    distances, indices = index.search(query, n_total)
    scores = np.zeros(n_total, dtype=np.float32)
    scores[indices[0]] = distances[0]
    return scores


def _tokenize(text: str) -> List[str]:
    return re.findall(r"\w+", (text or "").lower())


def _researcher_bm25_text(researcher: Researcher) -> str:
    skills_text = " ".join(s.term for s in researcher.skills)
    parts = [researcher.name, researcher.laboratoire or "", researcher.equipe or "",
              researcher.etablissement or "", skills_text]
    return " ".join(p for p in parts if p)


def _load_researcher_bm25():
    global _RESEARCHER_BM25, _RESEARCHER_BM25_IDS
    if _RESEARCHER_BM25 is None:
        db = SessionLocal()
        try:
            researchers = db.query(Researcher).all()
            _RESEARCHER_BM25_IDS = [r.id for r in researchers]
            corpus = [_tokenize(_researcher_bm25_text(r)) for r in researchers]
            _RESEARCHER_BM25 = BM25Okapi(corpus)
        finally:
            db.close()
    return _RESEARCHER_BM25, _RESEARCHER_BM25_IDS


def _load_publication_bm25():
    global _PUBLICATION_BM25, _PUBLICATION_BM25_IDS
    if _PUBLICATION_BM25 is None:
        db = SessionLocal()
        try:
            publications = db.query(Publication).all()
            _PUBLICATION_BM25_IDS = [p.id for p in publications]
            corpus = [_tokenize(f"{p.title or ''} {p.abstract or ''}") for p in publications]
            _PUBLICATION_BM25 = BM25Okapi(corpus)
        finally:
            db.close()
    return _PUBLICATION_BM25, _PUBLICATION_BM25_IDS


def _bm25_scores_by_id(bm25: BM25Okapi, ids: List[int], query: str) -> Dict[int, float]:
    """Calcule les scores BM25 pour la requête et les normalise entre 0 et 1."""
    raw_scores = bm25.get_scores(_tokenize(query))
    max_score = max(raw_scores) if len(raw_scores) else 0
    if max_score <= 0:
        return {doc_id: 0.0 for doc_id in ids}
    return {doc_id: float(score) / max_score for doc_id, score in zip(ids, raw_scores)}


def _load_researcher_embeddings():
    """Charge et met en cache la matrice d'embeddings + métadonnées de tous les chercheurs."""
    global _RESEARCHER_EMB_MATRIX, _RESEARCHER_EMB_NORMS, _RESEARCHER_EMB_IDS, _RESEARCHER_META
    if _RESEARCHER_EMB_MATRIX is None:
        db = SessionLocal()
        try:
            researchers = db.query(Researcher).filter(Researcher.embedding != None).all()
            ids, vectors, meta = [], [], {}
            for r in researchers:
                ids.append(r.id)
                vectors.append(r.get_embedding())
                meta[r.id] = {
                    "name": r.name,
                    "laboratoire": r.laboratoire,
                    "equipe": r.equipe,
                    "etablissement": r.etablissement,
                    "h_index": r.h_index,
                    "n_publications": r.n_publications,
                    "skills": [s.term for s in r.skills[:10]],
                }
            matrix = np.array(vectors, dtype=np.float32)
            norms = np.linalg.norm(matrix, axis=1)
            norms[norms == 0] = 1e-9
            _RESEARCHER_EMB_MATRIX, _RESEARCHER_EMB_NORMS = matrix, norms
            _RESEARCHER_EMB_IDS, _RESEARCHER_META = ids, meta
        finally:
            db.close()
    return _RESEARCHER_EMB_MATRIX, _RESEARCHER_EMB_NORMS, _RESEARCHER_EMB_IDS, _RESEARCHER_META


def _load_publication_embeddings():
    """Charge et met en cache la matrice d'embeddings + métadonnées de toutes les publications."""
    global _PUBLICATION_EMB_MATRIX, _PUBLICATION_EMB_NORMS, _PUBLICATION_EMB_IDS, _PUBLICATION_META
    if _PUBLICATION_EMB_MATRIX is None:
        db = SessionLocal()
        try:
            publications = db.query(Publication).filter(Publication.embedding != None).all()
            ids, vectors, meta = [], [], {}
            for p in publications:
                ids.append(p.id)
                vectors.append(p.get_embedding())
                meta[p.id] = {
                    "title": p.title,
                    "abstract": p.abstract,
                    "cover_date": p.cover_date,
                    "citedby_count": p.citedby_count,
                    "researcher_name": p.researcher.name if p.researcher else None,
                    "laboratoire": p.researcher.laboratoire if p.researcher else None,
                }
            matrix = np.array(vectors, dtype=np.float32)
            norms = np.linalg.norm(matrix, axis=1)
            norms[norms == 0] = 1e-9
            _PUBLICATION_EMB_MATRIX, _PUBLICATION_EMB_NORMS = matrix, norms
            _PUBLICATION_EMB_IDS, _PUBLICATION_META = ids, meta
        finally:
            db.close()
    return _PUBLICATION_EMB_MATRIX, _PUBLICATION_EMB_NORMS, _PUBLICATION_EMB_IDS, _PUBLICATION_META


def _load_researcher_faiss_index() -> Optional[faiss.Index]:
    """Construit et met en cache l'index FAISS des chercheurs (a partir des embeddings deja charges)."""
    global _RESEARCHER_FAISS_INDEX
    if _RESEARCHER_FAISS_INDEX is None:
        matrix, norms, ids, _ = _load_researcher_embeddings()
        if ids:
            _RESEARCHER_FAISS_INDEX = _build_faiss_index(matrix, norms)
    return _RESEARCHER_FAISS_INDEX


def _load_publication_faiss_index() -> Optional[faiss.Index]:
    """Construit et met en cache l'index FAISS des publications (a partir des embeddings deja charges)."""
    global _PUBLICATION_FAISS_INDEX
    if _PUBLICATION_FAISS_INDEX is None:
        matrix, norms, ids, _ = _load_publication_embeddings()
        if ids:
            _PUBLICATION_FAISS_INDEX = _build_faiss_index(matrix, norms)
    return _PUBLICATION_FAISS_INDEX


def _load_available_filters():
    """Charger les laboratoires et établissements disponibles."""
    global AVAILABLE_LABS, AVAILABLE_ETABS
    if AVAILABLE_LABS is None or AVAILABLE_ETABS is None:
        db = SessionLocal()
        try:
            labs = set()
            etabs = set()
            for r in db.query(Researcher).all():
                if r.laboratoire:
                    labs.add(r.laboratoire)
                if r.etablissement:
                    etabs.add(r.etablissement)
            AVAILABLE_LABS = sorted(list(labs))
            AVAILABLE_ETABS = sorted(list(etabs))
        finally:
            db.close()
    return AVAILABLE_LABS, AVAILABLE_ETABS


def get_available_filters() -> Dict[str, List[str]]:
    """Retourne les filtres disponibles (laboratoires, établissements)."""
    labs, etabs = _load_available_filters()
    return {
        "laboratoires": labs,
        "etablissements": etabs
    }


def extract_filters(query: str) -> Tuple[str, Dict[str, Optional[str]]]:
    """
    Extrait les filtres (laboratoire, établissement, compétences) de la requête.
    Retourne: (requête_nettoyée, filtres_extraits)
    """
    labs, etabs = _load_available_filters()
    query_lower = query.lower()
    
    filters = {
        "laboratoire": None,
        "etablissement": None,
        "required_skills": []
    }
    
    cleaned_query = query
    
    # Extraire les laboratoires
    for lab in labs:
        if lab.lower() in query_lower:
            filters["laboratoire"] = lab
            # Nettoyer la requête en retirant le laboratoire
            cleaned_query = re.sub(
                r'\b' + re.escape(lab) + r'\b',
                '',
                cleaned_query,
                flags=re.IGNORECASE
            ).strip()
    
    # Extraire les établissements
    for etab in etabs:
        if etab.lower() in query_lower:
            filters["etablissement"] = etab
            # Nettoyer la requête en retirant l'établissement
            cleaned_query = re.sub(
                r'\b' + re.escape(etab) + r'\b',
                '',
                cleaned_query,
                flags=re.IGNORECASE
            ).strip()
    
    return cleaned_query, filters


def search_by_similarity(query: str, top_k: int = 10, laboratoire: Optional[str] = None, 
                       etablissement: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Recherche les chercheurs les plus similaires à la requête (sémantique).
    Supporte le filtrage optionnel par laboratoire et établissement.
    """
    # Extraire automatiquement les filtres si présents dans la requête
    cleaned_query, auto_filters = extract_filters(query)
    
    # Utiliser les filtres automatiques s'ils ne sont pas fournis explicitement
    if laboratoire is None and auto_filters["laboratoire"] is not None:
        laboratoire = auto_filters["laboratoire"]
    if etablissement is None and auto_filters["etablissement"] is not None:
        etablissement = auto_filters["etablissement"]
    
    # Scores BM25 (mots-clés) alignés par id de chercheur, sur la requête brute
    bm25, bm25_ids = _load_researcher_bm25()
    bm25_scores = _bm25_scores_by_id(bm25, bm25_ids, query)

    _, _, ids, meta = _load_researcher_embeddings()
    if not ids:
        return []
    faiss_index = _load_researcher_faiss_index()

    # Générer l'embedding de la requête nettoyée et calculer toutes les similarités d'un coup
    query_embedding = model.encode(cleaned_query if cleaned_query.strip() else query)
    embedding_scores = _faiss_scores(faiss_index, len(ids), query_embedding)

    # Normalises une fois hors boucle (accents/apostrophes/casse insensibles, ex: un
    # laboratoire extrait approximativement d'une question en langage naturel doit
    # quand meme matcher le nom canonique en base)
    normalized_lab_filter = normalize_text(laboratoire) if laboratoire else None
    normalized_etab_filter = normalize_text(etablissement) if etablissement else None

    results = []
    for idx, researcher_id in enumerate(ids):
        info = meta[researcher_id]

        # Appliquer les filtres
        if normalized_lab_filter and normalize_text(info["laboratoire"]) != normalized_lab_filter:
            continue
        if normalized_etab_filter and normalize_text(info["etablissement"]) != normalized_etab_filter:
            continue

        keyword_score = bm25_scores.get(researcher_id, 0.0)
        hybrid_score = EMBEDDING_WEIGHT * float(embedding_scores[idx]) + BM25_WEIGHT * keyword_score

        results.append({**info, "score": hybrid_score})

    # Trier par score décroissant
    results.sort(key=lambda x: x["score"], reverse=True)

    return results[:top_k]


def search_publications_by_similarity(query: str, top_k: int = 10) -> List[Dict[str, Any]]:
    """
    Recherche sémantique sur les publications (titre + résumé).
    Utile pour retrouver les travaux les plus proches d'une question, indépendamment
    du profil global du chercheur.
    """
    bm25, bm25_ids = _load_publication_bm25()
    bm25_scores = _bm25_scores_by_id(bm25, bm25_ids, query)

    _, _, ids, meta = _load_publication_embeddings()
    if not ids:
        return []
    faiss_index = _load_publication_faiss_index()

    query_embedding = model.encode(query)
    embedding_scores = _faiss_scores(faiss_index, len(ids), query_embedding)

    results = []
    for idx, pub_id in enumerate(ids):
        keyword_score = bm25_scores.get(pub_id, 0.0)
        hybrid_score = EMBEDDING_WEIGHT * float(embedding_scores[idx]) + BM25_WEIGHT * keyword_score
        results.append({**meta[pub_id], "score": hybrid_score})

    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:top_k]


def get_researchers_by_skill(skill_term: str) -> List[Dict[str, Any]]:
    """Récupère les chercheurs travaillant sur un domaine spécifique."""
    db = SessionLocal()
    try:
        skill = db.query(Skill).filter_by(term=skill_term.lower()).first()
        if not skill:
            return []
        
        researchers = []
        for researcher in skill.researchers:
            researchers.append({
                "name": researcher.name,
                "laboratoire": researcher.laboratoire,
                "equipe": researcher.equipe,
                "etablissement": researcher.etablissement,
                "h_index": researcher.h_index,
                "n_publications": researcher.n_publications,
                "skills": [s.term for s in researcher.skills[:10]]
            })
        
        return researchers
    finally:
        db.close()


def search_researchers(query: str) -> List[Dict[str, Any]]:
    """Recherche les chercheurs par plusieurs critères."""
    db = SessionLocal()
    try:
        query_lower = query.lower()
        results = []
        
        researchers = db.query(Researcher).all()
        
        for researcher in researchers:
            text_parts = [
                researcher.name,
                researcher.laboratoire or "",
                researcher.equipe or "",
                researcher.etablissement or "",
            ]
            full_text = " ".join(text_parts).lower()
            
            skills_text = " ".join([s.term for s in researcher.skills])
            
            if query_lower in full_text or query_lower in skills_text:
                results.append({
                    "name": researcher.name,
                    "laboratoire": researcher.laboratoire,
                    "equipe": researcher.equipe,
                    "etablissement": researcher.etablissement,
                    "h_index": researcher.h_index,
                    "n_publications": researcher.n_publications,
                    "skills": [s.term for s in researcher.skills[:10]]
                })
        
        return results
    finally:
        db.close()


def get_all_researchers() -> List[Dict[str, Any]]:
    """Récupère tous les chercheurs."""
    db = SessionLocal()
    try:
        researchers = db.query(Researcher).all()
        results = []
        for researcher in researchers:
            results.append({
                "name": researcher.name,
                "laboratoire": researcher.laboratoire,
                "equipe": researcher.equipe,
                "etablissement": researcher.etablissement,
                "h_index": researcher.h_index,
                "n_publications": researcher.n_publications,
                "skills": [s.term for s in researcher.skills[:10]]
            })
        return results
    finally:
        db.close()


def get_all_skills() -> List[str]:
    """Récupère tous les domaines de compétence."""
    db = SessionLocal()
    try:
        skills = db.query(Skill).all()
        return [skill.term for skill in skills]
    finally:
        db.close()


def resolve_researcher_name(query_name: str, cutoff: float = 0.72) -> Optional[str]:
    """
    Retrouve le nom canonique d'un chercheur a partir d'un texte approximatif (faute
    de frappe, casse/accents differents, prenom+nom separes par un espace au lieu d'un
    point...). Essaie dans l'ordre : correspondance exacte, correspondance partielle
    (substring non ambigue), puis correspondance floue (difflib) en dernier recours.
    Retourne None si rien d'assez proche n'est trouve.
    """
    if not query_name or not query_name.strip():
        return None

    db = SessionLocal()
    try:
        all_names = [row[0] for row in db.query(Researcher.name).all()]
    finally:
        db.close()

    normalized_query = normalize_text(query_name)
    normalized_to_name: Dict[str, str] = {}
    for name in all_names:
        normalized_to_name.setdefault(normalize_text(name), name)

    if normalized_query in normalized_to_name:
        return normalized_to_name[normalized_query]

    substring_matches = [n for norm, n in normalized_to_name.items() if normalized_query in norm]
    if len(substring_matches) == 1:
        return substring_matches[0]

    # Comparaison floue : contre le nom complet ET contre chaque partie (prenom/nom
    # separes), pour matcher un nom de famille seul meme deforme (ex: "ibnhmar" ~
    # "benlahmar" dans "ELHABIB.BENLAHMAR" -- le ratio de similarite sur le nom
    # complet serait trop bas, mais sur le seul nom de famille il passe le seuil).
    variant_to_name = dict(normalized_to_name)
    for norm_full, name in normalized_to_name.items():
        for token in norm_full.split(" "):
            if len(token) >= 3:
                variant_to_name.setdefault(token, name)

    # Essaie plusieurs formes de la requete : telle quelle, sans espaces (ex: "ibn
    # hmar" -> "ibnhmar", un espace en trop qui casse sinon la comparaison), et
    # chaque mot individuellement -- on garde la meilleure correspondance obtenue.
    query_variants = [normalized_query, normalized_query.replace(" ", "")]
    query_variants += [t for t in normalized_query.split(" ") if len(t) >= 3]

    best_name, best_ratio = None, 0.0
    for q_variant in query_variants:
        matches = difflib.get_close_matches(q_variant, variant_to_name.keys(), n=1, cutoff=cutoff)
        if not matches:
            continue
        ratio = difflib.SequenceMatcher(None, q_variant, matches[0]).ratio()
        if ratio > best_ratio:
            best_ratio, best_name = ratio, variant_to_name[matches[0]]

    return best_name


def get_publications_by_researcher(name_query: str, top_k: int = 10) -> List[Dict[str, Any]]:
    """
    Liste les publications d'UN chercheur precis (resolution floue du nom incluse),
    triees par nombre de citations decroissant. A distinguer de
    search_publications_by_similarity() qui cherche par sujet dans TOUTES les
    publications sans egard a l'auteur.
    """
    canonical_name = resolve_researcher_name(name_query)
    if not canonical_name:
        return []

    db = SessionLocal()
    try:
        researcher = db.query(Researcher).filter(Researcher.name == canonical_name).first()
        if not researcher:
            return []

        publications = sorted(
            researcher.publications,
            key=lambda p: p.citedby_count or 0,
            reverse=True,
        )

        return [
            {
                "title": p.title,
                "abstract": p.abstract,
                "cover_date": p.cover_date,
                "citedby_count": p.citedby_count,
                "researcher_name": researcher.name,
                "laboratoire": researcher.laboratoire,
                "score": 1.0,
            }
            for p in publications[:top_k]
        ]
    finally:
        db.close()


def get_researcher_profile(name_query: str) -> Optional[Dict[str, Any]]:
    """
    Profil complet d'un chercheur (identite, labo, competences), avec resolution
    floue du nom : tolere les fautes de frappe / noms mal formates.
    """
    canonical_name = resolve_researcher_name(name_query)
    if not canonical_name:
        return None

    db = SessionLocal()
    try:
        r = db.query(Researcher).filter(Researcher.name == canonical_name).first()
        if not r:
            return None
        return {
            "name": r.name,
            "laboratoire": r.laboratoire,
            "equipe": r.equipe,
            "etablissement": r.etablissement,
            "h_index": r.h_index,
            "n_publications": r.n_publications,
            "skills": [s.term for s in r.skills[:15]],
            "matched_from_query": name_query,
        }
    finally:
        db.close()


def find_co_researchers(researcher_name: str, top_k: int = 5) -> List[Dict[str, Any]]:
    """
    Trouve les co-chercheurs potentiels basés sur:
    1. Compétences similaires
    2. H-index comparable
    3. Laboratoire/établissement

    Retourne une liste de co-chercheurs triés par compatibilité.
    """
    db = SessionLocal()
    try:
        # Trouver le chercheur principal (avec resolution floue en secours si le nom
        # donne ne correspond a rien exactement/partiellement)
        main_researcher = db.query(Researcher).filter(
            Researcher.name.ilike(f"%{researcher_name}%")
        ).first()

        if not main_researcher:
            canonical_name = resolve_researcher_name(researcher_name)
            if canonical_name:
                main_researcher = db.query(Researcher).filter(Researcher.name == canonical_name).first()

        if not main_researcher:
            return []
        
        # Récupérer ses compétences
        main_skills = set([s.term for s in main_researcher.skills])
        main_h_index = main_researcher.h_index or 0
        
        # Trouver les chercheurs avec compétences similaires
        potential_collaborators = []
        
        all_researchers = db.query(Researcher).filter(
            Researcher.id != main_researcher.id
        ).all()
        
        for researcher in all_researchers:
            researcher_skills = set([s.term for s in researcher.skills])
            
            # Calculer la similarité de compétences (Jaccard)
            if main_skills and researcher_skills:
                intersection = len(main_skills & researcher_skills)
                union = len(main_skills | researcher_skills)
                skills_similarity = intersection / union if union > 0 else 0
            else:
                skills_similarity = 0
            
            # Calculer la compatibilité h-index (plus proche = meilleur)
            researcher_h_index = researcher.h_index or 0
            h_index_diff = abs(main_h_index - researcher_h_index)
            h_index_compatibility = 1 / (1 + h_index_diff)  # Normaliser entre 0 et 1
            
            # Score global (70% compétences + 30% h-index)
            compatibility_score = (0.7 * skills_similarity) + (0.3 * h_index_compatibility)
            
            if compatibility_score > 0:
                potential_collaborators.append({
                    "name": researcher.name,
                    "laboratoire": researcher.laboratoire,
                    "equipe": researcher.equipe,
                    "etablissement": researcher.etablissement,
                    "h_index": researcher.h_index,
                    "n_publications": researcher.n_publications,
                    "skills": [s.term for s in researcher.skills[:10]],
                    "compatibility_score": float(compatibility_score),
                    "shared_skills": list(main_skills & researcher_skills)
                })
        
        # Trier par score de compatibilité
        potential_collaborators.sort(key=lambda x: x["compatibility_score"], reverse=True)
        
        return potential_collaborators[:top_k]
    finally:
        db.close()
