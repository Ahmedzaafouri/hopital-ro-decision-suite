"""Visualisations des allocations de ressources du Module 3."""
from __future__ import annotations
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go


def _get(obj, name, default=None):
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _empty():
    fig = go.Figure()
    fig.update_layout(title="Aucune donnée", template="plotly_white")
    return fig


def plot_allocation_resources(m3, data):
    """Graphique combinant patients par service et heures d'équipements."""
    patients = _get(m3, "patients_par_service", {}) or {}
    if isinstance(patients, dict) and patients:
        df_pat = pd.DataFrame({
            "Service": [str(k) for k in patients.keys()],
            "Patients": [float(v or 0) for v in patients.values()],
        })
        fig = px.bar(df_pat, x="Service", y="Patients", color="Service",
                     title="Patients pris en charge par service")
        fig.update_layout(showlegend=False, template="plotly_white")
        return fig

    equip = _get(m3, "heures_equipements_df", None)
    if isinstance(equip, pd.DataFrame) and not equip.empty:
        required = {"equip_id", "heures_allouees"}
        if required.issubset(equip.columns):
            fig = px.bar(equip, x="equip_id", y="heures_allouees",
                         color="service_id" if "service_id" in equip.columns else None,
                         title="Allocation des heures d'équipements")
            fig.update_layout(template="plotly_white", xaxis_title="Équipement",
                              yaxis_title="Heures allouées (h)")
            return fig
    return _empty()
