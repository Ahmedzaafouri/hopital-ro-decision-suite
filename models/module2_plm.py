"""
Module 2 : Gestion des stocks périssables (Sang & Médicaments critiques).
Modélisation en Programmation Linéaire en nombres Mixtes (PLM) avec Gurobi.
Propriétaire : Membre 4
"""

from __future__ import annotations

import time
from typing import Dict, List, Tuple

import gurobipy as gp
from gurobipy import GRB
import pandas as pd

from core.schemas import HospitalData, Module2Result, ScenarioConfig


def _extract_parameters(
    data: HospitalData,
    config: ScenarioConfig,
    demande_hebdo_df: pd.DataFrame,
) -> dict:
    """Extrait et valide dynamiquement les paramètres depuis HospitalData et ScenarioConfig."""
    params = data.params or {}
    horizon = int(params.get("horizon_semaines", 4))
    semaines = list(range(1, horizon + 1))

    cap_froid = float(params.get("capacite_chambre_froide", 500.0))
    pen_sub_defaut = float(params.get("penalite_substitution_sang", 25.0))
    pen_rup_defaut = float(params.get("penalite_rupture_stock", 5000.0))
    pen_budget = float(params.get("penalite_depassement_budget", 10000.0))

    produits_df = data.produits_df.copy()
    produits = produits_df["prod_id"].tolist()

    # Dictionnaires indexés par prod_id
    duree_vie: Dict[str, int] = {}
    cout_fixe: Dict[str, float] = {}
    cout_achat: Dict[str, float] = {}
    cout_stock: Dict[str, float] = {}
    pen_peremp: Dict[str, float] = {}
    pen_rupture: Dict[str, float] = {}
    volume: Dict[str, float] = {}
    stock_sec: Dict[str, float] = {}
    stock_init: Dict[str, float] = {}

    for _, row in produits_df.iterrows():
        pid = str(row["prod_id"])
        duree_vie[pid] = max(1, int(row["duree_vie_semaines"]))
        cout_fixe[pid] = float(row["cout_fixe_livraison"]) * float(config.facteur_cout_livraison)
        cout_achat[pid] = float(row["cout_unitaire"])
        cout_stock[pid] = float(row["cout_stockage"])
        pen_peremp[pid] = float(row["penalite_peremption"])
        pen_rupture[pid] = float(row["penalite_rupture"]) if "penalite_rupture" in row and pd.notna(row["penalite_rupture"]) else pen_rup_defaut
        volume[pid] = float(row["volume_unitaire"])
        stock_sec[pid] = float(row["stock_securite"])
        stock_init[pid] = float(row["stock_initial_age1"])

    # Demande hebdomadaire D[p, w]
    demande: Dict[Tuple[str, int], float] = {(p, w): 0.0 for p in produits for w in semaines}
    if demande_hebdo_df is not None and not demande_hebdo_df.empty:
        for _, row in demande_hebdo_df.iterrows():
            pid = str(row["prod_id"])
            w = int(row["semaine"])
            if (pid, w) in demande:
                demande[(pid, w)] += max(0.0, float(row["demande"]))

    # Matrice de compatibilité sanguine et pénalités de substitution
    # Par défaut, chaque produit est compatible avec lui-même sans pénalité
    compat_pairs: List[Tuple[str, str]] = [(p, p) for p in produits]
    pen_sub: Dict[Tuple[str, str], float] = {(p, p): 0.0 for p in produits}

    if data.compatibilite_sang_df is not None and not data.compatibilite_sang_df.empty:
        for _, row in data.compatibilite_sang_df.iterrows():
            p_don = str(row["prod_donneur"])
            p_rec = str(row["prod_receveur"])
            is_comp = int(row["compatible"]) == 1
            if is_comp and p_don in produits and p_rec in produits:
                if (p_don, p_rec) not in pen_sub:
                    compat_pairs.append((p_don, p_rec))
                if p_don == p_rec:
                    pen_sub[(p_don, p_rec)] = 0.0
                else:
                    raw_pen = row.get("penalite_sub", pen_sub_defaut)
                    pen_sub[(p_don, p_rec)] = float(raw_pen) if pd.notna(raw_pen) else pen_sub_defaut

    # Bornes Big-M serrées par produit : demande totale sur l'horizon + stock de sécurité
    # (en tenant compte qu'un donneur universel comme O- peut couvrir la demande des receveurs compatibles)
    receveurs_par_donneur: Dict[str, List[str]] = {p: [] for p in produits}
    for p_don, p_rec in compat_pairs:
        receveurs_par_donneur[p_don].append(p_rec)

    big_m: Dict[str, float] = {}
    for p in produits:
        demande_max_couverte = sum(
            demande[(p_rec, w)]
            for p_rec in receveurs_par_donneur[p]
            for w in semaines
        )
        big_m[p] = max(1.0, demande_max_couverte + stock_sec[p])

    return {
        "semaines": semaines,
        "produits": produits,
        "duree_vie": duree_vie,
        "cout_fixe": cout_fixe,
        "cout_achat": cout_achat,
        "cout_stock": cout_stock,
        "pen_peremp": pen_peremp,
        "pen_rupture": pen_rupture,
        "pen_sub": pen_sub,
        "pen_budget": pen_budget,
        "volume": volume,
        "stock_sec": stock_sec,
        "stock_init": stock_init,
        "demande": demande,
        "compat_pairs": compat_pairs,
        "big_m": big_m,
        "cap_froid": cap_froid,
    }


def _build_variables(model: gp.Model, p_data: dict) -> dict:
    """Crée les variables de décision du modèle PLM."""
    produits = p_data["produits"]
    semaines = p_data["semaines"]
    duree_vie = p_data["duree_vie"]
    compat_pairs = p_data["compat_pairs"]

    z = model.addVars(produits, semaines, vtype=GRB.BINARY, name="z")
    q = model.addVars(produits, semaines, lb=0.0, vtype=GRB.CONTINUOUS, name="q")
    L = model.addVars(produits, semaines, lb=0.0, vtype=GRB.CONTINUOUS, name="L")
    R = model.addVars(produits, semaines, lb=0.0, vtype=GRB.CONTINUOUS, name="R")
    slack_budget = model.addVar(lb=0.0, vtype=GRB.CONTINUOUS, name="slack_budget")

    # Stock par produit, tranche d'âge a in {1..A_p}, semaine w in {1..W}
    I_keys = [(p, a, w) for p in produits for a in range(1, duree_vie[p] + 1) for w in semaines]
    I = model.addVars(I_keys, lb=0.0, vtype=GRB.CONTINUOUS, name="I")

    # Consommation/substitution u[p_don, p_rec, a, w]
    u_keys = [
        (p_don, p_rec, a, w)
        for (p_don, p_rec) in compat_pairs
        for a in range(1, duree_vie[p_don] + 1)
        for w in semaines
    ]
    u = model.addVars(u_keys, lb=0.0, vtype=GRB.CONTINUOUS, name="u")

    return {"z": z, "q": q, "I": I, "u": u, "L": L, "R": R, "slack_budget": slack_budget}


def _add_constraints(
    model: gp.Model,
    vars_dict: dict,
    p_data: dict,
    budget_pharma_max: float,
) -> None:
    """Ajoute l'ensemble des contraintes opérationnelles, logistiques et budgétaires."""
    produits = p_data["produits"]
    semaines = p_data["semaines"]
    duree_vie = p_data["duree_vie"]
    compat_pairs = p_data["compat_pairs"]
    stock_init = p_data["stock_init"]
    stock_sec = p_data["stock_sec"]
    demande = p_data["demande"]
    big_m = p_data["big_m"]
    volume = p_data["volume"]
    cap_froid = p_data["cap_froid"]
    cout_fixe = p_data["cout_fixe"]
    cout_achat = p_data["cout_achat"]

    z = vars_dict["z"]
    q = vars_dict["q"]
    I = vars_dict["I"]
    u = vars_dict["u"]
    L = vars_dict["L"]
    R = vars_dict["R"]
    slack_budget = vars_dict["slack_budget"]

    receveurs_par_donneur: Dict[str, List[str]] = {p: [] for p in produits}
    donneurs_par_receveur: Dict[str, List[str]] = {p: [] for p in produits}
    for p_don, p_rec in compat_pairs:
        receveurs_par_donneur[p_don].append(p_rec)
        donneurs_par_receveur[p_rec].append(p_don)

    for w in semaines:
        for p in produits:
            A_p = duree_vie[p]

            # A. Flux neuf (âge 1) : entrées par commande q[p,w] - sorties consommées d'âge 1
            conso_age1 = gp.quicksum(u[p, p_rec, 1, w] for p_rec in receveurs_par_donneur[p])
            model.addConstr(
                I[p, 1, w] == q[p, w] - conso_age1,
                name=f"ct_flux_neuf[{p},{w}]",
            )

            # B. Vieillissement (âges 2 à A_p)
            for a in range(2, A_p + 1):
                if w == 1:
                    stock_prev = stock_init[p] if a == 2 else 0.0
                else:
                    stock_prev = I[p, a - 1, w - 1]

                conso_age_a = gp.quicksum(u[p, p_rec, a, w] for p_rec in receveurs_par_donneur[p])
                model.addConstr(
                    I[p, a, w] == stock_prev - conso_age_a,
                    name=f"ct_vieillissement[{p},{a},{w}]",
                )

            # C. Péremption : les unités atteignant l'âge maximal A_p en fin de semaine expirent
            model.addConstr(
                L[p, w] == I[p, A_p, w],
                name=f"ct_peremption[{p},{w}]",
            )

            # D. Satisfaction de la demande (directe + substitutions compatibles + rupture)
            appro_rec = gp.quicksum(
                u[p_don, p, a, w]
                for p_don in donneurs_par_receveur[p]
                for a in range(1, duree_vie[p_don] + 1)
            )
            model.addConstr(
                appro_rec + R[p, w] == demande[(p, w)],
                name=f"ct_demande[{p},{w}]",
            )

            # F. Stock de sécurité (uniquement sur les unités encore utilisables la semaine suivante)
            if A_p >= 2 and stock_sec[p] > 0:
                stock_utilisable = gp.quicksum(I[p, a, w] for a in range(1, A_p))
                model.addConstr(
                    stock_utilisable >= stock_sec[p],
                    name=f"ct_stock_securite[{p},{w}]",
                )

            # H. Couplage Big-M serré commande / livraison
            model.addConstr(
                q[p, w] <= big_m[p] * z[p, w],
                name=f"ct_big_m[{p},{w}]",
            )

        # G. Capacité de la chambre froide en fin de semaine w
        volume_total_w = gp.quicksum(
            volume[p] * I[p, a, w]
            for p in produits
            for a in range(1, duree_vie[p] + 1)
        )
        model.addConstr(
            volume_total_w <= cap_froid,
            name=f"ct_chambre_froide[{w}]",
        )

    # I. Plafond budgétaire pharmaceutique transmis par le Module 3 (avec slack pénalisé)
    depenses_pharma = gp.quicksum(
        cout_fixe[p] * z[p, w] + cout_achat[p] * q[p, w]
        for p in produits
        for w in semaines
    )
    model.addConstr(
        depenses_pharma <= max(0.0, float(budget_pharma_max)) + slack_budget,
        name="ct_budget_pharma",
    )


def _build_objective(model: gp.Model, vars_dict: dict, p_data: dict) -> dict:
    """Construit la fonction objectif et retourne les expressions linéaires par poste de coût."""
    produits = p_data["produits"]
    semaines = p_data["semaines"]
    duree_vie = p_data["duree_vie"]
    compat_pairs = p_data["compat_pairs"]

    z = vars_dict["z"]
    q = vars_dict["q"]
    I = vars_dict["I"]
    u = vars_dict["u"]
    L = vars_dict["L"]
    R = vars_dict["R"]
    slack_budget = vars_dict["slack_budget"]

    expr_fixes = gp.quicksum(p_data["cout_fixe"][p] * z[p, w] for p in produits for w in semaines)
    expr_achats = gp.quicksum(p_data["cout_achat"][p] * q[p, w] for p in produits for w in semaines)
    expr_stockage = gp.quicksum(
        p_data["cout_stock"][p] * I[p, a, w]
        for p in produits
        for a in range(1, duree_vie[p] + 1)
        for w in semaines
    )
    expr_peremption = gp.quicksum(p_data["pen_peremp"][p] * L[p, w] for p in produits for w in semaines)
    expr_rupture = gp.quicksum(p_data["pen_rupture"][p] * R[p, w] for p in produits for w in semaines)
    expr_substitution = gp.quicksum(
        p_data["pen_sub"][(p_don, p_rec)] * u[p_don, p_rec, a, w]
        for (p_don, p_rec) in compat_pairs
        if p_don != p_rec
        for a in range(1, duree_vie[p_don] + 1)
        for w in semaines
    )
    expr_pen_budget = p_data["pen_budget"] * slack_budget

    total_obj = (
        expr_fixes
        + expr_achats
        + expr_stockage
        + expr_peremption
        + expr_rupture
        + expr_substitution
        + expr_pen_budget
    )
    model.setObjective(total_obj, GRB.MINIMIZE)

    return {
        "fixes": expr_fixes,
        "achats": expr_achats,
        "stockage": expr_stockage,
        "peremption": expr_peremption,
        "rupture": expr_rupture,
        "substitution": expr_substitution,
        "depassement_budget": expr_pen_budget,
    }


def _map_gurobi_status(status_code: int, sol_count: int) -> str:
    """Convertit le code statut Gurobi vers les chaînes officielles du projet."""
    if status_code == GRB.OPTIMAL:
        return "OPTIMAL"
    if status_code == GRB.TIME_LIMIT:
        return "SUBOPTIMAL" if sol_count > 0 else "TIME_LIMIT"
    if status_code == GRB.INFEASIBLE:
        return "INFEASIBLE"
    if status_code == GRB.UNBOUNDED:
        return "UNBOUNDED"
    if status_code == GRB.INF_OR_UNBD:
        return "INF_OR_UNBD"
    return f"STATUS_{status_code}"


def _extract_results(
    model: gp.Model,
    vars_dict: dict,
    cost_exprs: dict,
    p_data: dict,
    solve_time: float,
) -> Module2Result:
    """Extrait proprement la solution Gurobi et construit le Module2Result officiel."""
    status_str = _map_gurobi_status(model.Status, model.SolCount)

    empty_cmd = pd.DataFrame(
        columns=["prod_id", "semaine", "commande_declenchee", "quantite_commandee"]
    )
    empty_stocks = pd.DataFrame(
        columns=["prod_id", "semaine", "age", "stock_fin", "perime", "rupture", "demande"]
    )
    empty_subs = pd.DataFrame(
        columns=["semaine", "prod_donneur", "prod_receveur", "quantite"]
    )

    if model.SolCount == 0:
        return Module2Result(
            status=status_str,
            solve_time_sec=round(solve_time, 4),
            mip_gap=1.0,
            cout_total=0.0,
            decomposition_couts={k: 0.0 for k in cost_exprs},
            commandes_df=empty_cmd,
            stocks_df=empty_stocks,
            substitutions_df=empty_subs,
            alertes_rupture=[],
        )

    produits = p_data["produits"]
    semaines = p_data["semaines"]
    duree_vie = p_data["duree_vie"]
    compat_pairs = p_data["compat_pairs"]
    demande = p_data["demande"]

    z = vars_dict["z"]
    q = vars_dict["q"]
    I = vars_dict["I"]
    u = vars_dict["u"]
    L = vars_dict["L"]
    R = vars_dict["R"]

    # 1. Commandes
    cmd_rows = []
    for p in produits:
        for w in semaines:
            z_val = int(round(z[p, w].X))
            q_val = round(float(q[p, w].X), 4)
            cmd_rows.append(
                {
                    "prod_id": p,
                    "semaine": w,
                    "commande_declenchee": z_val,
                    "quantite_commandee": q_val,
                }
            )
    commandes_df = pd.DataFrame(cmd_rows)

    # 2. Stocks par âge, péremptions et ruptures
    stock_rows = []
    for p in produits:
        A_p = duree_vie[p]
        for w in semaines:
            per_val = round(float(L[p, w].X), 4)
            rup_val = round(float(R[p, w].X), 4)
            dem_val = round(float(demande[(p, w)]), 4)
            for a in range(1, A_p + 1):
                st_val = round(float(I[p, a, w].X), 4)
                stock_rows.append(
                    {
                        "prod_id": p,
                        "semaine": w,
                        "age": a,
                        "stock_fin": st_val,
                        "perime": per_val if a == A_p else 0.0,
                        "rupture": rup_val if a == 1 else 0.0,
                        "demande": dem_val if a == 1 else 0.0,
                    }
                )
    stocks_df = pd.DataFrame(stock_rows)

    # 3. Substitutions utilisées
    sub_rows = []
    for w in semaines:
        for p_don, p_rec in compat_pairs:
            if p_don == p_rec:
                continue
            qty_sub = sum(
                float(u[p_don, p_rec, a, w].X)
                for a in range(1, duree_vie[p_don] + 1)
            )
            if qty_sub > 1e-4:
                sub_rows.append(
                    {
                        "semaine": w,
                        "prod_donneur": p_don,
                        "prod_receveur": p_rec,
                        "quantite": round(qty_sub, 4),
                    }
                )
    substitutions_df = pd.DataFrame(sub_rows) if sub_rows else empty_subs

    # 4. Alertes de rupture
    alertes_rupture: List[str] = []
    for w in semaines:
        for p in produits:
            rup_val = float(R[p, w].X)
            if rup_val > 1e-4:
                alertes_rupture.append(
                    f"Rupture {p} - semaine {w} : {rup_val:.2f} unités manquantes"
                )

    decomposition_couts = {
        k: round(float(expr.getValue()), 4) for k, expr in cost_exprs.items()
    }
    mip_gap = float(model.MIPGap) if model.IsMIP else 0.0

    return Module2Result(
        status=status_str,
        solve_time_sec=round(solve_time, 4),
        mip_gap=round(mip_gap, 6),
        cout_total=round(float(model.ObjVal), 4),
        decomposition_couts=decomposition_couts,
        commandes_df=commandes_df,
        stocks_df=stocks_df,
        substitutions_df=substitutions_df,
        alertes_rupture=alertes_rupture,
    )


def solve_module2_plm(
    data: HospitalData,
    config: ScenarioConfig,
    demande_hebdo_df: pd.DataFrame,
    budget_pharma_max: float,
) -> Module2Result:
    """
    Résout le problème de gestion des stocks périssables (PLM) sur l'horizon hebdomadaire.

    Args:
        data: Données hospitalières validées (produits, compatibilité sang, paramètres).
        config: Configuration du scénario courant (facteurs de coûts, limites solveur).
        demande_hebdo_df: Demande hebdomadaire calculée par le pipeline [prod_id, semaine, demande].
        budget_pharma_max: Enveloppe budgétaire allouée par le Module 3.

    Returns:
        Module2Result contenant l'état de résolution, les coûts, commandes, stocks et alertes.
    """
    t_start = time.perf_counter()

    p_data = _extract_parameters(data, config, demande_hebdo_df)

    env = gp.Env(empty=True)
    env.setParam("OutputFlag", 0)
    env.start()

    model = gp.Model("Module2_Stocks_Perissables_PLM", env=env)
    model.setParam("TimeLimit", float(config.time_limit_sec))
    model.setParam("MIPGap", float(config.mip_gap))

    vars_dict = _build_variables(model, p_data)
    _add_constraints(model, vars_dict, p_data, budget_pharma_max)
    cost_exprs = _build_objective(model, vars_dict, p_data)

    model.optimize()
    solve_time = time.perf_counter() - t_start

    result = _extract_results(model, vars_dict, cost_exprs, p_data, solve_time)

    model.dispose()
    env.dispose()

    return result