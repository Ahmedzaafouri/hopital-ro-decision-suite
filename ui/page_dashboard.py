"""ui/page_dashboard.py - Page 3 : restitution, comparaison et export (Membre 5)."""
import pandas as pd
import plotly.express as px
import streamlit as st

from ui.components import build_excel, show_alerts, show_plot


def _fmt(v):
    return f"{v:,.1f}" if isinstance(v, (int, float)) else str(v)


def render():
    st.header("3. Tableau de bord")
    scenarios = st.session_state["scenarios"]
    data = st.session_state["hospital_data"]
    if not scenarios:
        st.info("Aucun scénario calculé : lancez-en un depuis la page « Scénarios ».")
        return

    name = st.selectbox("Scénario affiché", list(scenarios))
    res = scenarios[name]
    show_alerts(res)

    tabs = st.tabs(["Vue globale", "M3 Ressources", "M1 Blocs & Gardes",
                    "M2 Stocks", "Comparateur", "Export"])

    with tabs[0]:  # --- Vue globale
        # ⚠ CONFIRMER avec M6 : le document ne liste pas les clés du dict kpis
        # (compute_all_kpis -> Dict[str, float]). On affiche donc TOUTES les clés
        # reçues, sans nom codé en dur.
        kpis = res.kpis or {}
        if not kpis:
            st.info("KPIs non disponibles.")
        items = list(kpis.items())
        for i in range(0, len(items), 4):
            for col, (k, v) in zip(st.columns(4), items[i:i + 4]):
                col.metric(k, _fmt(v))
        st.dataframe(pd.DataFrame({
            "Module": ["M3 (PL)", "M1 (PLNE)", "M2 (PLM)"],
            "Statut": [res.m3.status, res.m1.status, res.m2.status],
            "Temps (s)": [res.m3.solve_time_sec, res.m1.solve_time_sec, res.m2.solve_time_sec],
        }))
        if res.logs:
            with st.expander("Journal du pipeline"):
                st.text("\n".join(res.logs))

    with tabs[1]:  # --- M3
        show_plot("plot_allocation_resources", (res.m3, data), res.m3.heures_equipements_df)
        st.subheader("Prix duaux")
        st.dataframe(pd.DataFrame(list(res.m3.prix_duaux.items()),
                                  columns=["Contrainte", "Prix dual"]))
        if any(v > 0 for v in res.m3.slacks_demande_min.values()):
            st.warning("Demande minimale vitale non satisfaite : "
                       f"{ {k: v for k, v in res.m3.slacks_demande_min.items() if v > 0} }")
        if res.m3.iis_constraints:
            st.error("Contraintes en conflit (IIS) : " + ", ".join(res.m3.iis_constraints))

    with tabs[2]:  # --- M1
        show_plot("plot_gantt_blocs", (res.m1.planning_blocs_df,), res.m1.planning_blocs_df)
        show_plot("plot_gantt_personnel", (res.m1.planning_staff_df,), res.m1.planning_staff_df)
        st.metric("Déficit de garde (intérim)", res.m1.slacks_gardes_total)
        if res.m1.interventions_non_planifiees:
            st.warning("Interventions non planifiées : "
                       + ", ".join(res.m1.interventions_non_planifiees))
        st.dataframe(pd.DataFrame(list(res.m1.heures_par_staff.items()),
                                  columns=["Soignant", "Heures"]))

    with tabs[3]:  # --- M2
        stocks = res.m2.stocks_df
        prods = sorted(stocks["prod_id"].unique()) if "prod_id" in stocks else []
        if prods:
            prod = st.selectbox("Produit", prods)
            show_plot("plot_stocks_evolution", (res.m2, prod), stocks[stocks["prod_id"] == prod])
        st.subheader("Décomposition des coûts (DT)")
        st.dataframe(pd.DataFrame(list(res.m2.decomposition_couts.items()),
                                  columns=["Poste", "Coût"]))
        st.subheader("Commandes")
        st.dataframe(res.m2.commandes_df)
        st.subheader("Substitutions sanguines")
        st.dataframe(res.m2.substitutions_df)

    with tabs[4]:  # --- Comparateur
        if len(scenarios) < 2:
            st.info("Calculez au moins 2 scénarios pour les comparer.")
        else:
            table = pd.DataFrame({n: r.kpis for n, r in scenarios.items()})
            st.dataframe(table)
            kpi = st.selectbox("KPI à comparer", list(table.index))
            fig = px.bar(table.loc[[kpi]].T.reset_index(), x="index", y=kpi,
                         labels={"index": "Scénario"})
            st.plotly_chart(fig)

    with tabs[5]:  # --- Export
        try:
            st.download_button("📥 Télécharger les résultats (Excel)", build_excel(res),
                               file_name=f"resultats_{name}.xlsx",
                               mime="application/vnd.openxmlformats-officedocument."
                                    "spreadsheetml.sheet")
        except Exception as e:
            st.error(f"Export impossible : {e}")
