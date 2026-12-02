"""ui/page_scenarios.py - Paramétrage et lancement des scénarios (presets S1..S5 ou curseurs)."""
import streamlit as st

from ui.components import build_config, list_presets, run_scenario

DESCRIPTIONS = {
    "S1": "Référence équilibrée : tous les facteurs à 1.",
    "S2": "Afflux épidémique : Urgences +40 %, Chirurgie +25 %. Saturation imagerie / budget.",
    "S3": "Panne d'IRM pendant 2 semaines : capacité IRM -50 %. Effet en cascade sur Cardiologie.",
    "S4": "Budget -15 % et coûts de livraison +50 % : rationnement des commandes, boucle de rétroaction.",
    "S5": "Grève : 25 % de jours d'absence supplémentaires (tirage reproductible, seed 42).",
}


def _go_dashboard() -> None:
    st.session_state["nav_target"] = "📊 Tableau de bord"
    st.rerun()


def render() -> None:
    st.header("⚙️ Scénarios")
    data = st.session_state["hospital_data"]
    if data is None:
        st.warning("Chargez et validez d'abord les données (page « 📂 Données »).")
        return
    use_mock = st.session_state["use_mock"]
    st.caption(f"Mode de calcul : **{'simulation rapide (mock)' if use_mock else 'solveurs réels (Gurobi / HiGHS)'}** "
               "- modifiable dans la barre latérale.")

    presets = list_presets()

    # ---- Lot des 5 scénarios officiels
    with st.container(border=True):
        st.markdown("#### 🧪 Les 5 scénarios officiels du cahier des charges")
        cols = st.columns(len(presets) or 1)
        for col, (name, cfg) in zip(cols, presets.items()):
            col.markdown(f"**{name.split(' - ')[0]}** · {name.split(' - ', 1)[-1]}")
            col.caption(DESCRIPTIONS.get(name.split(" - ")[0], ""))
        est = "≈ 1 s" if use_mock else "≈ 30 s par scénario avec la licence Gurobi restreinte (quelques s avec licence académique)"
        if st.button(f"▶️ Calculer les {len(presets)} scénarios ({est})", type="primary"):
            ok = 0
            for cfg in presets.values():
                if run_scenario(data, build_config(cfg), use_mock) is not None:
                    ok += 1
            st.success(f"{ok}/{len(presets)} scénarios calculés.")
            if ok:
                st.session_state["nav_target"] = "⚖️ Comparateur"
                st.rerun()

    # ---- Scénario personnalisé
    st.markdown("#### 🎛️ Scénario personnalisé")
    choice = st.selectbox("Point de départ", ["(valeurs neutres)"] + list(presets))
    base = presets.get(choice, {})
    k = choice  # la clé des widgets dépend du preset : en changer réinitialise les curseurs

    name = st.text_input("Nom du scénario", value=base.get("nom_scenario", "Mon scénario"), key=f"{k}_nom")
    c1, c2, c3 = st.columns(3)
    with c1:
        f_budget = st.slider("💰 Budget global (×)", 0.5, 1.5, float(base.get("facteur_budget", 1.0)), 0.05,
                             key=f"{k}_bud", help="0.85 = budget réduit de 15 %")
        f_liv = st.slider("🚚 Coût fixe de livraison (×)", 0.5, 3.0, float(base.get("facteur_cout_livraison", 1.0)),
                          0.1, key=f"{k}_liv")
    with c2:
        absent = st.slider("👥 Absentéisme supplémentaire", 0.0, 0.6, float(base.get("taux_absenteisme_extra", 0.0)),
                           0.05, key=f"{k}_abs", help="Part des jours où chaque soignant est absent (grève, maladie)")
        feedback = st.toggle("🔁 Boucle de rétroaction (reporter les chirurgies si rupture)",
                             value=bool(base.get("activer_boucle_feedback", False)), key=f"{k}_fb")
    with c3:
        tl = st.number_input("⏱️ Limite de temps solveur (s)", 5, 600, int(base.get("time_limit_sec", 30)), key=f"{k}_tl")
        gap = st.number_input("Gap MIP toléré", 0.0, 0.2, float(base.get("mip_gap", 0.01)), 0.005, format="%.3f",
                              key=f"{k}_gap")

    # Curseurs générés depuis les données (aucun identifiant codé en dur)
    st.markdown("**📈 Demande par service (×)**")
    base_dem = base.get("facteur_demande_services", {})
    cols = st.columns(max(1, len(data.services_df)))
    dem = {}
    for col, (sid, nom) in zip(cols, zip(data.services_df["service_id"], data.services_df.get("nom", data.services_df["service_id"]))):
        dem[str(sid)] = col.slider(f"{nom}", 0.5, 2.0, float(base_dem.get(str(sid), 1.0)), 0.05, key=f"{k}_dem_{sid}")
    st.markdown("**🩻 Disponibilité des équipements lourds (×)**")
    base_eq = base.get("facteur_dispo_equipements", {})
    cols = st.columns(max(1, len(data.equipements_df)))
    eq = {}
    for col, (eid, nom) in zip(cols, zip(data.equipements_df["equip_id"], data.equipements_df.get("nom", data.equipements_df["equip_id"]))):
        eq[str(eid)] = col.slider(f"{nom}", 0.0, 1.5, float(base_eq.get(str(eid), 1.0)), 0.05, key=f"{k}_eq_{eid}")

    if st.button("🚀 Lancer l'optimisation", type="primary"):
        cfg = build_config({
            "nom_scenario": name.strip() or "Mon scénario", "facteur_budget": f_budget,
            "facteur_demande_services": {s: v for s, v in dem.items() if abs(v - 1) > 1e-9},
            "facteur_dispo_equipements": {e: v for e, v in eq.items() if abs(v - 1) > 1e-9},
            "facteur_cout_livraison": f_liv, "taux_absenteisme_extra": absent,
            "activer_boucle_feedback": feedback, "time_limit_sec": int(tl), "mip_gap": float(gap),
        })
        if run_scenario(data, cfg, use_mock) is not None:
            _go_dashboard()

    if st.session_state["scenarios"]:
        st.caption("Scénarios déjà calculés : " + " · ".join(st.session_state["scenarios"]))
