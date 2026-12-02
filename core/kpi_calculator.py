"""core/kpi_calculator.py - KPIs officiels (section 8.1) + indicateurs complémentaires.

compute_all_kpis(data, m3, m1, m2, config=None) -> dict[str, float]

Principes (contrat avec l'IHM) :
- libellés lisibles avec unité, identiques pour tous les scénarios ;
- valeurs float finies (jamais None / NaN / inf) ;
- tolérance aux résultats absents ou aux DataFrames vides.
"""
from __future__ import annotations

import math
import statistics
from typing import Any, Dict

import pandas as pd

# Libellés officiels (alignés avec tests/test_scenarios_e2e.py)
KPI_BLOCS = "Occupation des blocs (%)"
KPI_CHIR = "Satisfaction chirurgicale (%)"
KPI_PEREMPTION = "Perte par péremption (%)"
KPI_STOCK = "Satisfaction logistique (%)"
KPI_EQUITE = "Équité de charge (h)"
KPI_PATIENTS = "Patients pris en charge"
KPI_BUDGET = "Budget consommé (%)"
KPI_SLACK_VITAL = "Demande vitale non couverte (patients)"
KPI_INTERIM = "Intérim de garde (créneaux)"
KPI_DEPENSES_M2 = "Dépenses pharma M2 (DT)"
KPI_LIVRAISONS = "Livraisons déclenchées"
KPI_RUPTURES = "Unités en rupture"


def kpi_equipement(equip_id: str) -> str:
    return f"Utilisation {equip_id} (%)"


def _get(obj: Any, name: str, default=None):
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _df(obj: Any, name: str) -> pd.DataFrame:
    v = _get(obj, name)
    return v if isinstance(v, pd.DataFrame) else pd.DataFrame()


def _num(v: Any, default: float = 0.0) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError, OverflowError):
        return float(default)
    return x if math.isfinite(x) else float(default)


def _col_sum(df: pd.DataFrame, col: str) -> float:
    if df.empty or col not in df.columns:
        return 0.0
    return _num(pd.to_numeric(df[col], errors="coerce").fillna(0).sum())


def _per_product_week(stocks: pd.DataFrame) -> pd.DataFrame:
    """stocks_df est au grain (produit, semaine, âge) : une valeur par (p, w)."""
    cols = [c for c in ("rupture", "demande", "perime") if c in stocks.columns]
    if stocks.empty or not cols or not {"prod_id", "semaine"} <= set(stocks.columns):
        return pd.DataFrame(columns=["prod_id", "semaine", "rupture", "demande", "perime"])
    out = stocks.groupby(["prod_id", "semaine"], as_index=False)[cols].max()
    for c in ("rupture", "demande", "perime"):
        if c not in out.columns:
            out[c] = 0.0
    return out


def compute_all_kpis(data, m3, m1, m2, config=None) -> Dict[str, float]:
    params = _get(data, "params", {}) or {}
    horizon = int(_num(params.get("horizon_semaines", 4), 4))

    # 1. Occupation des blocs : sum y / (|B_bloc| x |T_jour|)
    blocs = _df(data, "blocs_df")
    n_blocs = int((blocs["type_salle"].astype(str).str.upper() == "BLOC").sum()) if "type_salle" in blocs else 0
    t_jour = 2 * 7 * horizon
    plan = _df(m1, "planning_blocs_df")
    n_plan = len(plan)
    occ = 100.0 * n_plan / (n_blocs * t_jour) if n_blocs and t_jour else 0.0

    # 2. Satisfaction chirurgicale : sum y / |K|
    non_plan = _get(m1, "interventions_non_planifiees", []) or []
    taille_k = n_plan + len(non_plan)
    sat_chir = 100.0 * n_plan / taille_k if taille_k else 100.0

    # 4-5. Péremption et satisfaction logistique
    pw = _per_product_week(_df(m2, "stocks_df"))
    perime, rupture, demande = _col_sum(pw, "perime"), _col_sum(pw, "rupture"), _col_sum(pw, "demande")
    entrees = _col_sum(_df(m2, "commandes_df"), "quantite_commandee") + _col_sum(_df(data, "produits_df"), "stock_initial_age1")
    peremption = 100.0 * perime / entrees if entrees > 0 else 0.0
    sat_stock = 100.0 * (1.0 - rupture / demande) if demande > 0 else 100.0

    # 6. Équité : écart-type (population) des heures sur TOUT le personnel
    heures = _get(m1, "heures_par_staff", {}) or {}
    pers = _df(data, "personnel_df")
    ids = [str(s) for s in pers["staff_id"]] if "staff_id" in pers else list(heures)
    charges = [_num(heures.get(s, 0.0)) for s in ids]
    equite = statistics.pstdev(charges) if len(charges) >= 2 else 0.0

    kpis: Dict[str, float] = {
        KPI_BLOCS: occ,
        KPI_CHIR: sat_chir,
        KPI_PEREMPTION: peremption,
        KPI_STOCK: sat_stock,
        KPI_EQUITE: equite,
    }

    # 3. Utilisation de chaque équipement lourd : sum_s u_{e,s} / H_e
    #    (H_e effectif du scénario si `config` est fourni, sinon H_e nominal)
    equip = _df(data, "equipements_df")
    u = _df(m3, "heures_equipements_df")
    used = u.groupby("equip_id")["heures_allouees"].sum() if not u.empty else pd.Series(dtype=float)
    facteurs = (_get(config, "facteur_dispo_equipements", {}) or {}) if config is not None else {}
    if "equip_id" in equip:
        for r in equip.itertuples(index=False):
            eid = str(r.equip_id)
            cap = _num(r.heures_dispo_mois) * _num(facteurs.get(eid, 1.0), 1.0)
            kpis[kpi_equipement(eid)] = min(100.0, 100.0 * _num(used.get(eid, 0.0)) / cap) if cap > 0 else 0.0

    # Indicateurs complémentaires
    patients = _get(m3, "patients_par_service", {}) or {}
    budgets = _get(m3, "budget_par_service", {}) or {}
    b_tot = _num(params.get("budget_total_mensuel", 0.0)) * _num(_get(config, "facteur_budget", 1.0), 1.0)
    conso = sum(_num(v) for v in budgets.values()) + _num(_get(m3, "budget_pharma", 0.0))
    couts = _get(m2, "decomposition_couts", {}) or {}
    kpis.update({
        KPI_PATIENTS: sum(_num(v) for v in patients.values()),
        KPI_BUDGET: min(100.0, 100.0 * conso / b_tot) if b_tot > 0 else 0.0,
        KPI_SLACK_VITAL: sum(_num(v) for v in (_get(m3, "slacks_demande_min", {}) or {}).values()),
        KPI_INTERIM: _num(_get(m1, "slacks_gardes_total", 0)),
        KPI_DEPENSES_M2: _num(couts.get("fixes", 0.0)) + _num(couts.get("achats", 0.0)),
        KPI_LIVRAISONS: _col_sum(_df(m2, "commandes_df"), "commande_declenchee"),
        KPI_RUPTURES: rupture,
    })
    return {str(k): max(0.0, _num(v)) for k, v in kpis.items()}
