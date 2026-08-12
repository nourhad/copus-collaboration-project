#!/usr/bin/env python
"""Génère et stocke les embeddings pour tous les chercheurs."""

import hashlib

from sentence_transformers import SentenceTransformer
from models import SessionLocal, Researcher


def _build_text(researcher: Researcher) -> str:
    skills_text = " ".join([s.term for s in researcher.skills[:20]])

    # Texte structuré: nom + institution + domaine + compétences
    profile_parts = [
        researcher.name,
        researcher.laboratoire or "",
        researcher.equipe or "",
        researcher.etablissement or "",
        skills_text,
    ]
    profile_text = " ".join([p for p in profile_parts if p])

    # Répéter le nom et les compétences pour plus de poids
    return f"{researcher.name} {researcher.name} {skills_text} {profile_text}"


def generate_embeddings(batch_size: int = 32):
    """Génère les embeddings pour tous les chercheurs, par lots et sans recalculer
    deux fois le même texte de profil (déduplication par hash de contenu)."""

    print("Chargement du modèle de embedding...")
    model = SentenceTransformer('sentence-transformers/distiluse-base-multilingual-cased-v2')

    db = SessionLocal()
    try:
        researchers = db.query(Researcher).all()
        total = len(researchers)
        print(f"Génération des embeddings pour {total} chercheurs...")

        # Deduplication : des chercheurs sans compétences dans le même labo/etablissement
        # produisent exactement le même texte de profil. On n'encode chaque texte
        # unique qu'une fois, puis on reutilise le vecteur pour tous les doublons.
        hash_to_text = {}
        hash_per_researcher = []
        for researcher in researchers:
            text = _build_text(researcher)
            h = hashlib.sha256(text.encode("utf-8")).hexdigest()
            hash_to_text[h] = text
            hash_per_researcher.append(h)

        unique_hashes = list(hash_to_text.keys())
        unique_texts = [hash_to_text[h] for h in unique_hashes]
        n_duplicates = total - len(unique_texts)
        print(f"  {len(unique_texts)} texte(s) unique(s) a encoder "
              f"({n_duplicates} doublon(s) de profil evite(s))")

        embeddings = model.encode(unique_texts, batch_size=batch_size, show_progress_bar=True)
        hash_to_embedding = dict(zip(unique_hashes, embeddings))

        for idx, (researcher, h) in enumerate(zip(researchers, hash_per_researcher)):
            researcher.set_embedding(hash_to_embedding[h])
            if (idx + 1) % 50 == 0:
                print(f"  OK {idx + 1}/{total} chercheurs traités...")

        # Commite les changements
        db.commit()
        print(f"\nOK - Embeddings generes et stockes pour {total} chercheurs")

    except Exception as e:
        db.rollback()
        print(f"ERREUR: {e}")
    finally:
        db.close()


if __name__ == "__main__":
    generate_embeddings()
