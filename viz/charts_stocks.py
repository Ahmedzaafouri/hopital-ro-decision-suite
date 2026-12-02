"""viz/charts_stocks.py - Module 2 : stocks par âge, commandes, péremptions, ruptures, coûts."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from viz.theme import num, INK, SEQUENTIAL, SERIES, STATUS, empty_figure, get, sequential_steps, style

COST_LABELS = {
    "fixes": "Coûts fixes de livraison", "achats": "Achats", "stockage": "Stockage",
    "peremption": "Pénalités de péremption", "rupture": "Pénalités de rupture",
    "substitution": "Pénalités de substitution", "depassement_budget": "Dépassement budgétaire",
}


def plot_stocks_evolution(m2, prod_id: str) -> go.Figure:
    """Stock de fin de semaine empilé par âge + demande, commandes, péremptions et ruptures."""
    stocks = get(m2, "stocks_df")
    if not isinstance(stocks, pd.DataFrame) or stocks.empty or not {"prod_id", "semaine", "stock_fin"} <= set(stocks.columns):
        return empty_figure()
    df = stocks[stocks["prod_id"].astype(str) == str(prod_id)].copy()
    if df.empty:
        return empty_figure()
    df["semaine"] = pd.to_numeric(df["semaine"], errors="coerce")
    if "age" not in df.columns:
        df["age"] = 1
    weeks = sorted(df["semaine"].dropna().astype(int).unique())
    x = [f"S{w}" for w in weeks]
    ages = sorted(df["age"].astype(int).unique())
    colors = sequential_steps(len(ages))
    fig = go.Figure()
    for a, c in zip(ages, colors):
        sub = df[df["age"].astype(int) == a].set_index("semaine")["stock_fin"]
        fig.add_trace(go.Bar(x=x, y=[float(sub.get(w, 0.0)) for w in weeks], name=f"Stock âge {a}",
                             marker_color=c, marker_line_color="#ffffff", marker_line_width=2,
                             legendgroup="stock", hovertemplate=f"Âge {a}<br>%{{x}} : %{{y:,.1f}} u.<extra></extra>"))
    per = df.groupby("semaine")[[c for c in ("perime", "rupture", "demande") if c in df.columns]].max()
    if "demande" in per:
        fig.add_trace(go.Scatter(x=x, y=[float(per["demande"].get(w, 0.0)) for w in weeks], name="Demande D(p,w)",
                                 mode="lines+markers", line={"color": INK, "width": 2}, marker={"size": 8},
                                 hovertemplate="Demande %{x} : %{y:,.1f} u.<extra></extra>"))
    cmd = get(m2, "commandes_df")
    if isinstance(cmd, pd.DataFrame) and not cmd.empty:
        c = cmd[cmd["prod_id"].astype(str) == str(prod_id)].set_index("semaine")
        q = [float(c["quantite_commandee"].get(w, 0.0)) for w in weeks]
        q = [v if v > 1e-6 else None for v in q]  # pas de marqueur les semaines sans livraison
        fig.add_trace(go.Scatter(x=x, y=q, name="Livraison q(p,w)", mode="markers",
                                 marker={"symbol": "triangle-down", "size": 12, "color": SERIES[1],
                                         "line": {"color": "#ffffff", "width": 2}},
                                 hovertemplate="Livraison %{x} : %{y:,.1f} u.<extra></extra>"))
    for col, label, color in (("perime", "Périmé", STATUS["serious"]), ("rupture", "Rupture", STATUS["critical"])):
        if col in per and float(per[col].sum()) > 1e-6:
            fig.add_trace(go.Bar(x=x, y=[-float(per[col].get(w, 0.0)) for w in weeks], name=label,
                                 marker_color=color, marker_line_width=0,
                                 hovertemplate=label + " %{x} : %{customdata:,.2f} u.<extra></extra>",
                                 customdata=[float(per[col].get(w, 0.0)) for w in weeks]))
    fig.update_layout(barmode="relative")
    fig.update_yaxes(title="Unités (pertes et ruptures sous l'axe)")
    return style(fig, f"Évolution du stock - {prod_id}", height=400)


def plot_costs_breakdown(m2) -> go.Figure:
    """Décomposition du coût total M2 par poste."""
    costs = get(m2, "decomposition_couts", {}) or {}
    rows = [(COST_LABELS.get(k, k), float(v)) for k, v in costs.items() if float(v) > 1e-6]
    if not rows:
        return empty_figure()
    rows.sort(key=lambda r: -r[1])
    penal = {COST_LABELS[k] for k in ("peremption", "rupture", "substitution", "depassement_budget")}
    colors = [STATUS["critical"] if lab in penal else SERIES[0] for lab, _ in rows]
    fig = go.Figure(go.Bar(
        y=[r[0] for r in rows], x=[r[1] for r in rows], orientation="h", marker_color=colors, marker_line_width=0,
        text=[f"{num(v)} DT" for _, v in rows], textposition="outside", textfont={"color": INK},
        hovertemplate="%{y}<br>%{x:,.0f} DT<extra></extra>",
    ))
    fig.update_yaxes(autorange="reversed")
    fig.update_xaxes(title="DT", range=[0, max(r[1] for r in rows) * 1.45])
    return style(fig, "Décomposition du coût logistique (M2)", height=90 + 45 * len(rows), legend=False)


def plot_demand_heatmap(demande_hebdo_df: pd.DataFrame) -> go.Figure:
    """Demande hebdomadaire D(p,w) calculée par le Lien 3 (produits x semaines)."""
    if not isinstance(demande_hebdo_df, pd.DataFrame) or demande_hebdo_df.empty:
        return empty_figure()
    pv = demande_hebdo_df.pivot_table(index="prod_id", columns="semaine", values="demande", aggfunc="sum").fillna(0)
    fig = go.Figure(go.Heatmap(
        z=pv.values, x=[f"S{w}" for w in pv.columns], y=list(pv.index), xgap=2, ygap=2,
        colorscale=[[0, "#f4f8fd"], [0.5, SEQUENTIAL[3]], [1, SEQUENTIAL[6]]],
        text=[[f"{v:.1f}" for v in row] for row in pv.values], texttemplate="%{text}",
        colorbar={"title": "u.", "thickness": 10},
        hovertemplate="%{y} · %{x}<br>Demande : %{z:,.2f} u.<extra></extra>",
    ))
    fig.update_yaxes(autorange="reversed")
    return style(fig, "Demande hebdomadaire D(p,w) - Lien 3 (M1 + M3 → M2)", height=110 + 34 * len(pv), legend=False)
