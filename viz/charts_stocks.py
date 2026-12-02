"""Visualisation de l'évolution des stocks du Module 2."""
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


def plot_stocks_evolution(m2, prod_id):
    """Affiche le stock final du produit choisi semaine par semaine."""
    stocks = _get(m2, "stocks_df", None)
    if not isinstance(stocks, pd.DataFrame) or stocks.empty:
        fig = go.Figure()
        fig.update_layout(title="Aucune donnée", template="plotly_white")
        return fig
    required = {"prod_id", "semaine", "stock_fin"}
    if not required.issubset(stocks.columns):
        fig = go.Figure()
        fig.update_layout(title="Aucune donnée", template="plotly_white")
        return fig
    df = stocks[stocks["prod_id"].astype(str) == str(prod_id)].copy()
    if df.empty:
        fig = go.Figure()
        fig.update_layout(title="Aucune donnée", template="plotly_white")
        return fig
    df["semaine"] = pd.to_numeric(df["semaine"], errors="coerce")
    df["stock_fin"] = pd.to_numeric(df["stock_fin"], errors="coerce")
    df = df.dropna(subset=["semaine", "stock_fin"]).sort_values("semaine")
    if df.empty:
        fig = go.Figure()
        fig.update_layout(title="Aucune donnée", template="plotly_white")
        return fig
    fig = px.line(df, x="semaine", y="stock_fin", markers=True,
                  title=f"Évolution du stock – {prod_id}")
    fig.update_layout(template="plotly_white", xaxis_title="Semaine",
                      yaxis_title="Stock final (unités)")
    return fig
