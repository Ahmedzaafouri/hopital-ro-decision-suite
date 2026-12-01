"""app.py - Point d'entrée Streamlit (Membre 5). Lancer : streamlit run app.py"""
import streamlit as st

from ui import page_dashboard, page_import, page_scenarios

st.set_page_config(page_title="RO-RT3 - Aide à la décision hospitalière",
                   page_icon="🏥", layout="wide")

# Thème bleu/blanc hospitalier : le plus propre est .streamlit/config.toml
#   [theme] primaryColor="#1565C0"  backgroundColor="#FFFFFF"
#           secondaryBackgroundColor="#E3F2FD"  textColor="#0D2B4E"

PAGES = {
    "1. Import & Données": page_import.render,
    "2. Scénarios": page_scenarios.render,
    "3. Tableau de bord": page_dashboard.render,
}

# Clés partagées entre les pages (convention à ne pas changer) :
#   frames        : dict de DataFrames éditables (+ "params")
#   hospital_data : objet HospitalData validé
#   scenarios     : {nom: PipelineResult} (2 à 4 scénarios comparables)
#   use_mock      : bool, case « Mode Simulation Rapide »
for key, default in (("frames", {}), ("hospital_data", None), ("scenarios", {})):
    st.session_state.setdefault(key, default)

st.sidebar.title("🏥 RO-RT3")
page = st.sidebar.radio("Navigation", list(PAGES))
st.sidebar.checkbox("Mode Simulation Rapide (Mock)", value=True, key="use_mock",
                    help="Utilise les résultats simulés de M1 (models/mocks.py) "
                         "sans lancer Gurobi. À décocher pour les vrais solveurs.")
st.sidebar.caption("Données : " + ("✅ validées" if st.session_state["hospital_data"]
                                   else "⛔ non chargées"))
st.sidebar.caption(f"Scénarios calculés : {len(st.session_state['scenarios'])}/5")

try:  # règle d'or du cahier des charges : l'application ne plante jamais
    PAGES[page]()
except Exception as e:
    st.error(f"Une erreur est survenue : {e}")
    st.caption("Vos données et scénarios sont conservés ; changez de page ou réessayez.")