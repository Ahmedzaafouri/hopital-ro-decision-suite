"""viz/gantt_blocs.py - Diagrammes de Gantt (blocs, personnel) et carte d'occupation."""
from __future__ import annotations

from typing import Iterable, Optional

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from viz.theme import SEQUENTIAL, color_map, empty_figure, style

SPEC_LABELS = {"CHIR_GEN": "Chirurgie générale", "CHIR_CARD": "Chirurgie cardiaque"}
ROOM_TYPE_LABELS = {"BLOC": "Bloc opératoire", "GARDE": "Garde"}


def _prepare(df: pd.DataFrame, semaines: Optional[Iterable[int]]) -> Optional[pd.DataFrame]:
    if not isinstance(df, pd.DataFrame) or df.empty or not {"debut_dt", "fin_dt"} <= set(df.columns):
        return None
    out = df.copy()
    out["debut_dt"] = pd.to_datetime(out["debut_dt"], errors="coerce")
    out["fin_dt"] = pd.to_datetime(out["fin_dt"], errors="coerce")
    out = out.dropna(subset=["debut_dt", "fin_dt"])
    if semaines and "semaine" in out.columns:
        out = out[out["semaine"].astype(int).isin([int(w) for w in semaines])]
    return out if not out.empty else None


def plot_gantt_blocs(planning_blocs_df: pd.DataFrame, semaines: Optional[Iterable[int]] = None) -> go.Figure:
    """Gantt des interventions par bloc, couleur = spécialité, info-bulle riche."""
    df = _prepare(planning_blocs_df, semaines)
    if df is None:
        return empty_figure()
    if "bloc_id" not in df.columns:
        df["bloc_id"] = "Bloc"
    spec_col = "specialite" if "specialite" in df.columns else ("type_acte" if "type_acte" in df.columns else None)
    if spec_col:
        df["Spécialité"] = df[spec_col].astype(str).map(lambda s: SPEC_LABELS.get(s, s))
    else:
        df["Spécialité"] = "Intervention"
    df["Urgence"] = df.get("priorite", pd.Series(0, index=df.index)).astype(int).map(
        lambda p: "urgente" if p >= 8 else "programmée")
    df["Libellé"] = df.get("acte_id", pd.Series("", index=df.index)).astype(str)
    hover = {c: True for c in ("type_acte", "chirurgien", "priorite", "Urgence", "jour", "semaine") if c in df.columns}
    hover.update({"debut_dt": "|%d/%m %H:%M", "fin_dt": "|%H:%M", "Spécialité": False})
    cmap = color_map(sorted(df["Spécialité"].unique()))
    fig = px.timeline(
        df.sort_values("bloc_id"), x_start="debut_dt", x_end="fin_dt", y="bloc_id", color="Spécialité",
        text="Libellé", hover_name="Libellé", hover_data=hover, color_discrete_map=cmap,
        category_orders={"bloc_id": sorted(df["bloc_id"].astype(str).unique())},
    )
    fig.update_traces(marker_line_color="#ffffff", marker_line_width=2, textposition="inside",
                      insidetextanchor="middle", textfont={"color": "#ffffff", "size": 10})
    fig.update_yaxes(autorange="reversed", title=None)
    fig.update_xaxes(title=None, tickformat="%d %b", dtick=86400000 * (1 if semaines else 2))
    n_rooms = df["bloc_id"].nunique()
    return style(fig, "Planning des blocs opératoires", height=max(260, 70 * n_rooms + 110))


def plot_gantt_personnel(planning_staff_df: pd.DataFrame, semaines: Optional[Iterable[int]] = None) -> go.Figure:
    """Gantt des affectations du personnel, couleur = salle / poste de garde."""
    df = _prepare(planning_staff_df, semaines)
    if df is None:
        return empty_figure()
    if "staff_id" not in df.columns:
        df["staff_id"] = "Personnel"
    df["Soignant"] = (df["nom"].astype(str) + " · " + df["staff_id"].astype(str)) if "nom" in df.columns \
        else df["staff_id"].astype(str)
    df["Poste"] = df.get("salle_id", pd.Series("?", index=df.index)).astype(str)
    order = df.sort_values(["role", "staff_id"] if "role" in df.columns else ["staff_id"])["Soignant"].unique()
    hover = {c: True for c in ("role", "Poste", "type_salle", "jour", "semaine", "duree_h") if c in df.columns}
    hover.update({"debut_dt": "|%d/%m %H:%M", "fin_dt": "|%d/%m %H:%M", "Soignant": False})
    fig = px.timeline(
        df, x_start="debut_dt", x_end="fin_dt", y="Soignant", color="Poste",
        category_orders={"Soignant": list(order)}, hover_data=hover,
        color_discrete_map=color_map(sorted(df["Poste"].unique())),
    )
    fig.update_traces(marker_line_color="#ffffff", marker_line_width=1)
    fig.update_yaxes(autorange="reversed", title=None, tickfont={"size": 10})
    fig.update_xaxes(title=None, tickformat="%d %b")
    return style(fig, "Planning du personnel (blocs & gardes)", height=max(300, 22 * len(order) + 120))


def plot_occupation_heatmap(planning_blocs_df: pd.DataFrame, blocs_df: pd.DataFrame,
                            horizon_semaines: int = 4) -> go.Figure:
    """Taux d'occupation (%) de chaque bloc par jour : 2 créneaux de jour (M, A) par salle."""
    if not isinstance(blocs_df, pd.DataFrame) or blocs_df.empty or "type_salle" not in blocs_df:
        return empty_figure()
    rooms = blocs_df.loc[blocs_df["type_salle"].astype(str).str.upper() == "BLOC", "salle_id"].astype(str).tolist()
    if not rooms:
        return empty_figure()
    days = list(range(1, 7 * int(horizon_semaines) + 1))
    grid = pd.DataFrame(0.0, index=rooms, columns=days)
    if isinstance(planning_blocs_df, pd.DataFrame) and not planning_blocs_df.empty:
        counts = planning_blocs_df.groupby(["bloc_id", "jour"]).size()
        for (b, j), n in counts.items():
            if str(b) in grid.index and int(j) in grid.columns:
                grid.loc[str(b), int(j)] = 100.0 * n / 2.0
    fig = go.Figure(go.Heatmap(
        z=grid.values, x=[f"J{d}" for d in days], y=rooms, zmin=0, zmax=100,
        colorscale=[[0, "#f4f8fd"], [0.5, SEQUENTIAL[2]], [1, SEQUENTIAL[5]]],
        xgap=2, ygap=2, colorbar={"title": "%", "thickness": 10},
        hovertemplate="%{y} · %{x}<br>Occupation : %{z:.0f} %<extra></extra>",
    ))
    fig.update_yaxes(autorange="reversed")
    return style(fig, "Taux d'occupation des blocs par jour", height=90 + 45 * len(rooms), legend=False)
