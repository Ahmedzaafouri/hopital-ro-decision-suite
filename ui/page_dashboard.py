"""ui/page_dashboard.py - Restitution d'un scénario : KPIs, M3, M1 (Gantt), M2 (stocks), export."""
import pandas as pd
import streamlit as st

from ui.components import HEADLINE_KPIS, fmt, kpi_tiles, results_excel, show_alerts
from viz.charts_resources import (
    plot_allocation_resources, plot_budget_split, plot_dual_prices, plot_equipment_hours, plot_staff_load,
)
from viz.charts_stocks import plot_costs_breakdown, plot_demand_heatmap, plot_stocks_evolution
from viz.gantt_blocs import plot_gantt_blocs, plot_gantt_personnel, plot_occupation_heatmap

CHART_CFG = {"displaylogo": False, "toImageButtonOptions": {"format": "png", "scale": 3}}


def chart(fig) -> None:
    st.plotly_chart(fig, use_container_width=True, config=CHART_CFG)


def render() -> None:
    st.header("📊 Tableau de bord")
    scenarios = st.session_state["scenarios"]
    data = st.session_state["hospital_data"]
    if not scenarios or data is None:
        st.info("Aucun scénario calculé : lancez-en un depuis « ⚙️ Scénarios » (ou la démo de l'accueil).")
        return

    names = list(scenarios)
    last = st.session_state.get("last_scenario")
    name = st.selectbox("Scénario affiché", names, index=names.index(last) if last in names else 0)
    res = scenarios[name]
    ref_name = next((n for n in names if n.startswith("S1")), names[0])
    ref = scenarios[ref_name] if ref_name != name else None
    if ref is not None:
        st.caption(f"Les variations sont calculées par rapport à « {ref_name} ».")

    show_alerts(res)
    tabs = st.tabs(["🧭 Vue globale", "💰 M3 · Ressources (PL)", "🗓️ M1 · Blocs & gardes (PLNE)",
                    "🩸 M2 · Stocks (PLM)", "💾 Export"])

    # --------------------------------------------------------------- Vue globale
    with tabs[0]:
        kpi_tiles(res, ref, HEADLINE_KPIS)
        st.markdown("##### Chaîne d'optimisation")
        status = pd.DataFrame({
            "Module": ["M3 · Allocation (PL)", "M1 · Blocs & gardes (PLNE)", "M2 · Stocks (PLM)"],
            "Statut": [res.m3.status, res.m1.status, res.m2.status],
            "Temps (s)": [round(res.m3.solve_time_sec, 2), round(res.m1.solve_time_sec, 2), round(res.m2.solve_time_sec, 2)],
            "Gap MIP": ["-", f"{res.m1.mip_gap:.2%}", f"{res.m2.mip_gap:.2%}"],
            "Solveur": [res.m3.solver_backend, res.m1.solver_backend, res.m2.solver_backend],
        })
        st.dataframe(status, hide_index=True, use_container_width=True)
        a, b, c = st.columns(3)
        a.metric("Interventions transmises par M3 (Lien 1)", len(res.interventions_cibles_df))
        b.metric("Enveloppe pharma B*pharma (Lien 2)", fmt(res.m3.budget_pharma, "DT"))
        c.metric("Demande totale D(p,w) (Lien 3)", fmt(float(res.demande_hebdo_df["demande"].sum()) if not res.demande_hebdo_df.empty else 0, "u."))
        with st.expander("📜 Journal du pipeline", expanded=False):
            st.code("\n".join(res.logs), language=None)
        with st.expander("Tous les KPIs"):
            kpi_tiles(res, ref)

    # --------------------------------------------------------------- M3
    with tabs[1]:
        st.markdown("Le **PL** répartit budget et heures d'imagerie pour maximiser les patients pondérés par la "
                    "priorité clinique, sous seuils vitaux (variables d'écart très pénalisées).")
        a, b = st.columns(2)
        with a:
            chart(plot_allocation_resources(res.m3, data, res.scenario))
        with b:
            chart(plot_equipment_hours(res.m3, data, res.scenario))
        a, b = st.columns(2)
        with a:
            chart(plot_budget_split(res.m3, data, res.scenario))
        with b:
            chart(plot_dual_prices(res.m3))
        duals = {k: v for k, v in res.m3.prix_duaux.items() if "SARHS" not in k}
        bind = [k for k, v in duals.items() if v > 1e-9]
        if bind:
            st.info("**Lecture des prix duaux** - ressource(s) saturée(s) : " + ", ".join(
                f"**{k}** (+1 unité ⇒ +{duals[k]:.4g} sur l'objectif)" for k in bind)
                + ". Les ressources à prix dual nul ont de la marge : les augmenter n'apporte rien.")
        sens = {k: v for k, v in res.m3.prix_duaux.items() if "SARHS" in k}
        if sens:
            with st.expander("Analyse de sensibilité (plage de validité des seconds membres)"):
                rows = {}
                for k, v in sens.items():
                    base, side = k.rsplit("_SARHS", 1)
                    rows.setdefault(base, {})["Borne basse" if side == "Low" else "Borne haute"] = v
                st.dataframe(pd.DataFrame(rows).T, use_container_width=True)
        if res.m3.iis_constraints:
            st.error("Contraintes en conflit (IIS) : " + ", ".join(res.m3.iis_constraints))

    # --------------------------------------------------------------- M1
    with tabs[2]:
        pb, ps = res.m1.planning_blocs_df, res.m1.planning_staff_df
        a, b, c, d = st.columns(4)
        a.metric("Actes planifiés", f"{len(pb)} / {len(pb) + len(res.m1.interventions_non_planifiees)}")
        b.metric("Occupation des blocs", fmt(res.kpis.get("Occupation des blocs (%)", 0), "%"))
        c.metric("Créneaux d'intérim (garde)", res.m1.slacks_gardes_total)
        d.metric("Écart-type des heures", fmt(res.kpis.get("Équité de charge (h)", 0), "h"))
        horizon = int(data.params.get("horizon_semaines", 4))
        weeks = st.multiselect("Semaines affichées", list(range(1, horizon + 1)), default=[1],
                               format_func=lambda w: f"Semaine {w}")
        chart(plot_gantt_blocs(pb, weeks))
        chart(plot_occupation_heatmap(pb, data.blocs_df, horizon))
        with st.expander("👩‍⚕️ Planning du personnel (Gantt)", expanded=False):
            chart(plot_gantt_personnel(ps, weeks))
        chart(plot_staff_load(res.m1, data))
        if res.m1.interventions_non_planifiees:
            st.warning("Interventions non planifiées : " + ", ".join(res.m1.interventions_non_planifiees))
        with st.expander("Tableau du planning des blocs"):
            st.dataframe(pb, hide_index=True, use_container_width=True)

    # --------------------------------------------------------------- M2
    with tabs[3]:
        costs = res.m2.decomposition_couts
        a, b, c, d = st.columns(4)
        a.metric("Coût total (avec pénalités)", fmt(res.m2.cout_total, "DT"))
        b.metric("Dépenses achats + livraisons", fmt(costs.get("fixes", 0) + costs.get("achats", 0), "DT"),
                 help=f"Plafond transmis par M3 : {fmt(res.m3.budget_pharma, 'DT')}")
        c.metric("Livraisons déclenchées", int(res.m2.commandes_df["commande_declenchee"].sum()) if not res.m2.commandes_df.empty else 0)
        d.metric("Satisfaction logistique", fmt(res.kpis.get("Satisfaction logistique (%)", 0), "%"))
        stocks = res.m2.stocks_df
        prods = list(dict.fromkeys(stocks["prod_id"])) if "prod_id" in stocks else []
        if prods:
            noms = data.produits_df.set_index("prod_id")["nom"].to_dict() if "nom" in data.produits_df else {}
            prod = st.selectbox("Produit", prods, format_func=lambda p: f"{p} - {noms.get(p, '')}")
            a, b = st.columns([3, 2])
            with a:
                chart(plot_stocks_evolution(res.m2, prod))
            with b:
                chart(plot_costs_breakdown(res.m2))
        chart(plot_demand_heatmap(res.demande_hebdo_df))
        a, b = st.columns(2)
        with a:
            st.markdown("**Commandes déclenchées**")
            cmd = res.m2.commandes_df
            st.dataframe(cmd[cmd["commande_declenchee"] > 0] if not cmd.empty else cmd, hide_index=True,
                         use_container_width=True)
        with b:
            st.markdown("**Substitutions sanguines** (ex. O- donneur universel)")
            if res.m2.substitutions_df.empty:
                st.caption("Aucune substitution nécessaire.")
            else:
                st.dataframe(res.m2.substitutions_df, hide_index=True, use_container_width=True)

    # --------------------------------------------------------------- Export
    with tabs[4]:
        st.markdown("Classeur Excel complet : paramètres du scénario, KPIs, allocation M3, prix duaux, plannings "
                    "blocs & personnel, demande D(p,w), commandes, stocks, substitutions, coûts et journal.")
        try:
            st.download_button("📥 Télécharger les résultats (Excel)", results_excel(res), type="primary",
                               file_name=f"resultats_{name.split(' - ')[0].replace(' ', '_')}.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        except Exception as e:  # noqa: BLE001
            st.error(f"Export impossible : {e}")
        st.caption("Astuce : chaque graphique s'exporte en PNG haute résolution via l'icône 📷 au survol.")
