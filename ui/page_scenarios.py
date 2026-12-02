"""ui/page_scenarios.py - Page 2 : paramétrage et lancement des scénarios (Membre 5)."""
import streamlit as st

from ui.components import build_config, get_pipeline, list_presets

MAX_SCENARIOS = 5  # S1 à S5 doivent tous être comparables (checklist section 11)


def render():
    st.header("2. Scénarios")
    data = st.session_state["hospital_data"]
    if data is None:
        st.warning("Validez d'abord les données (page « Import & Données »).")
        return

    presets = list_presets()  # S1..S5 de M7 (data/scenarios/*.json)
    choice = st.selectbox("Point de départ", ["(valeurs neutres)"] + list(presets))
    base = presets.get(choice, {})
    k = choice  # la clé des widgets contient le preset : changer de preset les réinitialise

    name = st.text_input("Nom du scénario", value=base.get("nom_scenario", "Mon scénario"),
                         key=f"{k}_nom")
    c1, c2 = st.columns(2)
    with c1:
        f_budget = st.slider("Facteur budget", 0.5, 1.5, float(base.get("facteur_budget", 1.0)),
                             0.05, key=f"{k}_bud")
        f_liv = st.slider("Facteur coût de livraison", 0.5, 3.0,
                          float(base.get("facteur_cout_livraison", 1.0)), 0.1, key=f"{k}_liv")
        absent = st.slider("Absentéisme supplémentaire", 0.0, 0.6,
                           float(base.get("taux_absenteisme_extra", 0.0)), 0.05, key=f"{k}_abs")
    with c2:
        feedback = st.checkbox("Ré-optimisation automatique sous contrainte de stock "
                               "(boucle de rétroaction)",
                               value=bool(base.get("activer_boucle_feedback", False)),
                               key=f"{k}_fb")
        tl = st.number_input("Limite de temps Gurobi (s)", 5, 300,
                             int(base.get("time_limit_sec", 30)), key=f"{k}_tl")
        gap = st.number_input("Gap MIP", 0.001, 0.10, float(base.get("mip_gap", 0.01)),
                              0.001, format="%.3f", key=f"{k}_gap")

    # Curseurs GÉNÉRÉS depuis les données : aucun identifiant codé en dur.
    st.subheader("Demande par service")
    base_dem = base.get("facteur_demande_services", {})
    cols = st.columns(4)
    dem = {}
    for i, sid in enumerate(data.services_df["service_id"]):
        with cols[i % 4]:
            dem[sid] = st.slider(str(sid), 0.5, 2.0, float(base_dem.get(sid, 1.0)), 0.05,
                                 key=f"{k}_dem_{sid}")

    st.subheader("Disponibilité des équipements lourds")
    base_eq = base.get("facteur_dispo_equipements", {})
    cols = st.columns(4)
    eq = {}
    for i, eid in enumerate(data.equipements_df["equip_id"]):
        with cols[i % 4]:
            eq[eid] = st.slider(str(eid), 0.0, 1.5, float(base_eq.get(eid, 1.0)), 0.05,
                                key=f"{k}_eq_{eid}")

    if st.button("🚀 Lancer l'optimisation", type="primary"):
        scenarios = st.session_state["scenarios"]
        if name not in scenarios and len(scenarios) >= MAX_SCENARIOS:
            st.error(f"{MAX_SCENARIOS} scénarios maximum : supprimez-en un ci-dessous.")
        else:
            run = get_pipeline()
            if run is None:
                st.error("core/pipeline.py (Membre 1) n'est pas encore disponible.")
            else:
                cfg = build_config({
                    "nom_scenario": name, "facteur_budget": f_budget,
                    "facteur_demande_services": dem, "facteur_dispo_equipements": eq,
                    "facteur_cout_livraison": f_liv, "taux_absenteisme_extra": absent,
                    "activer_boucle_feedback": feedback, "time_limit_sec": int(tl),
                    "mip_gap": float(gap)})
                try:
                    with st.spinner("Optimisation M3 → M1 → M2 en cours..."):
                        scenarios[name] = run(data, cfg,
                                              use_mock=st.session_state.get("use_mock", True))
                    st.success(f"« {name} » calculé. Voir « Tableau de bord ».")
                except Exception as e:
                    st.error(f"Le pipeline a échoué : {e}")

    if st.session_state["scenarios"]:
        st.subheader("Scénarios calculés")
        for sname in list(st.session_state["scenarios"]):
            a, b = st.columns([4, 1])
            a.write(f"• {sname}")
            if b.button("Supprimer", key=f"del_{sname}"):
                del st.session_state["scenarios"][sname]
                st.rerun()
