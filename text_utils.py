"""Utilitaires de normalisation de texte partages par db_service.py et insights_service.py."""

import re
import unicodedata


def normalize_text(text: str) -> str:
    """
    Normalise un texte pour des comparaisons insensibles aux accents/apostrophes/casse.
    Utile pour matcher un nom de laboratoire/etablissement approximatif (ex: extrait par
    un LLM depuis une question en langage naturel) contre le nom canonique en base
    ("Systemes" doit matcher "Systèmes", "d Intelligence" doit matcher "d'Intelligence").
    """
    if not text:
        return ""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
