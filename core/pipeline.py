"""core/pipeline.py - Orchestrateur M3 -> M1 -> M2 (+ boucle de rétroaction).

Implémente les 4 liens de couplage de la section 3.2 :

  Lien 1 (M3 -> M1) : N_chir = min(|K_dispo|, floor(p*_CHIR)) ; sélection des
                      N_chir interventions les plus prioritaires (puis ordre CSV).
  Lien 2 (M3 -> M2) : B*_pharma devient le second membre budgétaire de M2.
  Lien 3 (M1+M3 -> M2) : D_{p,w} = sum_k beta_{p,k} y*_{k,w} + sum_s delta_{p,s} p*_s / H.
  Lien 4 (M2 -> M1) : si rupture et option activée, M1 est relancé en bloquant
                      les chirurgies électives des semaines en rupture, puis M2.

IMPORTANT : aucun import de gurobipy / models.module* au niveau du fichier
(l'IHM doit pouvoir importer ce module en mode mock, sans licence Gurobi).
"""
from __future__ import annotations

import math
import time
from typing import Callable, List, Optional

import pandas as pd

from core.kpi_calculator import compute_all_kpis
from core.schemas import HospitalData, PipelineResult, ScenarioConfig

DEMANDE_COLUMNS = ["prod_id", "semaine", "demande"]
ProgressFn = Optional[Callable[[float, str], None]]


# ----------------------------------------------------------------- Lien 1
def surgery_service_id(data: HospitalData) -> str:
    return str((data.params or {}).get("service_chirurgie", "CHIR"))


def compute_n_chir(patients_chir: float, n_disponibles: int) -> int:
    """N_chir = min(|K_dispo|, floor(p*_CHIR)) (tolérance 1e-9 : M3 est continu)."""
    p = max(0.0, float(patients_chir))
    return int(min(int(n_disponibles), math.floor(p + 1e-9)))


def select_interventions_cibles(data: HospitalData, n_chir: int) -> pd.DataFrame:
    """Les n_chir actes les plus prioritaires (tri stable : priorité desc. puis ordre CSV)."""
    df = data.interventions_df.reset_index(drop=True)
    n = max(0, min(int(n_chir), len(df)))
    return (
        df.sort_values("priorite", ascending=False, kind="mergesort")
        .head(n)
        .reset_index(drop=True)
    )


# ----------------------------------------------------------------- Lien 3
def compute_weekly_demand(data: HospitalData, m3, m1) -> pd.DataFrame:
    """D_{p,w} = actes planifiés par M1 (beta) + routine des services (delta * p*_s / H)."""
    horizon = int((data.params or {}).get("horizon_semaines", 4))
    produits = [str(p) for p in data.produits_df["prod_id"]]
    demande = {(p, w): 0.0 for p in produits for w in range(1, horizon + 1)}

    # 1) Part chirurgicale : beta_{p,k} pour chaque acte planifié en semaine w
    ca = data.consommation_actes_df
    plan = getattr(m1, "planning_blocs_df", pd.DataFrame())
    if ca is not None and not ca.empty and isinstance(plan, pd.DataFrame) and not plan.empty:
        key = "acte_id" if "acte_id" in ca.columns else "type_acte"
        beta = {}
        for r in ca.itertuples(index=False):
            beta.setdefault(str(getattr(r, key)), []).append((str(r.prod_id), float(r.quantite_par_acte)))
        for r in plan.itertuples(index=False):
            k = str(getattr(r, key)) if key in plan.columns else None
            for p, q in beta.get(k, []):
                w = int(r.semaine)
                if (p, w) in demande:
                    demande[p, w] += q

    # 2) Part routine : delta_{p,s} * p*_s / H (lissée sur l'horizon)
    cs = data.consommation_services_df
    patients = getattr(m3, "patients_par_service", {}) or {}
    if cs is not None and not cs.empty:
        for r in cs.itertuples(index=False):
            p, s = str(r.prod_id), str(r.service_id)
            hebdo = float(r.quantite_par_patient) * float(patients.get(s, 0.0)) / horizon
            for w in range(1, horizon + 1):
                if (p, w) in demande:
                    demande[p, w] += hebdo

    return pd.DataFrame(
        [{"prod_id": p, "semaine": w, "demande": round(v, 6)} for (p, w), v in demande.items()],
        columns=DEMANDE_COLUMNS,
    )


# ----------------------------------------------------------------- Lien 4
def surgical_products(data: HospitalData) -> set:
    """Produits consommés au bloc (beta > 0) : les seuls qu'un report de chirurgie soulage."""
    ca = data.consommation_actes_df
    if ca is None or ca.empty:
        return set()
    return set(ca.loc[pd.to_numeric(ca["quantite_par_acte"]) > 0, "prod_id"].astype(str))


def rupture_weeks(m2, products: Optional[set] = None) -> List[int]:
    """Semaines où R*_{p,w} > 0 (restreint à `products` si fourni)."""
    stocks = getattr(m2, "stocks_df", pd.DataFrame())
    if not isinstance(stocks, pd.DataFrame) or stocks.empty:
        return []
    if products is not None:
        stocks = stocks[stocks["prod_id"].astype(str).isin(products)]
    per_week = stocks.groupby("semaine")["rupture"].sum()
    return sorted(int(w) for w, v in per_week.items() if float(v) > 1e-4)


def total_rupture(m2) -> float:
    stocks = getattr(m2, "stocks_df", pd.DataFrame())
    if not isinstance(stocks, pd.DataFrame) or stocks.empty:
        return 0.0
    return float(stocks["rupture"].sum())


# ----------------------------------------------------------------- Orchestration
def _solvers(use_mock: bool):
    if use_mock:
        from models import mocks

        return mocks.solve_module3_mock, mocks.solve_module1_mock, mocks.solve_module2_mock
    from models.module1_plne import solve_module1_plne
    from models.module2_plm import solve_module2_plm
    from models.module3_pl import solve_module3_pl

    return solve_module3_pl, solve_module1_plne, solve_module2_plm


def run_full_pipeline(
    data: HospitalData,
    config: ScenarioConfig,
    use_mock: bool = False,
    progress: ProgressFn = None,
) -> PipelineResult:
    """Exécute la chaîne complète et renvoie un PipelineResult toujours complet."""
    t0 = time.perf_counter()
    logs: List[str] = []

    def step(frac: float, msg: str) -> None:
        logs.append(msg)
        if progress is not None:
            progress(frac, msg)

    solve_m3, solve_m1, solve_m2 = _solvers(use_mock)
    mode = "MOCK (simulation rapide)" if use_mock else "solveurs réels"
    step(0.02, f"Scénario « {config.nom_scenario} » - mode {mode}")

    # [1] Module 3 - PL
    step(0.05, "[M3] Allocation budgets & équipements (PL)...")
    m3 = solve_m3(data, config)
    step(0.25, f"[M3] {m3.status} en {m3.solve_time_sec:.2f}s - objectif {m3.objective_value:,.1f} "
               f"- B*_pharma = {m3.budget_pharma:,.0f} DT")
    if any(v > 1e-6 for v in m3.slacks_demande_min.values()):
        manque = {k: round(v, 1) for k, v in m3.slacks_demande_min.items() if v > 1e-6}
        step(0.26, f"[M3] ⚠ demande minimale vitale non couverte : {manque}")

    # Lien 1
    sid = surgery_service_id(data)
    p_chir = float(m3.patients_par_service.get(sid, 0.0))
    n_chir = compute_n_chir(p_chir, len(data.interventions_df))
    cibles = select_interventions_cibles(data, n_chir)
    step(0.28, f"[Lien 1] p*_{sid} = {p_chir:.2f} -> N_chir = {n_chir} interventions transmises à M1")

    # [2] Module 1 - PLNE
    step(0.30, "[M1] Affectation blocs & gardes (PLNE)...")
    m1 = solve_m1(data, config, cibles, None)
    step(0.60, f"[M1] {m1.status} en {m1.solve_time_sec:.2f}s - {len(m1.planning_blocs_df)} actes planifiés, "
               f"{len(m1.interventions_non_planifiees)} non planifiés, intérim garde = {m1.slacks_gardes_total}")

    # Liens 2 & 3
    demande = compute_weekly_demand(data, m3, m1)
    step(0.62, f"[Lien 2] Plafond pharmaceutique M2 = {m3.budget_pharma:,.0f} DT")
    step(0.63, f"[Lien 3] Demande hebdomadaire D(p,w) calculée : {demande['demande'].sum():,.1f} unités")

    # [3] Module 2 - PLM
    step(0.65, "[M2] Stocks périssables sang & médicaments (PLM)...")
    m2 = solve_m2(data, config, demande, m3.budget_pharma)
    step(0.85, f"[M2] {m2.status} en {m2.solve_time_sec:.2f}s - coût total {m2.cout_total:,.0f} DT")

    # Lien 4 - boucle de rétroaction
    feedback = False
    blocked: List[int] = []
    weeks = rupture_weeks(m2)
    if weeks:
        r_before = total_rupture(m2)
        step(0.86, f"[Lien 4] ⚠ {r_before:.1f} unités en rupture, semaine(s) {weeks}")
        surg_weeks = rupture_weeks(m2, surgical_products(data))
        if not config.activer_boucle_feedback:
            step(0.87, "[Lien 4] Boucle de rétroaction désactivée : alerte seulement")
        elif not surg_weeks:
            step(0.87, "[Lien 4] Ruptures sur des produits non chirurgicaux : reporter des "
                       "chirurgies n'aiderait pas -> alerte seulement")
        else:
            feedback, blocked = True, surg_weeks
            n_before = len(m1.planning_blocs_df)
            step(0.87, f"[Lien 4] Ré-optimisation : électifs bloqués en semaine(s) {surg_weeks} "
                       "-> M1 puis M2 relancés")
            m1 = solve_m1(data, config, cibles, surg_weeks)
            demande = compute_weekly_demand(data, m3, m1)
            m2 = solve_m2(data, config, demande, m3.budget_pharma)
            step(0.95, f"[Lien 4] Après rétroaction : actes {n_before} -> {len(m1.planning_blocs_df)}, "
                       f"rupture {r_before:.1f} -> {total_rupture(m2):.1f} unités")

    kpis = compute_all_kpis(data, m3, m1, m2, config=config)
    total = time.perf_counter() - t0
    step(1.0, f"Terminé en {total:.1f}s")
    return PipelineResult(
        scenario=config,
        m3=m3,
        m1=m1,
        m2=m2,
        kpis=kpis,
        feedback_triggered=feedback,
        logs=logs,
        demande_hebdo_df=demande,
        interventions_cibles_df=cibles,
        semaines_bloquees=blocked,
        use_mock=use_mock,
        total_time_sec=total,
    )
