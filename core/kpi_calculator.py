"""
Calcul des indicateurs de performance hospitaliers (Membre 6).
Interface attendue par le dashboard :
    compute_all_kpis(data, m3, m1, m2) -> dict[str, float]

Principes :
- mêmes clés quel que soit le scénario ;
- valeurs toujours numériques et finies (jamais None / NaN / inf) ;
- tolérance aux résultats absents ou aux DataFrames vides.
"""
from __future__ import annotations

from typing import Any
import math
import numpy as np
import pandas as pd


def _get(obj: Any, name: str, default=None):
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _df(obj: Any, name: str) -> pd.DataFrame:
    value = _get(obj, name, None)
    if isinstance(value, pd.DataFrame):
        return value
    if value is None:
        return pd.DataFrame()
    try:
        return pd.DataFrame(value)
    except Exception:
        return pd.DataFrame()


def _number(value: Any, default: float = 0.0) -> float:
    try:
        x = float(value)
        return x if math.isfinite(x) else float(default)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _mean(series) -> float:
    s = pd.to_numeric(pd.Series(series), errors="coerce").dropna()
    return _number(s.mean()) if not s.empty else 0.0


def compute_all_kpis(data, m3, m1, m2) -> dict[str, float]:
    """Calcule un dictionnaire stable de KPIs à partir des données et solveurs."""
    params = _get(data, "params", {}) or {}
    if not isinstance(params, dict):
        params = {}

    services = _df(data, "services_df")
    equipements = _df(data, "equipements_df")
    personnel = _df(data, "personnel_df")

    planning_blocs = _df(m1, "planning_blocs_df")
    planning_staff = _df(m1, "planning_staff_df")
    stocks = _df(m2, "stocks_df")
    commandes = _df(m2, "commandes_df")
    interventions_non_planifiees = _get(m1, "interventions_non_planifiees", []) or []
    heures_par_staff = _get(m1, "heures_par_staff", {}) or {}
    patients = _get(m3, "patients_par_service", {}) or {}
    budget_service = _get(m3, "budget_par_service", {}) or {}

    n_blocs = _number(params.get("n_bloc_rooms", params.get("nombre_blocs", 4)), 4.0)
    # Référentiel M1 : 56 créneaux de jour par salle sur les 4 semaines.
    occupation_blocs = 100.0 * len(planning_blocs) / (n_blocs * 56.0) if n_blocs > 0 else 0.0

    total_interventions = len(planning_blocs) + len(interventions_non_planifiees)
    taux_planification = 100.0 * len(planning_blocs) / total_interventions if total_interventions else 0.0

    staff_hours = []
    if isinstance(heures_par_staff, dict):
        staff_hours = [_number(v) for v in heures_par_staff.values()]
    if not staff_hours and not planning_staff.empty and "staff_id" in planning_staff.columns:
        if "duree_h" in planning_staff.columns:
            staff_hours = [
                _number(v) for v in planning_staff.groupby("staff_id")["duree_h"].sum().tolist()
            ]
    if not staff_hours and not personnel.empty and "staff_id" in personnel.columns:
        staff_hours = [0.0] * personnel["staff_id"].nunique()
    equite = float(np.std(staff_hours)) if staff_hours else 0.0

    patients_total = sum(_number(v) for v in patients.values()) if isinstance(patients, dict) else 0.0
    budget_total_service = sum(_number(v) for v in budget_service.values()) if isinstance(budget_service, dict) else 0.0
    budget_pharma = _number(_get(m3, "budget_pharma", 0.0))
    budget_total = _number(params.get("budget_total_mensuel", 0.0))
    taux_budget = 100.0 * (budget_total_service + budget_pharma) / budget_total if budget_total > 0 else 0.0

    equip_hours = _df(m3, "heures_equipements_df")
    heures_allouees = _number(
        pd.to_numeric(equip_hours.get("heures_allouees", pd.Series(dtype=float)), errors="coerce").fillna(0).sum()
    )
    capacite_equipements = _number(
        pd.to_numeric(equipements.get("heures_dispo_mois", pd.Series(dtype=float)), errors="coerce").fillna(0).sum()
    )
    utilisation_equipements = 100.0 * heures_allouees / capacite_equipements if capacite_equipements > 0 else 0.0

    ruptures = 0.0
    perimes = 0.0
    if not stocks.empty:
        ruptures = _number(pd.to_numeric(stocks.get("rupture", pd.Series(dtype=float)), errors="coerce").fillna(0).sum())
        perimes = _number(pd.to_numeric(stocks.get("perime", pd.Series(dtype=float)), errors="coerce").fillna(0).sum())
    nb_commandes = float(len(commandes)) if not commandes.empty else 0.0

    # Nombre de produits suivis, avec protection contre les colonnes absentes.
    produits = _df(data, "produits_df")
    nb_produits = float(produits["prod_id"].nunique()) if "prod_id" in produits.columns else 0.0
    nb_alertes = float(len(_get(m2, "alertes_rupture", []) or []))

    kpis = {
        "Occupation des blocs (%)": occupation_blocs,
        "Interventions planifiées (%)": taux_planification,
        "Écart-type des heures par membre du personnel (h)": equite,
        "Patients pris en charge (patients)": patients_total,
        "Budget total alloué (%)": taux_budget,
        "Utilisation des équipements (%)": utilisation_equipements,
        "Heures équipements allouées (h)": heures_allouees,
        "Nombre de ruptures de stock (unités)": ruptures,
        "Quantité périmée (unités)": perimes,
        "Nombre de commandes (commandes)": nb_commandes,
        "Nombre d'alertes de rupture (alertes)": nb_alertes,
        "Produits suivis (produits)": nb_produits,
    }
    return {str(k): _number(v) for k, v in kpis.items()}
