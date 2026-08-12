#!/usr/bin/env python
"""
Lance l'API (FastAPI/uvicorn) et l'interface (Streamlit) ensemble, attend qu'elles
soient prêtes, puis ouvre le navigateur. Ctrl+C arrête proprement les deux services.

Usage:
  python run_app.py
"""

import os
import subprocess
import sys
import time
import webbrowser

import requests

API_HOST = "127.0.0.1"
API_PORT = 8000
API_HEALTH_URL = f"http://{API_HOST}:{API_PORT}/health"
STREAMLIT_URL = "http://localhost:8501"
READY_TIMEOUT_SECONDS = 120
POLL_INTERVAL_SECONDS = 2

# Sortie non bufferisee : sans ca, les logs du sous-processus peuvent ne jamais
# apparaitre tant que le processus tourne (bufferisation complete hors terminal).
_CHILD_ENV = {**os.environ, "PYTHONUNBUFFERED": "1"}


def wait_until_ready(url: str, timeout: int, label: str) -> bool:
    print(f"En attente que {label} soit pret ({url})...")
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if requests.get(url, timeout=3).status_code == 200:
                print(f"  {label} est pret.")
                return True
        except requests.exceptions.RequestException:
            pass
        time.sleep(POLL_INTERVAL_SECONDS)
    print(f"  [ERREUR] {label} n'a pas repondu apres {timeout}s.")
    return False


def main():
    api_process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "api_app:app", "--host", API_HOST, "--port", str(API_PORT)],
        env=_CHILD_ENV,
    )

    try:
        if not wait_until_ready(API_HEALTH_URL, READY_TIMEOUT_SECONDS, "l'API"):
            print("Abandon : l'API n'a pas demarre correctement. Verifiez les logs ci-dessus.")
            return

        streamlit_process = subprocess.Popen(
            [sys.executable, "-m", "streamlit", "run", "app_proto.py", "--server.headless", "true"],
            env=_CHILD_ENV,
        )

        try:
            if wait_until_ready(STREAMLIT_URL, READY_TIMEOUT_SECONDS, "Streamlit"):
                webbrowser.open(STREAMLIT_URL)

            print("\nLes deux services tournent. Appuyez sur Ctrl+C pour tout arreter.\n")
            streamlit_process.wait()
        finally:
            if streamlit_process.poll() is None:
                streamlit_process.terminate()
    except KeyboardInterrupt:
        print("\nArret demande par l'utilisateur...")
    finally:
        if api_process.poll() is None:
            api_process.terminate()
        print("Services arretes.")


if __name__ == "__main__":
    main()
