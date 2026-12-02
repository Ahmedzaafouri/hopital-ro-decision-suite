"""app.py - Point d'entrée de l'IHM. Lancer :  streamlit run app.py"""
import streamlit as st

st.set_page_config(page_title="RO-RT3 · Aide à la décision hospitalière", page_icon="🏥", layout="wide")

from ui import (  # noqa: E402  (set_page_config doit être le premier appel Streamlit)
    page_compare, page_dashboard, page_home, page_import, page_models, page_scenarios,
)
from ui.components import gurobi_available, init_state, inject_css  # noqa: E402

PAGES = {
    "🏠 Accueil": page_home.render,
    "📂 Données": page_import.render,
    "⚙️ Scénarios": page_scenarios.render,
    "📊 Tableau de bord": page_dashboard.render,
    "⚖️ Comparateur": page_compare.render,
    "📘 Modèles mathématiques": page_models.render,
}

init_state()
inject_css()
st.session_state.setdefault("page", "🏠 Accueil")
if "nav_target" in st.session_state:  # navigation programmée (boutons des pages)
    st.session_state["page"] = st.session_state.pop("nav_target")

with st.sidebar:
    st.markdown("## 🏥 Hôpital RO")
    st.caption("Suite d'aide à la décision · PL · PLNE · PLM")
    st.radio("Navigation", list(PAGES), key="page", label_visibility="collapsed")
    st.divider()
    has_gurobi = gurobi_available()
    st.toggle("Mode simulation rapide (mock)", value=not has_gurobi, key="use_mock", disabled=not has_gurobi,
              help="Heuristiques gloutonnes instantanées, sans solveur. Décochez pour les vrais modèles "
                   "Gurobi (repli automatique HiGHS si la licence Gurobi est restreinte).")
    data = st.session_state["hospital_data"]
    st.markdown(
        f"**Données :** {'✅ ' + st.session_state['data_source'] if data is not None else '⛔ non chargées'}  \n"
        f"**Scénarios calculés :** {len(st.session_state['scenarios'])}  \n"
        f"**Solveur :** {'Gurobi (+ repli HiGHS)' if has_gurobi else 'indisponible → mock'}"
    )

try:  # règle du cahier des charges : l'application ne plante jamais
    PAGES[st.session_state["page"]]()
except Exception as e:  # noqa: BLE001
    st.error(f"Une erreur inattendue est survenue : {e}")
    st.caption("Vos données et scénarios sont conservés ; changez de page ou réessayez.")
