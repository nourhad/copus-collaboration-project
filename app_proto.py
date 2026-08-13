import os

import requests
import streamlit as st

from text_utils import normalize_text

# En local, l'API tourne sur la meme machine (127.0.0.1). En conteneur Docker, les
# deux services sont dans des conteneurs separes : API_BASE_URL doit alors pointer
# vers le nom du service Docker Compose (ex: "http://api:8000"), pas 127.0.0.1 qui
# ferait reference au conteneur Streamlit lui-meme.
API_BASE_URL = os.environ.get("API_BASE_URL", "http://127.0.0.1:8000")

CO_RESEARCHERS_URL = f"{API_BASE_URL}/co-researchers"
FILTERS_URL = f"{API_BASE_URL}/filters"
PUBLICATIONS_URL = f"{API_BASE_URL}/search-publications"
SUJETS_PORTEURS_URL = f"{API_BASE_URL}/sujets-porteurs"
CONSORTIUMS_URL = f"{API_BASE_URL}/consortiums"
STRATEGIE_URL = f"{API_BASE_URL}/strategie"
COLLAB_RECO_URL = f"{API_BASE_URL}/collaboration-recommendations"
AGENT_URL = f"{API_BASE_URL}/agent"

AGENT_LABELS = {
    "researcher_search": "Recherche de chercheurs",
    "publication_search": "Recherche de publications",
    "co_researcher": "Co-chercheurs",
    "consortium": "Suggestions de consortiums",
    "trends": "Sujets porteurs",
    "strategy": "Stratégie de carrière",
    "collaboration": "Collaboration inter-laboratoire",
    "researcher_profile": "Profil de chercheur",
}

EMPTY_AGENT_CONTEXT = {"researcher_name": None, "laboratoire": None, "etablissement": None}

st.set_page_config(page_title="Assistant Scopus", layout="wide", page_icon="🔬")
st.title("🔬 Assistant Scopus")
st.caption(
    "Posez une question en langage naturel : elle est automatiquement orientée vers le bon "
    "outil (recherche de chercheurs, co-chercheurs, consortiums, tendances, stratégie, "
    "collaboration inter-laboratoire...). Pas besoin de choisir la bonne section vous-même."
)

# --------------------------------------------------------------------------
# Etat de session
# --------------------------------------------------------------------------

if "agent_context" not in st.session_state:
    st.session_state.agent_context = dict(EMPTY_AGENT_CONTEXT)

if "agent_messages" not in st.session_state:
    st.session_state.agent_messages = []

if "available_filters" not in st.session_state:
    try:
        response = requests.get(FILTERS_URL, timeout=5)
        if response.status_code == 200:
            st.session_state.available_filters = response.json()
        else:
            st.session_state.available_filters = {"laboratoires": [], "etablissements": []}
    except Exception:
        st.session_state.available_filters = {"laboratoires": [], "etablissements": []}

# --------------------------------------------------------------------------
# Barre laterale : filtres optionnels, injectes comme contexte de conversation
# --------------------------------------------------------------------------

with st.sidebar:
    st.header("Filtres (optionnel)")
    st.caption("Pré-orientent l'assistant si votre question ne précise pas de laboratoire/établissement.")

    selected_lab = st.selectbox(
        "Laboratoire",
        ["Tous les laboratoires"] + st.session_state.available_filters["laboratoires"],
        key="lab_select"
    )

    selected_etab = st.selectbox(
        "Etablissement",
        ["Tous les établissements"] + st.session_state.available_filters["etablissements"],
        key="etab_select"
    )


def render_agent_data(agent_name, data):
    """Affichage adapte selon le type d'agent qui a repondu (la forme des donnees varie)."""
    if agent_name in ("researcher_search", "co_researcher"):
        score_key = "score" if agent_name == "researcher_search" else "compatibility_score"
        for idx, item in enumerate(data[:5], start=1):
            with st.container(border=True):
                col1, col2 = st.columns([3, 1])
                with col1:
                    st.markdown(f"**{idx}. {item['name']}**")
                    st.caption(f"Laboratoire: {item.get('laboratoire', 'N/A')} | Etablissement: {item.get('etablissement', 'N/A')}")
                    if item.get("skills"):
                        st.caption(f"Competences: {', '.join(item['skills'][:6])}")
                with col2:
                    st.metric("Score", f"{item.get(score_key, 0):.0%}")

    elif agent_name == "publication_search":
        for idx, pub in enumerate(data[:5], start=1):
            with st.container(border=True):
                st.markdown(f"**{idx}. {pub['title']}**")
                st.caption(f"Auteur: {pub.get('researcher_name', 'N/A')} | Laboratoire: {pub.get('laboratoire', 'N/A')}")
                st.metric("Pertinence", f"{pub.get('score', 0):.0%}")
                if pub.get("abstract"):
                    with st.expander("Voir le resume"):
                        st.write(pub["abstract"])

    elif agent_name == "consortium":
        for c in data:
            with st.container(border=True):
                st.markdown(f"**Consortium {c['consortium_id']}** — {c['nb_membres']} membres, {c['nb_laboratoires']} laboratoires")
                st.caption(f"Termes partages: {c['termes_partages']}")

    elif agent_name == "trends":
        for idx, s in enumerate(data[:10], start=1):
            with st.container(border=True):
                st.markdown(f"**{idx}. {s['terme']}** — croissance {s['croissance']:.1f}")

    elif agent_name == "strategy":
        with st.container(border=True):
            st.markdown(f"**{data['enseignant_chercheur']}** — {data['laboratoire']}")
            st.caption(f"H-index: {data['h_index']} | Citations: {data['citation_count']}")
            st.markdown(f"**Sujets porteurs alignes:** {data.get('sujets_porteurs_alignes_avec_profil') or 'Aucun'}")
            if data.get("partenaire_collaboration_suggere"):
                st.markdown(f"**Partenaire suggere:** {data['partenaire_collaboration_suggere']}")

    elif agent_name == "collaboration":
        for idx, p in enumerate(data, start=1):
            with st.container(border=True):
                st.markdown(f"**{idx}. {p['partenaire']}**")
                st.caption(f"Laboratoire: {p['laboratoire']} | Termes communs: {p['termes_communs']}")
                st.metric("Similarite thematique", f"{p['similarite_thematique']:.0%}")

    elif agent_name == "researcher_profile":
        with st.container(border=True):
            st.markdown(f"**{data['name']}**")
            st.caption(f"Laboratoire: {data.get('laboratoire', 'N/A')} | Equipe: {data.get('equipe', 'N/A')} | Etablissement: {data.get('etablissement', 'N/A')}")
            stats = []
            if data.get("h_index") is not None:
                stats.append(f"H-index: {data['h_index']}")
            if data.get("n_publications") is not None:
                stats.append(f"Publications: {data['n_publications']}")
            if stats:
                st.caption(" | ".join(stats))
            if data.get("skills"):
                st.caption(f"Competences: {', '.join(data['skills'][:10])}")
            if data.get("matched_from_query") and normalize_text(data["matched_from_query"]) != normalize_text(data["name"]):
                st.info(f"Correction automatique : '{data['matched_from_query']}' → {data['name']}")


def render_history_message(msg):
    agent_labels_used = msg.get("agent_labels_used")
    if agent_labels_used:
        st.caption(f"Orienté vers : {', '.join(agent_labels_used)}")
    sidebar_filters_applied = msg.get("sidebar_filters_applied")
    if sidebar_filters_applied:
        st.caption(f"⚠️ Filtre(s) de la barre latérale appliqué(s) : {sidebar_filters_applied}")
    st.markdown(msg["content"])
    steps = msg.get("steps") or []
    multi_step = len(steps) > 1
    for step in steps:
        if not step["success"]:
            st.warning(f"[{AGENT_LABELS.get(step['agent'], step['agent'])}] {step.get('error') or 'Aucun resultat.'}")
            continue
        if step["data"]:
            if multi_step:
                st.markdown(f"**{AGENT_LABELS.get(step['agent'], step['agent'])}**")
            render_agent_data(step["agent"], step["data"])


# --------------------------------------------------------------------------
# Onglets : l'assistant en langage naturel est la surface principale, les
# outils specifiques restent accessibles pour un usage direct/manuel.
# --------------------------------------------------------------------------

tab_assistant, tab_tools = st.tabs(["💬 Assistant", "🔧 Recherche manuelle avancée"])

with tab_assistant:
    active_context = {k: v for k, v in st.session_state.agent_context.items() if v}
    if active_context:
        col_ctx, col_reset = st.columns([4, 1])
        with col_ctx:
            st.caption(f"Contexte de conversation actif : {active_context}")
        with col_reset:
            if st.button("Réinitialiser", key="agent_context_reset"):
                st.session_state.agent_context = dict(EMPTY_AGENT_CONTEXT)
                st.session_state.agent_messages = []
                st.rerun()

    for msg in st.session_state.agent_messages:
        with st.chat_message(msg["role"]):
            if msg["role"] == "assistant":
                render_history_message(msg)
            else:
                st.markdown(msg["content"])

    prompt = st.chat_input(
        "Posez votre question (ex: 'chercheurs en corrosion', 'quelle stratégie pour X', 'ses co-chercheurs ?')..."
    )

    if prompt:
        st.session_state.agent_messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        # Les filtres de la barre laterale ne servent que de repli : si la
        # conversation a deja etabli un contexte plus precis, il est prioritaire.
        # On retient lesquels viennent de la sidebar (par opposition au contexte
        # de conversation) pour pouvoir le signaler clairement : un filtre labo/
        # etablissement laisse selectionne par erreur peut sinon faire disparaitre
        # silencieusement tous les resultats d'une question sans rapport.
        request_context = dict(st.session_state.agent_context)
        sidebar_filters_applied = {}
        if not request_context.get("laboratoire") and selected_lab != "Tous les laboratoires":
            request_context["laboratoire"] = selected_lab
            sidebar_filters_applied["laboratoire"] = selected_lab
        if not request_context.get("etablissement") and selected_etab != "Tous les établissements":
            request_context["etablissement"] = selected_etab
            sidebar_filters_applied["etablissement"] = selected_etab

        with st.chat_message("assistant"):
            payload = None
            with st.spinner("Analyse de la question..."):
                try:
                    response = requests.post(
                        AGENT_URL,
                        json={"question": prompt, "context": request_context},
                        timeout=45,
                    )
                    response.raise_for_status()
                    payload = response.json()
                except requests.exceptions.ConnectionError:
                    st.error("Erreur de connexion à l'API. Vérifiez que le serveur est en cours d'exécution.")
                except Exception as e:
                    st.error(f"Erreur: {str(e)}")

            if payload is not None:
                if payload.get("error"):
                    st.warning(payload["error"])
                    st.session_state.agent_messages.append({"role": "assistant", "content": payload["error"], "steps": []})
                else:
                    steps = payload.get("steps", [])
                    agent_labels_used = [AGENT_LABELS.get(s["agent"], s["agent"]) for s in steps]
                    if agent_labels_used:
                        st.caption(f"Orienté vers : {', '.join(agent_labels_used)}")
                    if sidebar_filters_applied:
                        st.caption(f"⚠️ Filtre(s) de la barre latérale appliqué(s) : {sidebar_filters_applied}")

                    if payload.get("context"):
                        st.session_state.agent_context = payload["context"]

                    answer_text = payload.get("answer") or ""
                    any_data_shown = False
                    multi_step = len(steps) > 1

                    if answer_text:
                        st.markdown(answer_text)

                    for step in steps:
                        if not step["success"]:
                            st.warning(f"[{AGENT_LABELS.get(step['agent'], step['agent'])}] {step.get('error') or 'Aucun resultat.'}")
                            continue
                        if step["data"]:
                            if multi_step:
                                st.markdown(f"**{AGENT_LABELS.get(step['agent'], step['agent'])}**")
                            render_agent_data(step["agent"], step["data"])
                            any_data_shown = True

                    if not any_data_shown and not answer_text:
                        answer_text = "Aucun résultat trouvé."
                        st.warning(answer_text)

                    st.session_state.agent_messages.append({
                        "role": "assistant",
                        "content": answer_text,
                        "steps": steps,
                        "agent_labels_used": agent_labels_used,
                        "sidebar_filters_applied": sidebar_filters_applied,
                    })

with tab_tools:
    st.caption("Accès direct à chaque outil, sans passer par l'assistant en langage naturel.")

    # Section Co-chercheurs
    st.divider()
    st.header("Trouver des Co-Chercheurs")

    co_researcher_input = st.text_input("Entrez le nom d'un chercheur pour trouver ses co-collaborateurs potentiels:")

    if co_researcher_input:
        try:
            response = requests.post(
                CO_RESEARCHERS_URL,
                json={"question": co_researcher_input},
                timeout=15
            )
            response.raise_for_status()
            payload = response.json()
            co_researchers = payload.get("co_researchers", [])

            if co_researchers:
                st.success(f"Co-collaborateurs potentiels pour {payload.get('researcher_name')}:")

                for idx, collab in enumerate(co_researchers[:5], start=1):
                    with st.container(border=True):
                        col1, col2 = st.columns([3, 1])
                        with col1:
                            st.markdown(f"**{idx}. {collab['name']}**")
                            st.caption(f"Laboratoire: {collab.get('laboratoire', 'N/A')}")
                            st.caption(f"Etablissement: {collab.get('etablissement', 'N/A')}")

                            stats = []
                            if collab.get('h_index'):
                                stats.append(f"H-index: {collab['h_index']}")
                            if collab.get('n_publications'):
                                stats.append(f"Publications: {collab['n_publications']}")
                            if stats:
                                st.caption(f"{' | '.join(stats)}")

                            if collab.get('skills'):
                                st.caption(f"Competences: {', '.join(collab.get('skills', [])[:6])}")

                            if collab.get('shared_skills'):
                                st.caption(f"Competences communes: {', '.join(collab.get('shared_skills', [])[:6])}")

                        with col2:
                            st.metric("Compatibilite", f"{collab['compatibility_score']:.0%}")
            else:
                st.warning(f"Aucun co-collaborateur trouve pour {co_researcher_input}")
        except Exception as e:
            st.error(f"Erreur lors de la recherche de co-collaborateurs: {str(e)}")

    # Section Recherche par publication
    st.divider()
    st.header("Rechercher dans les publications (titre + resume)")
    st.caption("Recherche semantique directement sur les 5700+ publications indexees, independamment du profil global du chercheur.")

    publication_query = st.text_input("Decrivez le sujet ou les travaux recherches:", key="publication_search_input")

    if publication_query:
        try:
            response = requests.post(
                PUBLICATIONS_URL,
                json={"question": publication_query},
                timeout=15
            )
            response.raise_for_status()
            payload = response.json()
            publications = payload.get("results", [])

            if publications:
                st.success(f"{len(publications)} publication(s) trouvee(s):")

                for idx, pub in enumerate(publications[:8], start=1):
                    with st.container(border=True):
                        st.markdown(f"**{idx}. {pub['title']}**")

                        meta_parts = []
                        if pub.get("researcher_name"):
                            meta_parts.append(f"Auteur: {pub['researcher_name']}")
                        if pub.get("laboratoire"):
                            meta_parts.append(f"Laboratoire: {pub['laboratoire']}")
                        if pub.get("cover_date"):
                            meta_parts.append(f"Date: {pub['cover_date']}")
                        if meta_parts:
                            st.caption(" | ".join(meta_parts))

                        if pub.get("abstract"):
                            with st.expander("Voir le resume"):
                                st.write(pub["abstract"])

                        col1, col2 = st.columns(2)
                        with col1:
                            st.metric("Pertinence", f"{pub['score']:.0%}")
                        with col2:
                            if pub.get("citedby_count") is not None:
                                st.metric("Citations", pub["citedby_count"])
            else:
                st.warning(f"Aucune publication trouvee pour: {publication_query}")
        except requests.exceptions.ConnectionError:
            st.error("Erreur de connexion a l'API. Verifiez que le serveur est en cours d'execution.")
        except Exception as e:
            st.error(f"Erreur lors de la recherche de publications: {str(e)}")

    # Section Sujets porteurs
    st.divider()
    st.header("Sujets porteurs")
    st.caption("Themes en plus forte croissance de citations/publications, precalcules par le pipeline d'analyse de tendances.")

    if st.button("Afficher les sujets porteurs"):
        try:
            response = requests.get(SUJETS_PORTEURS_URL, params={"top_n": 10}, timeout=15)
            response.raise_for_status()
            sujets = response.json().get("results", [])

            if sujets:
                for idx, s in enumerate(sujets, start=1):
                    with st.container(border=True):
                        col1, col2 = st.columns([3, 1])
                        with col1:
                            st.markdown(f"**{idx}. {s['terme']}**")
                            st.caption(f"Citations moyennes: {s.get('citations_moyennes', 'N/A')} | Publications: {s.get('n_pubs', 'N/A')}")
                        with col2:
                            st.metric("Croissance", f"{s['croissance']:.1f}")
            else:
                st.warning("Aucun sujet porteur disponible.")
        except requests.exceptions.ConnectionError:
            st.error("Erreur de connexion a l'API. Verifiez que le serveur est en cours d'execution.")
        except Exception as e:
            st.error(f"Erreur: {str(e)}")

    # Section Suggestions de consortiums
    st.divider()
    st.header("Suggestions de consortiums multi-laboratoires")
    st.caption("Clusters thematiques melangeant au moins 2 laboratoires, precalcules par scripts/consortium_suggestions.py.")

    col_lab, col_terme = st.columns(2)
    with col_lab:
        consortium_lab_filter = st.text_input("Filtrer par laboratoire (optionnel):", key="consortium_lab")
    with col_terme:
        consortium_terme_filter = st.text_input("Filtrer par terme partage (optionnel):", key="consortium_terme")

    if st.button("Chercher des consortiums"):
        try:
            params = {"top_n": 5}
            if consortium_lab_filter:
                params["laboratoire"] = consortium_lab_filter
            if consortium_terme_filter:
                params["terme"] = consortium_terme_filter

            response = requests.get(CONSORTIUMS_URL, params=params, timeout=15)
            response.raise_for_status()
            consortiums_list = response.json().get("results", [])

            if consortiums_list:
                for c in consortiums_list:
                    with st.container(border=True):
                        st.markdown(f"**Consortium {c['consortium_id']}** — {c['nb_membres']} membres, {c['nb_laboratoires']} laboratoires")
                        st.caption(f"Laboratoires: {c['laboratoires']}")
                        st.caption(f"Termes partages: {c['termes_partages']}")
                        st.caption(f"H-index moyen: {c.get('h_index_moyen', 'N/A')} | Densite de collaboration existante: {c.get('densite_collaboration_existante', 'N/A')}")
            else:
                st.warning("Aucun consortium trouve avec ces criteres.")
        except requests.exceptions.ConnectionError:
            st.error("Erreur de connexion a l'API. Verifiez que le serveur est en cours d'execution.")
        except Exception as e:
            st.error(f"Erreur: {str(e)}")

    # Section Strategie de carriere
    st.divider()
    st.header("Strategie de carriere")
    st.caption("Recommandation precalculee (positionnement, sujets porteurs alignes, partenaire suggere) par scripts/strategy_advisor.py.")

    strategie_input = st.text_input("Entrez le nom d'un chercheur:", key="strategie_input")

    if strategie_input:
        try:
            response = requests.get(f"{STRATEGIE_URL}/{strategie_input}", timeout=15)
            if response.status_code == 404:
                st.warning(f"Aucune recommandation trouvee pour {strategie_input}")
            else:
                response.raise_for_status()
                s = response.json()
                with st.container(border=True):
                    st.markdown(f"**{s['enseignant_chercheur']}** — {s['laboratoire']}")
                    st.caption(f"H-index: {s['h_index']} (percentile {s.get('percentile_h_index_recensement', 'N/A')}) | Citations: {s['citation_count']}")
                    st.markdown(f"**Sujets porteurs alignes avec le profil:** {s.get('sujets_porteurs_alignes_avec_profil') or 'Aucun'}")
                    if s.get("partenaire_collaboration_suggere"):
                        st.markdown(f"**Partenaire de collaboration suggere:** {s['partenaire_collaboration_suggere']} (similarite {s.get('similarite_partenaire', 0):.0%})")
                    else:
                        st.caption("Aucun partenaire de collaboration suggere disponible.")
        except requests.exceptions.ConnectionError:
            st.error("Erreur de connexion a l'API. Verifiez que le serveur est en cours d'execution.")
        except Exception as e:
            st.error(f"Erreur: {str(e)}")

    # Section Recommandations de collaboration inter-laboratoire
    st.divider()
    st.header("Recommandations de collaboration inter-laboratoire")
    st.caption("Recommandations precalculees (TF-IDF + graphe de co-auteurs reels), a distinguer de la section Co-Chercheurs ci-dessus qui est calculee a la volee.")

    collab_reco_input = st.text_input("Entrez le nom d'un chercheur:", key="collab_reco_input")

    if collab_reco_input:
        try:
            response = requests.get(f"{COLLAB_RECO_URL}/{collab_reco_input}", params={"top_k": 5}, timeout=15)
            if response.status_code == 404:
                st.warning(f"Aucune recommandation trouvee pour {collab_reco_input}")
            else:
                response.raise_for_status()
                payload = response.json()
                partners = payload.get("results", [])

                st.success(f"Partenaires inter-laboratoire suggeres pour {payload.get('researcher_name')}:")
                for idx, p in enumerate(partners, start=1):
                    with st.container(border=True):
                        col1, col2 = st.columns([3, 1])
                        with col1:
                            st.markdown(f"**{idx}. {p['partenaire']}**")
                            st.caption(f"Laboratoire: {p['laboratoire']} | Equipe: {p.get('equipe', 'N/A')}")
                            st.caption(f"H-index: {p['h_index']}")
                            st.caption(f"Termes communs: {p['termes_communs']}")
                        with col2:
                            st.metric("Similarite thematique", f"{p['similarite_thematique']:.0%}")
        except requests.exceptions.ConnectionError:
            st.error("Erreur de connexion a l'API. Verifiez que le serveur est en cours d'execution.")
        except Exception as e:
            st.error(f"Erreur: {str(e)}")
