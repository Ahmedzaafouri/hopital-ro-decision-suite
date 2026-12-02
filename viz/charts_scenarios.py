"""viz/charts_scenarios.py - Comparaison multi-scénarios (petits multiples, un panneau par KPI)."""
from __future__ import annotations

import math
from typing import List, Optional

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from viz.theme import num, INK, color_map, empty_figure, style


def plot_scenario_comparison(kpi_table: pd.DataFrame, kpis: Optional[List[str]] = None, cols: int = 3) -> go.Figure:
    """kpi_table : index = libellés KPI, colonnes = scénarios. Un panneau (axe propre) par KPI :
    jamais deux échelles sur un même axe."""
    if not isinstance(kpi_table, pd.DataFrame) or kpi_table.empty:
        return empty_figure()
    kpis = [k for k in (kpis or list(kpi_table.index)) if k in kpi_table.index]
    if not kpis:
        return empty_figure()
    scen = [str(c) for c in kpi_table.columns]
    cmap = color_map(scen)
    cols = max(1, min(cols, len(kpis)))
    rows = math.ceil(len(kpis) / cols)
    fig = make_subplots(rows=rows, cols=cols, subplot_titles=kpis, vertical_spacing=0.16 if rows > 1 else 0.1,
                        horizontal_spacing=0.06)
    for i, k in enumerate(kpis):
        r, c = i // cols + 1, i % cols + 1
        vals = [float(kpi_table.loc[k, s]) for s in kpi_table.columns]
        fig.add_trace(go.Bar(
            x=[s.split(" - ")[0] for s in scen], y=vals, marker_color=[cmap[s] for s in scen], marker_line_width=0,
            text=[num(v, 1) for v in vals], textposition="outside", textfont={"color": INK, "size": 10},
            customdata=scen, hovertemplate="%{customdata}<br>" + k + " : %{y:,.2f}<extra></extra>",
            showlegend=False,
        ), row=r, col=c)
        fig.update_yaxes(range=[0, max(max(vals), 1e-9) * 1.25], row=r, col=c, showticklabels=False)
    # Légende : un marqueur par scénario (identité jamais portée par la seule couleur : les axes x nomment S1..S5)
    for s in scen:
        fig.add_trace(go.Bar(x=[None], y=[None], name=s, marker_color=cmap[s], showlegend=True))
    fig.update_annotations(font={"size": 12, "color": INK})
    height = 60 + 260 * rows + 70
    style(fig, "Comparaison des scénarios", height=height)
    # Légende sous la grille : en haut elle chevaucherait les titres des panneaux.
    fig.update_layout(margin={"b": 80}, legend={"orientation": "h", "yanchor": "top", "y": -40 / (height - 140),
                                                "xanchor": "left", "x": 0.0})
    return fig
