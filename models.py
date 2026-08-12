from sqlalchemy import create_engine, Column, Integer, String, Float, Text, ForeignKey, Table
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship
import json
import numpy as np

DATABASE_URL = "sqlite:///./scopus_data.db"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

researcher_skills = Table(
    'researcher_skills',
    Base.metadata,
    Column('researcher_id', Integer, ForeignKey('researchers.id')),
    Column('skill_id', Integer, ForeignKey('skills.id'))
)


class Researcher(Base):
    __tablename__ = "researchers"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True)
    laboratoire = Column(String)
    equipe = Column(String)
    etablissement = Column(String)
    h_index = Column(Integer, nullable=True)
    n_publications = Column(Integer, nullable=True)
    embedding = Column(Text, nullable=True)  # Embeddings en JSON
    
    skills = relationship("Skill", secondary=researcher_skills, back_populates="researchers")
    
    def set_embedding(self, embedding_vector):
        """Sérialise et stocke un vecteur d'embedding."""
        if isinstance(embedding_vector, np.ndarray):
            embedding_vector = embedding_vector.tolist()
        self.embedding = json.dumps(embedding_vector)
    
    def get_embedding(self):
        """Récupère le vecteur d'embedding."""
        if self.embedding:
            return np.array(json.loads(self.embedding))
        return None

    def __repr__(self):
        return f"<Researcher {self.name}>"


class Skill(Base):
    __tablename__ = "skills"

    id = Column(Integer, primary_key=True, index=True)
    term = Column(String, unique=True, index=True)
    
    researchers = relationship("Researcher", secondary=researcher_skills, back_populates="skills")

    def __repr__(self):
        return f"<Skill {self.term}>"


class Publication(Base):
    __tablename__ = "publications"

    id = Column(Integer, primary_key=True, index=True)
    researcher_id = Column(Integer, ForeignKey("researchers.id"))
    scopus_id = Column(String, nullable=True, index=True)
    title = Column(String)
    abstract = Column(Text, nullable=True)
    cover_date = Column(String, nullable=True)
    citedby_count = Column(Integer, nullable=True)
    embedding = Column(Text, nullable=True)  # Embedding titre+resume en JSON

    researcher = relationship("Researcher", backref="publications")

    def set_embedding(self, embedding_vector):
        if isinstance(embedding_vector, np.ndarray):
            embedding_vector = embedding_vector.tolist()
        self.embedding = json.dumps(embedding_vector)

    def get_embedding(self):
        if self.embedding:
            return np.array(json.loads(self.embedding))
        return None

    def __repr__(self):
        return f"<Publication {self.title}>"


def init_db():
    Base.metadata.create_all(bind=engine)
