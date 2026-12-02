"""ui/page_import.py - Données : jeu nominal, import CSV / Excel / JSON, contrôle et correction."""
import streamlit as st

from core.data_loader import FIELD_TO_FILE, to_excel_bytes
from ui.components import load_nominal, read_uploads, validate_frames

TABLE_HELP = {
    "services_df": "Services hospitaliers (M3) : coûts, poids, demandes min/max, besoins IRM/Scanner par patient.",
    "equipements_df": "Équipements lourds (M3) : heures disponibles par mois.",
    "personnel_df": "Médecins & infirmiers (M1) : spécialité, plafond d'heures, coût, jours d'absence (« 5;6 »).",
    "blocs_df": "Salles BLOC et postes de GARDE (M1) : spécialité requise et effectif minimal de garde.",
    "interventions_df": "Interventions candidates (M1) : priorité 1-10, infirmiers requis, fenêtre de créneaux.",
    "produits_df": "Produits critiques (M2) : durée de vie, coûts fixes/unitaires/stockage, stock de sécurité.",
    "compatibilite_sang_df": "Compatibilité transfusionnelle donneur → receveur (M2) et pénalité de substitution.",
    "consommation_actes_df": "Consommation par acte chirurgical (Lien 3, β).",
    "consommation_services_df": "Consommation moyenne hors bloc par patient (Lien 3, δ).",
}


def render() -> None:
    st.header("📂 Données")
    st.caption("Aucune donnée métier n'est codée en dur : tout provient de ces fichiers, modifiables ici.")

    src = st.radio("Source", ["Jeu nominal fourni", "Importer mes fichiers (CSV / JSON / Excel)"], horizontal=True)
    if src.startswith("Jeu"):
        st.markdown("Centre hospitalier régional fictif : **4 services, 2 équipements lourds, 25 soignants, "
                    "4 blocs + 2 gardes, 60 interventions, 8 produits critiques** (sang & médicaments), horizon 4 semaines.")
        if st.button("📥 Charger le jeu nominal", type="primary"):
            if load_nominal() is not None:
                st.success("Jeu nominal chargé et validé ✅ - passez à « Scénarios ».")
    else:
        st.markdown("Déposez les fichiers nommés comme dans `data/nominal/` (ex. `services.csv`, "
                    "`parametres_globaux.json`) **ou** un classeur Excel avec un onglet par fichier.")
        files = st.file_uploader("Fichiers", type=["csv", "json", "xlsx", "xls"], accept_multiple_files=True,
                                 label_visibility="collapsed")
        if files and st.button("Lire et valider", type="primary"):
            read_uploads(files)
            if validate_frames(st.session_state["frames"]) is not None:
                st.success("Fichiers valides ✅")

    frames = st.session_state["frames"]
    if not frames:
        st.info("Aucune donnée chargée pour l'instant.")
        return

    for w in st.session_state.get("data_warnings", []):
        st.warning(w)

    st.subheader("Aperçu & correction")
    st.caption("Les tableaux sont éditables (ajout/suppression de lignes). Cliquez sur « Re-valider » pour appliquer.")
    tables = [k for k in FIELD_TO_FILE if k in frames]
    tabs = st.tabs(["⚙️ paramètres"] + [f"{FIELD_TO_FILE[k]} ({len(frames[k])})" for k in tables])
    with tabs[0]:
        st.json(frames.get("params", {}))
    for tab, key in zip(tabs[1:], tables):
        with tab:
            st.caption(TABLE_HELP.get(key, ""))
            frames[key] = st.data_editor(frames[key], num_rows="dynamic", key=f"ed_{key}", use_container_width=True)

    a, b = st.columns([1, 1])
    if a.button("✅ Re-valider les données modifiées"):
        if validate_frames(frames) is not None:
            st.success("Données valides. Les anciens résultats de scénarios ont été effacés.")
    data = st.session_state["hospital_data"]
    if data is not None:
        b.download_button("💾 Télécharger en Excel (modèle ré-importable)", to_excel_bytes(data),
                          file_name="donnees_hopital.xlsx",
                          mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
