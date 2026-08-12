"""
Client LLM bas niveau, partagé par rag_service.py (génération de réponses) et
orchestrator.py (classification d'intention). Appel direct à l'API OpenRouter
(format compatible OpenAI chat completions) via requests, sans dépendance SDK.

Si OPENROUTER_API_KEY n'est pas définie, call_llm renvoie None — chaque appelant
doit alors se rabattre sur un comportement degrade (affichage brut, routage par
regles, etc.) plutôt que de planter.

Gestion des limites de débit (429) : on relit le délai d'attente indiqué par
OpenRouter (en-tête Retry-After). Ce module sert un chat interactif synchrone :
si l'attente demandée dépasse RETRY_WAIT_BUDGET, on abandonne immédiatement
plutôt que de bloquer la requête HTTP de l'utilisateur pendant plusieurs
dizaines de secondes. Les erreurs non transitoires (401 clé invalide, 403,
etc.) ne sont jamais reessayées.
"""

import json
import os
import sys
import time
from typing import Dict, List, Optional

import requests

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "openai/gpt-oss-20b:free"

REQUEST_TIMEOUT_SECONDS = 25
MAX_RETRIES = 1
RETRY_WAIT_BUDGET = 3  # au-dela de ce delai d'attente demande, on abandonne plutot que d'attendre
DEFAULT_WAIT_SECONDS = 2


def _extract_retry_delay(resp: requests.Response) -> Optional[float]:
    """
    Determine combien de temps OpenRouter demande d'attendre avant de reessayer.
    Retourne None si l'information n'est pas presente (l'appelant utilise alors
    une valeur par defaut courte).
    """
    retry_after = resp.headers.get("Retry-After")
    if retry_after:
        try:
            return float(retry_after)
        except ValueError:
            pass
    return None


def _log(message: str) -> None:
    print(f"[llm_client] {message}", file=sys.stderr)


def call_llm(messages: List[Dict[str, str]], max_tokens: int = 800) -> Optional[str]:
    """
    Envoie une conversation (format OpenAI messages) au modele configure et
    retourne le texte genere, ou None si la cle n'est pas definie ou si l'appel
    echoue definitivement.
    """
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        return None

    model = os.environ.get("OPENROUTER_MODEL", DEFAULT_MODEL)
    payload = {"model": model, "messages": messages, "max_tokens": max_tokens}

    for attempt in range(MAX_RETRIES + 1):
        try:
            resp = requests.post(
                OPENROUTER_URL,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "content-type": "application/json",
                },
                json=payload,
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
        except requests.exceptions.RequestException as e:
            _log(f"erreur reseau ({e}), abandon")
            return None

        if resp.status_code == 200:
            try:
                return resp.json()["choices"][0]["message"]["content"].strip()
            except (KeyError, IndexError, json.JSONDecodeError):
                _log("reponse 200 mais format inattendu, abandon")
                return None

        if resp.status_code == 429:
            requested_wait = _extract_retry_delay(resp)
            wait = requested_wait if requested_wait is not None else DEFAULT_WAIT_SECONDS

            if wait > RETRY_WAIT_BUDGET:
                _log(f"limite de debit atteinte (429), delai demande ({wait:.0f}s) trop long "
                     f"pour un chat interactif, abandon immediat")
                return None

            if attempt < MAX_RETRIES:
                _log(f"limite de debit atteinte (429), nouvelle tentative dans {wait:.0f}s "
                     f"({attempt + 1}/{MAX_RETRIES})")
                time.sleep(wait)
                continue
            _log("limite de debit atteinte (429), nombre max de tentatives depasse, abandon")
            return None

        # Erreur non transitoire (401 cle invalide, 403 acces refuse, 404, 500, ...) : pas de retry
        try:
            reason = resp.json().get("error", {}).get("message", resp.text[:200])
        except (json.JSONDecodeError, ValueError):
            reason = resp.text[:200]
        _log(f"erreur non recuperable (status={resp.status_code}): {reason}")
        return None

    return None
