import json
from pathlib import Path
from models import init_db, SessionLocal, Researcher, Skill, Publication, Base, engine

DATA_PATH = Path("data/output/researcher_profiles.json")
PUBLICATIONS_PATH = Path("data/output/dataset_scopus_final.json")


def migrate_data():
    print("Initialisation de la base de données...")
    # Supprimer toutes les tables existantes
    from models import Base, engine
    Base.metadata.drop_all(bind=engine)
    # Recréer toutes les tables
    init_db()
    
    print("Chargement des données JSON...")
    with DATA_PATH.open("r", encoding="utf-8") as f:
        profiles = json.load(f)
    
    db = SessionLocal()
    
    try:
        for researcher_name, profile_data in profiles.items():
            print(f"Migration de {researcher_name}...")
            
            researcher = Researcher(
                name=researcher_name,
                laboratoire=profile_data.get("laboratoire", ""),
                equipe=profile_data.get("equipe", ""),
                etablissement=profile_data.get("etablissement", ""),
                h_index=int(profile_data.get("h_index", 0)) if profile_data.get("h_index") else None,
                n_publications=profile_data.get("n_publications_avec_texte", 0),
            )
            
            db.add(researcher)
            db.flush()
            
            for term in profile_data.get("top_termes", []):
                skill = db.query(Skill).filter_by(term=term).first()
                if not skill:
                    skill = Skill(term=term)
                    db.add(skill)
                    db.flush()
                
                researcher.skills.append(skill)
        
        db.commit()
        print(f"[OK] Migration terminée : {len(profiles)} chercheurs insérés")

        print("Chargement des publications (titre + résumé)...")
        with PUBLICATIONS_PATH.open("r", encoding="utf-8") as f:
            pubs = json.load(f)

        researchers_by_name = {r.name: r for r in db.query(Researcher).all()}
        inserted = 0
        for pub in pubs:
            researcher = researchers_by_name.get(pub.get("enseignant_chercheur"))
            if not researcher or not pub.get("title"):
                continue
            db.add(Publication(
                researcher_id=researcher.id,
                scopus_id=pub.get("scopus_id"),
                title=pub.get("title"),
                abstract=pub.get("abstract"),
                cover_date=pub.get("cover_date"),
                citedby_count=pub.get("citedby_count"),
            ))
            inserted += 1

        db.commit()
        print(f"[OK] {inserted} publications insérées")

    except Exception as e:
        db.rollback()
        print(f"[ERROR] Erreur lors de la migration : {e}")

    finally:
        db.close()


if __name__ == "__main__":
    migrate_data()
