"""models/mocks.py - « Mode Simulation Rapide » : résultats approchés SANS Gurobi.

Heuristiques gloutonnes déterministes qui respectent exactement les contrats
Module1Result / Module2Result / Module3Result. Elles servent à :
  * faire tourner l'IHM et la DataViz instantanément (démo, développement) ;
  * tester l'application sur une machine sans gurobipy.
Les valeurs ne sont PAS optimales : utiliser les vrais solveurs pour le rapport.

Pour exercer tous les affichages (exigence 1.7 de docs/integrations_interface.md),
le mock M2 simule un retard de livraison de plaquettes en semaine 3 -> rupture,
alerte et (si l'option est activée) boucle de rétroaction.
"""
from __future__ import annotations

import time
from typing import Dict, List, Optional, Set, Tuple

import pandas as pd

from core.schemas import HospitalData, Module1Result, Module2Result, Module3Result, ScenarioConfig
from models.module1_plne import (
    COLS_PLANNING_BLOCS, COLS_PLANNING_BLOCS_EXTRA, COLS_PLANNING_STAFF, COLS_PLANNING_STAFF_EXTRA,
    ROLE_INFIRMIER, ROLE_MEDECIN, SPEC_ALL, SPEC_INF_BLOC, SPEC_INF_GARDE, TYPE_BLOC, TYPE_GARDE,
    _prepare_instance, slot_bounds, slot_duration, slot_to_day, slot_to_week,
)

MOCK_BACKEND = "mock (heuristique gloutonne)"


# ======================================================================== M3
def solve_module3_mock(data: HospitalData, config: ScenarioConfig) -> Module3Result:
    t0 = time.perf_counter()
    sv = data.services_df.copy()
    eq = data.equipements_df.copy()
    fd = config.facteur_demande_services or {}
    fe = config.facteur_dispo_equipements or {}
    budget = float(data.params["budget_total_mensuel"]) * float(config.facteur_budget)
    cap = {str(r.equip_id): float(r.heures_dispo_mois) * float(fe.get(str(r.equip_id), 1.0)) for r in eq.itertuples()}
    eids = list(cap)

    sids = [str(s) for s in sv["service_id"]]
    row = {str(r["service_id"]): r for _, r in sv.iterrows()}
    unit = {s: float(row[s]["cout_patient"]) + float(row[s]["cout_pharma_patient"]) for s in sids}
    need = {(e, s): float(row[s].get(f"besoin_{e}_h", 0.0)) for e in eids for s in sids}
    dmin = {s: float(row[s]["demande_min"]) * float(fd.get(s, 1.0)) for s in sids}
    dmax = {s: float(row[s]["demande_max"]) * float(fd.get(s, 1.0)) for s in sids}

    p = {s: 0.0 for s in sids}

    def room(s: str) -> float:
        lim = (budget - sum(unit[x] * p[x] for x in sids)) / unit[s] if unit[s] > 0 else 1e9
        for e in eids:
            if need[e, s] > 0:
                lim = min(lim, (cap[e] - sum(need[e, x] * p[x] for x in sids)) / need[e, s])
        return max(0.0, lim)

    for s in sids:  # 1) seuils vitaux
        p[s] = min(dmin[s], room(s))
    for s in sorted(sids, key=lambda x: -float(row[x]["poids_priorite"]) / unit[x]):  # 2) glouton w/coût
        p[s] += min(dmax[s] - p[s], room(s))

    budgets = {s: float(row[s]["cout_patient"]) * p[s] for s in sids}
    pharma = sum(float(row[s]["cout_pharma_patient"]) * p[s] for s in sids)
    hours = pd.DataFrame(
        [{"equip_id": e, "service_id": s, "heures_allouees": need[e, s] * p[s]} for e in eids for s in sids],
        columns=["equip_id", "service_id", "heures_allouees"],
    )
    best = max((float(row[s]["poids_priorite"]) / unit[s] for s in sids if p[s] < dmax[s] - 1e-6), default=0.0)
    duals = {"budget_global": best}
    for e in eids:
        used = float(hours.loc[hours.equip_id == e, "heures_allouees"].sum())
        duals[e] = 0.5 if used >= cap[e] - 1e-6 else 0.0
    obj = sum(float(row[s]["poids_priorite"]) * p[s] for s in sids)
    return Module3Result(
        status="OPTIMAL", solve_time_sec=time.perf_counter() - t0, objective_value=obj,
        patients_par_service=p, budget_par_service=budgets, budget_pharma=pharma,
        heures_equipements_df=hours, prix_duaux=duals,
        slacks_demande_min={s: max(0.0, dmin[s] - p[s]) for s in sids},
        iis_constraints=[], solver_backend=MOCK_BACKEND,
    )


# ======================================================================== M1
def solve_module1_mock(
    data: HospitalData,
    config: ScenarioConfig,
    interventions_cibles_df: Optional[pd.DataFrame],
    semaines_bloquees_electif: Optional[List[int]] = None,
) -> Module1Result:
    t0 = time.perf_counter()
    inst = _prepare_instance(data, config, interventions_cibles_df, semaines_bloquees_electif)
    staff = inst.staff
    busy: Set[Tuple[str, int]] = set()
    night_garde: Set[Tuple[str, int]] = set()
    hours: Dict[str, float] = {s: 0.0 for s in staff}
    rows_staff: List[dict] = []
    type_by_room = {r.salle_id: r.type_salle for r in inst.rooms}

    def free(sid: str, t: int, night_shift: bool = False) -> bool:
        """Disponible, sans dépasser H_max, et repos post-garde de nuit respecté
        dans les deux sens (créneaux affectés dans un ordre non chronologique)."""
        s = staff[sid]
        return ((sid, t) not in busy and (sid, t - 1) not in night_garde
                and not (night_shift and (sid, t + 1) in busy)
                and slot_to_day(t) not in s.indispo and hours[sid] + slot_duration(t) <= s.hmax + 1e-9)

    def assign(sid: str, room: str, t: int) -> None:
        busy.add((sid, t))
        hours[sid] += slot_duration(t)
        if t % 3 == 2 and type_by_room.get(room) == TYPE_GARDE:
            night_garde.add((sid, t))
        s = staff[sid]
        d, f = slot_bounds(t, inst.ref_date)
        rows_staff.append(dict(staff_id=sid, nom=s.nom, role=s.role, salle_id=room, creneau_t=t,
                               jour=slot_to_day(t), semaine=slot_to_week(t), duree_h=slot_duration(t),
                               debut_dt=d, fin_dt=f, type_salle=type_by_room.get(room, "")))

    slacks = 0
    gardes = [r for r in inst.rooms if r.type_salle == TYPE_GARDE]
    # Gardes 24h/24. Chaque créneau non couvert coûte la même pénalité : couvrir
    # d'abord les créneaux de jour (6 h) puis les nuits (12 h) minimise l'intérim
    # quand les heures manquent (grève). Le moins chargé est choisi en premier.
    for t in sorted(range(inst.T), key=lambda t: (t % 3 == 2, t)):
        for r in gardes:
            for role, need in ((ROLE_MEDECIN, r.gmin_med), (ROLE_INFIRMIER, r.gmin_inf)):
                pool = [s.staff_id for s in staff.values() if s.role == role and (
                    (role == ROLE_MEDECIN and (r.spec == SPEC_ALL or s.spec == r.spec))
                    or (role == ROLE_INFIRMIER and s.spec == SPEC_INF_GARDE))]
                for _ in range(need):
                    cands = sorted((sid for sid in pool if free(sid, t, t % 3 == 2)), key=lambda x: (hours[x], x))
                    if cands:
                        assign(cands[0], r.salle_id, t)
                    else:
                        slacks += 1

    blocs = [r for r in inst.rooms if r.type_salle == TYPE_BLOC]
    used_room: Set[Tuple[str, int]] = set()
    rows_blocs: List[dict] = []
    done: Set[str] = set()
    for iv in sorted(inst.interventions.values(), key=lambda v: -v.priorite):
        elective = iv.priorite < inst.seuil_urgence
        placed = False
        for t in range(max(0, iv.cmin), min(inst.T - 1, iv.cmax) + 1):
            if placed or t % 3 == 2 or (elective and slot_to_week(t) in inst.blocked_weeks):
                continue
            for r in blocs:
                if r.spec not in (SPEC_ALL, iv.spec) or (r.salle_id, t) in used_room:
                    continue
                surg = sorted((s.staff_id for s in staff.values() if s.role == ROLE_MEDECIN
                               and s.spec == iv.spec and free(s.staff_id, t)), key=lambda x: hours[x])
                nurses = sorted((s.staff_id for s in staff.values() if s.role == ROLE_INFIRMIER
                                 and s.spec == SPEC_INF_BLOC and free(s.staff_id, t)), key=lambda x: hours[x])
                if not surg or len(nurses) < iv.nb_inf:
                    continue
                for sid in [surg[0]] + nurses[: iv.nb_inf]:
                    assign(sid, r.salle_id, t)
                used_room.add((r.salle_id, t))
                d, f = slot_bounds(t, inst.ref_date)
                rows_blocs.append(dict(acte_id=iv.acte_id, type_acte=iv.type_acte, bloc_id=r.salle_id,
                                       creneau_t=t, jour=slot_to_day(t), semaine=slot_to_week(t), debut_dt=d,
                                       fin_dt=f, chirurgien=staff[surg[0]].nom, priorite=iv.priorite,
                                       specialite=iv.spec))
                done.add(iv.acte_id)
                placed = True
                break

    blocs_df = pd.DataFrame(rows_blocs, columns=COLS_PLANNING_BLOCS + COLS_PLANNING_BLOCS_EXTRA)
    staff_df = pd.DataFrame(rows_staff, columns=COLS_PLANNING_STAFF + COLS_PLANNING_STAFF_EXTRA)
    if not blocs_df.empty:
        blocs_df = blocs_df.sort_values(["creneau_t", "bloc_id"]).reset_index(drop=True)
    if not staff_df.empty:
        staff_df = staff_df.sort_values(["creneau_t", "salle_id", "staff_id"]).reset_index(drop=True)
    return Module1Result(
        status="SUBOPTIMAL", solve_time_sec=time.perf_counter() - t0, mip_gap=0.0,
        # Même objectif que le PLNE : 100 r_k y - sum alpha_m x - 5000 slack
        objective_value=float(sum(100 * r["priorite"] for r in rows_blocs)
                              - sum(staff[r["staff_id"]].cout for r in rows_staff) - 5000 * slacks),
        planning_blocs_df=blocs_df, planning_staff_df=staff_df,
        interventions_non_planifiees=[k for k in inst.interventions if k not in done],
        heures_par_staff=hours, slacks_gardes_total=int(slacks), solver_backend=MOCK_BACKEND,
    )


# ======================================================================== M2
def solve_module2_mock(
    data: HospitalData,
    config: ScenarioConfig,
    demande_hebdo_df: pd.DataFrame,
    budget_pharma_max: float,
) -> Module2Result:
    """Politique « lot-pour-lot » FIFO : commander demande + stock de sécurité - stock utilisable."""
    t0 = time.perf_counter()
    H = int(data.params.get("horizon_semaines", 4))
    dem = {(str(r.prod_id), int(r.semaine)): float(r.demande) for r in demande_hebdo_df.itertuples()}
    cmd, stocks, alerts = [], [], []
    costs = {k: 0.0 for k in ("fixes", "achats", "stockage", "peremption", "rupture", "substitution", "depassement_budget")}
    pen_rup = float(data.params.get("penalite_rupture_stock", 5000.0))
    prods = data.produits_df.reset_index(drop=True)
    delayed = str(prods.loc[prods["duree_vie_semaines"].astype(int).idxmin(), "prod_id"]) if len(prods) else None

    for r in prods.itertuples():
        pid, A = str(r.prod_id), max(1, int(r.duree_vie_semaines))
        ages = [0.0] * (A + 1)  # ages[a] = stock d'âge a (1..A)
        if A >= 2:
            ages[1] = float(r.stock_initial_age1)
        fixed = float(r.cout_fixe_livraison) * float(config.facteur_cout_livraison)
        for w in range(1, H + 1):
            if w > 1 or A >= 2:
                ages = [0.0] + [0.0] + ages[1:A]  # vieillissement d'une semaine
            d = dem.get((pid, w), 0.0)
            usable = sum(ages[1:A])
            q = max(0.0, d + (float(r.stock_securite) if A >= 2 else 0.0) - usable)
            if pid == delayed and w == 3 and q > 0:
                q = 0.0  # retard de livraison simulé (démo des alertes)
            z = int(q > 1e-6)
            ages[1] += q
            need = d
            for a in range(A, 0, -1):  # FIFO : on consomme le plus ancien d'abord
                take = min(ages[a], need)
                ages[a] -= take
                need -= take
            rupture = need
            perime = ages[A]
            costs["fixes"] += fixed * z
            costs["achats"] += float(r.cout_unitaire) * q
            costs["stockage"] += float(r.cout_stockage) * sum(ages[1:])
            costs["peremption"] += float(r.penalite_peremption) * perime
            costs["rupture"] += pen_rup * rupture
            cmd.append(dict(prod_id=pid, semaine=w, commande_declenchee=z, quantite_commandee=round(q, 4)))
            for a in range(1, A + 1):
                stocks.append(dict(prod_id=pid, semaine=w, age=a, stock_fin=round(ages[a], 4),
                                   perime=round(perime, 4) if a == A else 0.0,
                                   rupture=round(rupture, 4) if a == 1 else 0.0,
                                   demande=round(d, 4) if a == 1 else 0.0))
            ages[A] = 0.0
            if rupture > 1e-4:
                alerts.append(f"Rupture {pid} - semaine {w} : {rupture:.2f} unités manquantes "
                              f"(simulation mock : retard de livraison)")
    return Module2Result(
        status="SUBOPTIMAL", solve_time_sec=time.perf_counter() - t0, mip_gap=0.0,
        cout_total=sum(costs.values()), decomposition_couts={k: round(v, 4) for k, v in costs.items()},
        commandes_df=pd.DataFrame(cmd, columns=["prod_id", "semaine", "commande_declenchee", "quantite_commandee"]),
        stocks_df=pd.DataFrame(stocks, columns=["prod_id", "semaine", "age", "stock_fin", "perime", "rupture", "demande"]),
        substitutions_df=pd.DataFrame(columns=["semaine", "prod_donneur", "prod_receveur", "quantite"]),
        alertes_rupture=alerts, solver_backend=MOCK_BACKEND,
    )
