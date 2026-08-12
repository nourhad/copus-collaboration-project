#!/usr/bin/env python
"""Génère et stocke les embeddings (titre + résumé) pour toutes les publications."""

import hashlib

from sentence_transformers import SentenceTransformer
from models import SessionLocal, Publication


def generate_publication_embeddings(batch_size: int = 32):
    print("Chargement du modèle de embedding...")
    model = SentenceTransformer('sentence-transformers/distiluse-base-multilingual-cased-v2')

    db = SessionLocal()
    try:
        publications = db.query(Publication).all()
        total = len(publications)
        print(f"Génération des embeddings pour {total} publications...")

        # Deduplication : quelques publications partagent parfois exactement le
        # même titre+résumé (doublons de collecte Scopus). On n'encode chaque
        # texte unique qu'une fois, puis on reutilise le vecteur pour les doublons.
        hash_to_text = {}
        hash_per_pub = []
        for pub in publications:
            text = f"{pub.title or ''} {pub.abstract or ''}".strip()
            h = hashlib.sha256(text.encode("utf-8")).hexdigest()
            hash_to_text[h] = text
            hash_per_pub.append(h)

        unique_hashes = list(hash_to_text.keys())
        unique_texts = [hash_to_text[h] for h in unique_hashes]
        n_duplicates = total - len(unique_texts)
        print(f"  {len(unique_texts)} texte(s) unique(s) a encoder "
              f"({n_duplicates} doublon(s) evite(s))")

        embeddings = model.encode(unique_texts, batch_size=batch_size, show_progress_bar=True)
        hash_to_embedding = dict(zip(unique_hashes, embeddings))

        for idx, (pub, h) in enumerate(zip(publications, hash_per_pub)):
            pub.set_embedding(hash_to_embedding[h])
            if (idx + 1) % 200 == 0:
                print(f"  {idx + 1}/{total} publications traitées...")

        db.commit()
        print(f"[OK] Embeddings générés et stockés pour {total} publications")

    except Exception as e:
        db.rollback()
        print(f"[ERROR] {e}")
    finally:
        db.close()


if __name__ == "__main__":
    generate_publication_embeddings()
