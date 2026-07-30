"""
Construit un profil d'expertise (vecteur TF-IDF) par chercheur, a partir du
texte agrege de ses publications (titre + resume + mots-cles).

Sortie:
  - profiles_matrix.npz   : matrice TF-IDF (scipy sparse) + liste ordonnee des noms
  - researcher_profiles.json : pour chaque chercheur, meta + top termes representatifs
"""

import json
from pathlib import Path

import numpy as np
import scipy.sparse as sp
from sklearn.feature_extraction.text import TfidfVectorizer

FRENCH_STOPWORDS = {
    "le", "la", "les", "de", "des", "du", "un", "une", "et", "en", "dans", "sur",
    "pour", "par", "au", "aux", "ce", "ces", "cette", "son", "sa", "ses", "leur",
    "leurs", "nous", "vous", "ils", "elles", "est", "sont", "avec", "sans", "plus",
    "que", "qui", "dont", "ou", "mais", "donc", "or", "ni", "car", "se", "ne", "pas",
}
ENGLISH_STOPWORDS_EXTRA = {
    "study", "results", "using", "based", "paper", "approach", "method", "methods",
    "analysis", "case", "used", "proposed", "novel", "also", "however", "propose",
}


DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "output"


def load_dataset():
    rows = json.loads((DATA_DIR / "dataset_scopus_final.json").read_text(encoding="utf-8"))
    return rows


def build_text(rec) -> str:
    parts = []
    if rec.get("title"):
        parts.append(str(rec["title"]))
    if rec.get("abstract"):
        parts.append(str(rec["abstract"]))
    if rec.get("authkeywords"):
        parts.append(str(rec["authkeywords"]).replace("|", " "))
    return " ".join(parts)


def main():
    rows = load_dataset()

    by_researcher = {}
    for r in rows:
        name = r["enseignant_chercheur"]
        by_researcher.setdefault(name, {
            "laboratoire": r.get("laboratoire"),
            "equipe": r.get("equipe"),
            "etablissement": r.get("etablissement"),
            "author_id": r.get("author_id"),
            "h_index": r.get("h_index"),
            "texts": [],
        })
        text = build_text(r)
        if text.strip():
            by_researcher[name]["texts"].append(text)

    names = sorted(by_researcher.keys())
    corpus = [" ".join(by_researcher[n]["texts"]) for n in names]
    n_pubs_with_text = [len(by_researcher[n]["texts"]) for n in names]

    stop_words = list(TfidfVectorizerStopwords())
    vectorizer = TfidfVectorizer(
        max_df=0.6,
        min_df=2,
        stop_words=stop_words,
        ngram_range=(1, 2),
        max_features=20000,
    )
    matrix = vectorizer.fit_transform(corpus)
    feature_names = np.array(vectorizer.get_feature_names_out())

    sp.save_npz(DATA_DIR / "profiles_matrix.npz", matrix)
    (DATA_DIR / "profiles_names.json").write_text(json.dumps(names, ensure_ascii=False), encoding="utf-8")

    profiles = {}
    for i, name in enumerate(names):
        row = matrix.getrow(i).toarray().ravel()
        top_idx = row.argsort()[::-1][:15]
        top_terms = [feature_names[j] for j in top_idx if row[j] > 0]
        meta = by_researcher[name]
        profiles[name] = {
            "laboratoire": meta["laboratoire"],
            "equipe": meta["equipe"],
            "etablissement": meta["etablissement"],
            "h_index": meta["h_index"],
            "n_publications_avec_texte": n_pubs_with_text[i],
            "top_termes": top_terms,
        }

    (DATA_DIR / "researcher_profiles.json").write_text(
        json.dumps(profiles, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    n_empty = sum(1 for c in n_pubs_with_text if c == 0)
    print(f"{len(names)} chercheurs profiles, matrice {matrix.shape}, "
          f"{n_empty} chercheurs sans texte exploitable (a exclure des recommandations)")
    print("Fichiers ecrits: profiles_matrix.npz, profiles_names.json, researcher_profiles.json")


def TfidfVectorizerStopwords():
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
    return set(ENGLISH_STOP_WORDS) | FRENCH_STOPWORDS | ENGLISH_STOPWORDS_EXTRA


if __name__ == "__main__":
    main()
