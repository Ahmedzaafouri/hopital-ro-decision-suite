"""viz/theme.py - Palette et mise en page communes à tous les graphiques Plotly.

Palette catégorielle validée (daltonisme) - ordre FIXE, jamais cyclé :
la couleur suit l'entité (service, spécialité...), pas son rang.
"""
from __future__ import annotations

from typing import Dict, Iterable

import plotly.graph_objects as go

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
SEQUENTIAL = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
STATUS = {"good": "#0aac23", "warning": "#fbb315", "serious": "#f18a59", "critical": "#dc3c3d"}
INK = "#191919"
INK_2 = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"
NEUTRAL = "#9c9c9c"
FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif'
EMPTY_TITLE = "Aucune donnée"


def color_map(keys: Iterable) -> Dict[str, str]:
    """Couleur stable par entité (ordre de première apparition / tri fourni)."""
    out: Dict[str, str] = {}
    for k in keys:
        k = str(k)
        if k not in out:
            out[k] = SERIES[len(out) % len(SERIES)] if len(out) < len(SERIES) else NEUTRAL
    return out


def sequential_steps(n: int) -> list:
    """n pas d'une rampe bleue mono-teinte (clair -> foncé), lisibles sur fond blanc."""
    ramp = SEQUENTIAL[1:]  # le pas le plus clair se confond avec le fond
    if n <= 1:
        return [ramp[3]]
    return [ramp[round(i * (len(ramp) - 1) / (n - 1))] for i in range(n)]


def style(fig: go.Figure, title: str = "", height: int | None = None, legend: bool = True) -> go.Figure:
    fig.update_layout(
        template="plotly_white",
        title={"text": title, "x": 0.0, "xanchor": "left", "font": {"size": 16, "color": INK}},
        font={"family": FONT, "color": INK_2, "size": 12},
        paper_bgcolor="#ffffff",
        plot_bgcolor="#ffffff",
        margin={"l": 10, "r": 10, "t": 56 if title else 20, "b": 10},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.0, "xanchor": "right", "x": 1.0,
                "title": None, "font": {"color": INK_2}},
        showlegend=legend,
        hoverlabel={"bgcolor": "#ffffff", "bordercolor": AXIS, "font": {"family": FONT, "color": INK}},
        bargap=0.25,
        separators=". ",  # milliers séparés par une espace (usage français), décimale par un point
    )
    fig.update_xaxes(gridcolor=GRID, linecolor=AXIS, zerolinecolor=AXIS, tickfont={"color": INK_2})
    fig.update_yaxes(gridcolor=GRID, linecolor=AXIS, zerolinecolor=AXIS, tickfont={"color": INK_2})
    if height:
        fig.update_layout(height=height)
    return fig


def num(v: float, decimals: int = 0) -> str:
    """Nombre formaté pour les étiquettes : « 24 068 » plutôt que « 24,068 »."""
    return f"{v:,.{decimals}f}".replace(",", " ")


def empty_figure(title: str = EMPTY_TITLE) -> go.Figure:
    fig = go.Figure()
    style(fig, title, height=260, legend=False)
    fig.update_layout(title={"text": title})
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return fig


def get(obj, name, default=None):
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)
