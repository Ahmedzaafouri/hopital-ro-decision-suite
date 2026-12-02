"""ui/page_import.py - Page 1 : Import & Données (Membre 5)."""
import streamlit as st

from ui.components import (build_hospital_data, frames_from_nominal,
                           frames_from_uploads)


def render():
    st.header("1. Import & Données")
    st.write("Chargez le jeu nominal ou vos propres fichiers (CSV, JSON, ou un "
             "classeur Excel multi-onglets), vérifiez-les, puis validez.")

    source = st.radio("Source des données",
                      ["Jeu nominal (data/nominal)", "Importer mes fichiers"],
                      horizontal=True)

    if source.startswith("Jeu"):
        if st.button("Charger le jeu nominal"):
            frames = frames_from_nominal()
            if frames:
                st.session_state["frames"] = frames
                st.session_state["hospital_data"] = None
            else:
                st.error("data/nominal/ est vide ou introuvable "
                         "(jeu de données fourni par le Membre 6).")
    else:
        files = st.file_uploader(
            "Fichiers (noms attendus : services.csv, equipements.csv, personnel.csv, "
            "blocs_et_gardes.csv, interventions.csv, produits_critiques.csv, "
            "compatibilite_sang.csv, consommation_actes.csv, parametres_globaux.json)",
            type=["csv", "json", "xlsx", "xls"], accept_multiple_files=True)
        if files and st.button("Lire les fichiers"):
            try:
                st.session_state["frames"] = frames_from_uploads(files)
                st.session_state["hospital_data"] = None
            except Exception as e:
                st.error(f"Lecture impossible : {e}")

    frames = st.session_state["frames"]
    if not frames:
        st.info("Aucune donnée chargée pour l'instant.")
        return

    st.subheader("Aperçu et correction")
    st.caption("Les tableaux sont éditables ; vos corrections sont prises en compte "
               "à la validation.")
    tables = [k for k in frames if k != "params"]
    tabs = st.tabs(["params"] + tables)
    with tabs[0]:
        st.json(frames.get("params", {}))
    for tab, key in zip(tabs[1:], tables):
        with tab:
            frames[key] = st.data_editor(frames[key], num_rows="dynamic", key=f"ed_{key}")

    if st.button("✅ Valider les données", type="primary"):
        try:
            st.session_state["hospital_data"] = build_hospital_data(frames)
            st.session_state["scenarios"] = {}  # anciens résultats devenus obsolètes
            st.success("Données valides. Passez à la page « Scénarios ».")
        except Exception as e:
            st.session_state["hospital_data"] = None
            st.error(f"Validation échouée : {e}")
