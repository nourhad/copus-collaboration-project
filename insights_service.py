"""
Expose les analyses déjà produites par le pipeline batch (scripts/) au chatbot :
sujets porteurs, suggestions de consortiums, stratégie de carrière, recommandations
de collaboration inter-laboratoire. On lit directement les CSV déjà générés — pas
de recalcul, ce module est un simple pont de lecture entre le pipeline et l'API.
"""

import math
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from text_utils import normalize_text
from db_service import resolve_researcher_name

DATA_DIR = Path(__file__).resolve().parent / "data" / "output"

_consortiums_df = None
_sujets_df = None
_strategy_df = None
_collab_df = None


def _sanitize(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Convertit les types numpy/NaN en types JSON-serialisables (int/float/None natifs)."""
    clean_records = []
    for record in records:
        clean = {}
        for key, value in record.items():
            if isinstance(value, float) and math.isnan(value):
                clean[key] = None
            elif isinstance(value, np.integer):
                clean[key] = int(value)
            elif isinstance(value, np.floating):
                clean[key] = float(value)
            else:
                clean[key] = value
        clean_records.append(clean)
    return clean_records


def _load_consortiums() -> pd.DataFrame:
    global _consortiums_df
    if _consortiums_df is None:
        _consortiums_df = pd.read_csv(DATA_DIR / "consortium_suggestions.csv")
    return _consortiums_df


def _load_sujets_porteurs() -> pd.DataFrame:
    global _sujets_df
    if _sujets_df is None:
        _sujets_df = pd.read_csv(DATA_DIR / "sujets_porteurs.csv")
    return _sujets_df


def _load_strategy() -> pd.DataFrame:
    global _strategy_df
    if _strategy_df is None:
        _strategy_df = pd.read_csv(DATA_DIR / "strategy_recommendations.csv")
    return _strategy_df


def _load_collaboration() -> pd.DataFrame:
    global _collab_df
    if _collab_df is None:
        _collab_df = pd.read_csv(DATA_DIR / "collaboration_recommendations.csv")
    return _collab_df


def get_sujets_porteurs(top_n: int = 10) -> List[Dict[str, Any]]:
    """Sujets en plus forte croissance de citations/publications (deja calcules par le pipeline)."""
    df = _load_sujets_porteurs().sort_values("croissance", ascending=False).head(top_n)
    return _sanitize(df.to_dict(orient="records"))


def get_consortiums(laboratoire: Optional[str] = None, terme: Optional[str] = None,
                     top_n: int = 10) -> List[Dict[str, Any]]:
    """Suggestions de consortiums multi-laboratoires, filtrables par labo et/ou terme partage."""
    df = _load_consortiums()
    if laboratoire:
        normalized_lab = normalize_text(laboratoire)
        df = df[df["laboratoires"].apply(lambda v: normalized_lab in normalize_text(v))]
    if terme:
        normalized_terme = normalize_text(terme)
        df = df[df["termes_partages"].apply(lambda v: normalized_terme in normalize_text(v))]
    df = df.sort_values("nb_laboratoires", ascending=False).head(top_n)
    return _sanitize(df.to_dict(orient="records"))


def get_strategy_for_researcher(name: str) -> Optional[Dict[str, Any]]:
    """Recommandation stratégique precalculee pour un chercheur (nom exact, partiel, ou approximatif)."""
    df = _load_strategy()
    name_upper = name.strip().upper()
    match = df[df["enseignant_chercheur"].str.upper() == name_upper]
    if match.empty:
        match = df[df["enseignant_chercheur"].str.contains(name, case=False, na=False)]
    if match.empty:
        canonical_name = resolve_researcher_name(name)
        if canonical_name:
            match = df[df["enseignant_chercheur"].str.upper() == canonical_name.upper()]
    if match.empty:
        return None
    return _sanitize(match.head(1).to_dict(orient="records"))[0]


def get_collaboration_recommendations_for_researcher(name: str, top_k: int = 5) -> List[Dict[str, Any]]:
    """
    Recommandations de collaboration INTER-LABORATOIRE precalculees (TF-IDF + graphe de
    co-auteurs reels), a distinguer de find_co_researchers() qui est calcule a la volee
    sur les competences et le h-index sans restriction de laboratoire.
    """
    df = _load_collaboration()
    name_upper = name.strip().upper()

    mask = (df["chercheur_1"].str.upper() == name_upper) | (df["chercheur_2"].str.upper() == name_upper)
    matches = df[mask]
    if matches.empty:
        mask = (df["chercheur_1"].str.contains(name, case=False, na=False) |
                df["chercheur_2"].str.contains(name, case=False, na=False))
        matches = df[mask]
    if matches.empty:
        canonical_name = resolve_researcher_name(name)
        if canonical_name:
            name_upper = canonical_name.upper()
            mask = (df["chercheur_1"].str.upper() == name_upper) | (df["chercheur_2"].str.upper() == name_upper)
            matches = df[mask]
    if matches.empty:
        return []

    matches = matches.sort_values("similarite_thematique", ascending=False).head(top_k)

    results = []
    for _, row in matches.iterrows():
        is_first = row["chercheur_1"].upper() == name_upper or name.upper() in row["chercheur_1"].upper()
        if is_first:
            partenaire, labo, equipe, h_index = row["chercheur_2"], row["laboratoire_2"], row["equipe_2"], row["h_index_2"]
        else:
            partenaire, labo, equipe, h_index = row["chercheur_1"], row["laboratoire_1"], row["equipe_1"], row["h_index_1"]

        results.append({
            "partenaire": partenaire,
            "laboratoire": labo,
            "equipe": equipe,
            "h_index": int(h_index),
            "similarite_thematique": float(row["similarite_thematique"]),
            "termes_communs": row["termes_communs"],
        })
    return results
