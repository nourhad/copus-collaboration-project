# Image partagee par les deux services (api + app dans docker-compose.yml) : meme
# code, memes dependances, seule la commande de lancement differe. Les donnees
# (scopus_data.db, data/) sont montees en volume plutot que copiees ici -- voir
# docker-compose.yml -- pour ne pas avoir a reconstruire l'image a chaque mise a
# jour des donnees.
FROM python:3.11-slim

WORKDIR /app

# Tolerance plus large aux connexions lentes/instables (evite des echecs de
# telechargement prematures sur les gros paquets comme torch).
ENV PIP_DEFAULT_TIMEOUT=180

COPY requirements.txt .

# torch CPU-only AVANT sentence-transformers : sans ca, pip installe par defaut
# la variante CUDA de torch (~2-3 Go de bibliotheques NVIDIA -- cudnn, nccl,
# cusparse... -- totalement inutiles ici, on ne fait tourner ni GPU ni CUDA).
# Une fois torch deja installe, sentence-transformers le detecte comme satisfait
# et ne retelecharge pas la variante CUDA.
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu

# Reste des dependances ML lourdes, separement du reste (fastapi/streamlit/etc.) :
# si un paquet arrive corrompu (hash mismatch, frequent sur reseau instable) dans
# la couche suivante, Docker reutilise le cache de celle-ci au lieu de tout
# retelecharger.
RUN pip install --no-cache-dir numpy pandas scikit-learn networkx rank_bm25 \
    sentence-transformers faiss-cpu
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Cache du modele d'embeddings (sentence-transformers telecharge les poids au
# premier lancement) : persiste dans le volume hf_cache pour eviter de re-telecharger
# a chaque redemarrage de conteneur.
ENV HF_HOME=/app/.cache/huggingface

EXPOSE 8000 8501

# Commande par defaut (service API) ; docker-compose.yml la remplace pour le
# service Streamlit.
CMD ["uvicorn", "api_app:app", "--host", "0.0.0.0", "--port", "8000"]
