"""viz/charts_resources.py - Module 3 : patients, budgets, équipements, prix duaux, charge du personnel."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from viz.theme import num, INK, INK_2, NEUTRAL, SERIES, STATUS, color_map, empty_figure, get, style


def _services_info(data) -> pd.DataFrame:
    sv = get(data, "services_df")
    if not isinstance(sv, pd.DataFrame) or sv.empty or "service_id" not in sv:
        return pd.DataFrame()
    return sv.set_index(sv["service_id"].astype(str))


def plot_allocation_resources(m3, data, config=None) -> go.Figure:
    """Patients pris en charge par service, avec la fourchette [D_min, D_max] du scénario."""
    patients = get(m3, "patients_par_service", {}) or {}
    if not patients:
        return empty_figure()
    sids = [str(s) for s in patients]
    vals = [float(patients[s] or 0) for s in patients]
    info = _services_info(data)
    fd = (get(config, "facteur_demande_services", {}) or {}) if config is not None else {}
    names = [str(info.loc[s, "nom"]) if "nom" in info.columns and s in info.index else s for s in sids]
    cmap = color_map(sids)
    fig = go.Figure(go.Bar(
        x=names, y=vals, marker_color=[cmap[s] for s in sids], marker_line_width=0,
        text=[num(v) for v in vals], textposition="outside", textfont={"color": INK},
        hovertemplate="%{x}<br>Patients : %{y:,.1f}<extra></extra>", name="Patients (p*)",
    ))
    if {"demande_min", "demande_max"} <= set(info.columns):
        lo = [float(info.loc[s, "demande_min"]) * float(fd.get(s, 1.0)) if s in info.index else None for s in sids]
        hi = [float(info.loc[s, "demande_max"]) * float(fd.get(s, 1.0)) if s in info.index else None for s in sids]
        fig.add_trace(go.Scatter(x=names, y=lo, mode="markers", name="Seuil vital D_min",
                                 marker={"symbol": "line-ew", "size": 26, "line": {"width": 3, "color": STATUS["critical"]}},
                                 hovertemplate="%{x}<br>D_min : %{y:,.0f}<extra></extra>"))
        fig.add_trace(go.Scatter(x=names, y=hi, mode="markers", name="Demande D_max",
                                 marker={"symbol": "line-ew", "size": 26, "line": {"width": 3, "color": INK_2}},
                                 hovertemplate="%{x}<br>D_max : %{y:,.0f}<extra></extra>"))
    fig.update_yaxes(title="Patients / mois")
    return style(fig, "Patients pris en charge par service (M3)", height=380)


def plot_budget_split(m3, data, config=None) -> go.Figure:
    """Répartition du budget mensuel : services, enveloppe pharma (-> M2) et réserve non allouée."""
    budgets = get(m3, "budget_par_service", {}) or {}
    if not budgets:
        return empty_figure()
    params = get(data, "params", {}) or {}
    total = float(params.get("budget_total_mensuel", 0.0)) * float(get(config, "facteur_budget", 1.0) or 1.0)
    pharma = float(get(m3, "budget_pharma", 0.0) or 0.0)
    labels = [str(s) for s in budgets] + ["Pharma (M2)"]
    values = [float(v) for v in budgets.values()] + [pharma]
    cmap = color_map([str(s) for s in budgets])
    colors = [cmap[str(s)] for s in budgets] + [SERIES[len(budgets) % len(SERIES)]]
    reserve = total - sum(values)
    if total > 0 and reserve > 1:
        labels.append("Réserve non allouée")
        values.append(reserve)
        colors.append("#e7e7e7")
    fig = go.Figure(go.Bar(
        y=labels, x=values, orientation="h", marker_color=colors, marker_line_width=0,
        text=[f"{v / 1000:,.0f} k DT" for v in values], textposition="outside", textfont={"color": INK},
        hovertemplate="%{y}<br>%{x:,.0f} DT<extra></extra>",
    ))
    fig.update_yaxes(autorange="reversed")
    fig.update_xaxes(title="DT", range=[0, max(values) * 1.25])
    return style(fig, f"Répartition du budget ({total / 1000:,.0f} k DT)", height=320, legend=False)


def plot_equipment_hours(m3, data, config=None) -> go.Figure:
    """Heures d'équipement lourd allouées par service (empilées) vs capacité du scénario."""
    df = get(m3, "heures_equipements_df")
    if not isinstance(df, pd.DataFrame) or df.empty:
        return empty_figure()
    eq = get(data, "equipements_df")
    fe = (get(config, "facteur_dispo_equipements", {}) or {}) if config is not None else {}
    fig = go.Figure()
    services = list(dict.fromkeys(df["service_id"].astype(str)))
    cmap = color_map(services)
    for s in services:
        sub = df[df["service_id"].astype(str) == s]
        fig.add_trace(go.Bar(x=sub["equip_id"].astype(str), y=sub["heures_allouees"], name=s,
                             marker_color=cmap[s], marker_line_color="#ffffff", marker_line_width=2,
                             hovertemplate=f"{s}<br>%{{x}} : %{{y:,.1f}} h<extra></extra>"))
    if isinstance(eq, pd.DataFrame) and {"equip_id", "heures_dispo_mois"} <= set(eq.columns):
        caps = [float(r.heures_dispo_mois) * float(fe.get(str(r.equip_id), 1.0)) for r in eq.itertuples()]
        fig.add_trace(go.Scatter(x=eq["equip_id"].astype(str), y=caps, mode="markers+text", name="Capacité H_e",
                                 text=[f"{num(c)} h" for c in caps], textposition="top center",
                                 marker={"symbol": "line-ew", "size": 60, "line": {"width": 3, "color": INK}},
                                 hovertemplate="Capacité %{x} : %{y:,.0f} h<extra></extra>"))
    fig.update_layout(barmode="stack")
    fig.update_yaxes(title="Heures / mois")
    return style(fig, "Utilisation des équipements lourds", height=380)


def plot_dual_prices(m3) -> go.Figure:
    """Prix duaux : gain d'objectif par unité de ressource supplémentaire (DT de budget, heure d'équipement)."""
    duals = get(m3, "prix_duaux", {}) or {}
    rows = [(k, float(v)) for k, v in duals.items() if "SARHS" not in str(k)]
    if not rows:
        return empty_figure()
    labels = ["Budget global (/DT)" if k == "budget_global" else f"{k} (/heure)" for k, _ in rows]
    vals = [v for _, v in rows]
    colors = [SERIES[0] if v > 1e-9 else NEUTRAL for v in vals]
    fig = go.Figure(go.Bar(
        y=labels, x=vals, orientation="h", marker_color=colors, marker_line_width=0,
        text=[("%.4g" % v) + ("" if v > 1e-9 else "  (non saturée)") for v in vals],
        textposition="outside", textfont={"color": INK},
        hovertemplate="%{y}<br>Prix dual : %{x:.6g}<extra></extra>",
    ))
    # Échelles très différentes (DT vs heures) : les étiquettes portent la valeur exacte.
    fig.update_xaxes(title="Gain marginal de l'objectif Z₃", range=[0, max(max(vals), 1e-9) * 1.35])
    fig.update_yaxes(autorange="reversed")
    return style(fig, "Prix duaux des ressources rares (M3)", height=90 + 60 * len(rows), legend=False)


def plot_staff_load(m1, data) -> go.Figure:
    """Heures planifiées par soignant vs plafond légal H_max (équité de charge)."""
    heures = get(m1, "heures_par_staff", {}) or {}
    pers = get(data, "personnel_df")
    if not heures or not isinstance(pers, pd.DataFrame) or pers.empty:
        return empty_figure()
    p = pers.set_index(pers["staff_id"].astype(str))
    ids = [s for s in p.index]
    names = [f"{p.loc[s, 'nom']}" for s in ids]
    roles = [str(p.loc[s, "specialite"]) for s in ids]
    cmap = color_map(list(dict.fromkeys(roles)))
    h = [float(heures.get(s, 0.0)) for s in ids]
    hmax = [float(p.loc[s, "heures_max_mois"]) for s in ids]
    fig = go.Figure()
    for spec in dict.fromkeys(roles):
        idx = [i for i, r in enumerate(roles) if r == spec]
        fig.add_trace(go.Bar(x=[names[i] for i in idx], y=[h[i] for i in idx], name=spec, marker_color=cmap[spec],
                             marker_line_width=0, hovertemplate="%{x}<br>%{y:.0f} h<extra>" + spec + "</extra>"))
    fig.add_trace(go.Scatter(x=names, y=hmax, mode="markers", name="H_max",
                             marker={"symbol": "line-ew", "size": 14, "line": {"width": 2, "color": INK}},
                             hovertemplate="%{x}<br>Plafond : %{y:.0f} h<extra></extra>"))
    fig.update_xaxes(tickangle=-45, categoryorder="array", categoryarray=names)
    fig.update_yaxes(title="Heures / mois")
    return style(fig, "Charge horaire du personnel vs plafond légal", height=420)
