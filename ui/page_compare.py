"""ui/page_compare.py - Comparateur multi-scénarios et lecture automatique des écarts."""
import pandas as pd
import streamlit as st

from ui.components import HEADLINE_KPIS, LOWER_IS_BETTER, comparison_table, fmt
from viz.charts_scenarios import plot_scenario_comparison


def _insights(table: pd.DataFrame, ref: str) -> list:
    """Phrases d'analyse générées à partir des écarts au scénario de référence."""
    out = []
    for scen in table.columns:
        if scen == ref:
            continue
        deltas = []
        for k in table.index:
            r, v = float(table.loc[k, ref]), float(table.loc[k, scen])
            if abs(v - r) < 1e-6 or (abs(r) > 1e-9 and abs(v - r) / abs(r) < 0.02):
                continue
            worse = (v > r) if k in LOWER_IS_BETTER else (v < r)
            deltas.append((abs(v - r) / (abs(r) + 1e-9), k, r, v, worse))
        deltas.sort(reverse=True)
        if not deltas:
            out.append(f"**{scen}** : aucun écart notable avec {ref}.")
            continue
        parts = [f"{'🔴 dégradé' if w else '🟢 amélioré'} {k} : {fmt(r)} → {fmt(v)}" for _, k, r, v, w in deltas[:3]]
        out.append(f"**{scen}** - " + " · ".join(parts))
    return out


def render() -> None:
    st.header("⚖️ Comparateur de scénarios")
    scenarios = st.session_state["scenarios"]
    if len(scenarios) < 2:
        st.info("Calculez au moins 2 scénarios (ou les 5 scénarios officiels depuis « ⚙️ Scénarios »).")
        return

    table = comparison_table(scenarios)
    ref = next((n for n in table.columns if str(n).startswith("S1")), table.columns[0])
    default = [k for k in HEADLINE_KPIS if k in table.index][:6]
    kpis = st.multiselect("Indicateurs comparés", list(table.index), default=default)
    st.plotly_chart(plot_scenario_comparison(table, kpis), use_container_width=True, config={"displaylogo": False})

    st.markdown(f"##### Lecture rapide (référence : {ref})")
    for line in _insights(table.loc[kpis] if kpis else table, ref):
        st.markdown("- " + line)

    st.markdown("##### Tableau complet")
    st.dataframe(table.style.format(lambda v: f"{v:,.2f}".replace(",", " ")), use_container_width=True)
    st.download_button("📥 Exporter la comparaison (CSV)", table.to_csv().encode("utf-8-sig"),
                       file_name="comparaison_scenarios.csv", mime="text/csv")

    with st.expander("🗑️ Gérer les scénarios"):
        for sname in list(scenarios):
            a, b = st.columns([5, 1])
            a.write(sname)
            if b.button("Supprimer", key=f"del_{sname}"):
                del scenarios[sname]
                st.rerun()
