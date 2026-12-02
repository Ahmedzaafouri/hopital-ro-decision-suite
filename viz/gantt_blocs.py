"""Diagrammes de Gantt des blocs opératoires et du personnel."""
from __future__ import annotations
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go


def _empty(title="Aucune donnée"):
    fig = go.Figure()
    fig.update_layout(title=title, template="plotly_white")
    return fig


def _parse_dates(df, start, end):
    out = df.copy()
    if start not in out.columns or end not in out.columns:
        return None
    out[start] = pd.to_datetime(out[start], errors="coerce")
    out[end] = pd.to_datetime(out[end], errors="coerce")
    out = out.dropna(subset=[start, end])
    out = out[out[end] >= out[start]]
    return out


def plot_gantt_blocs(planning_blocs_df):
    """Retourne un Gantt des interventions affectées aux blocs."""
    if not isinstance(planning_blocs_df, pd.DataFrame) or planning_blocs_df.empty:
        return _empty()
    df = _parse_dates(planning_blocs_df, "debut_dt", "fin_dt")
    if df is None or df.empty:
        return _empty()
    if "bloc_id" not in df.columns:
        df["bloc_id"] = "Bloc"
    if "acte_id" not in df.columns:
        df["acte_id"] = [f"Intervention {i+1}" for i in range(len(df))]
    color = "type_acte" if "type_acte" in df.columns else None
    hover = [c for c in ["chirurgien", "specialite", "priorite", "jour", "semaine"] if c in df.columns]
    fig = px.timeline(
        df, x_start="debut_dt", x_end="fin_dt", y="bloc_id",
        color=color, text="acte_id", hover_data=hover,
        title="Planning des interventions par bloc opératoire"
    )
    fig.update_yaxes(autorange="reversed", title="Bloc opératoire")
    fig.update_xaxes(title="Date et heure")
    fig.update_layout(template="plotly_white", legend_title="Type d'acte")
    return fig


def plot_gantt_personnel(planning_staff_df):
    """Retourne un Gantt des affectations du personnel."""
    if not isinstance(planning_staff_df, pd.DataFrame) or planning_staff_df.empty:
        return _empty()
    df = _parse_dates(planning_staff_df, "debut_dt", "fin_dt")
    if df is None or df.empty:
        return _empty()
    if "staff_id" not in df.columns:
        df["staff_id"] = "Personnel"
    if "nom" in df.columns:
        df["ressource"] = df["nom"].astype(str) + " (" + df["staff_id"].astype(str) + ")"
    else:
        df["ressource"] = df["staff_id"].astype(str)
    color = "role" if "role" in df.columns else None
    hover = [c for c in ["salle_id", "type_salle", "jour", "semaine", "duree_h"] if c in df.columns]
    fig = px.timeline(
        df, x_start="debut_dt", x_end="fin_dt", y="ressource",
        color=color, hover_data=hover,
        title="Planning des affectations du personnel"
    )
    fig.update_yaxes(autorange="reversed", title="Personnel")
    fig.update_xaxes(title="Date et heure")
    fig.update_layout(template="plotly_white", legend_title="Rôle")
    return fig
