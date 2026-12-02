
from __future__ import annotations

import math
import time
from typing import Any

import gurobipy as gp
import pandas as pd
from gurobipy import GRB

from core.schemas import Module3Result
from core.solver import optimize


P_SLACK = 10_000.0
EPS_BUDGET = 1e-6  # DT^-1, tie-breaking cost on allocated budget

SERVICE_COLUMNS = {
    "service_id",
    "cout_patient",
    "cout_pharma_patient",
    "poids_priorite",
    "demande_min",
    "demande_max",
}


def _number(value: Any, field: str, *, minimum: float = 0.0) -> float:
    """Convert a value to a finite float and validate its lower bound."""
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid numeric value for '{field}': {value!r}") from exc

    if not math.isfinite(result) or result < minimum:
        raise ValueError(
            f"'{field}' must be finite and >= {minimum}; received {value!r}"
        )
    return result


def _validate_inputs(data: Any, config: Any) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    float,
]:
    """Validate the columns and values used by Module 3."""
    if data.services_df.empty:
        raise ValueError("services_df must contain at least one service.")

    missing = SERVICE_COLUMNS - set(data.services_df.columns)
    if missing:
        raise ValueError(f"Missing services_df columns: {sorted(missing)}")

    if "equip_id" not in data.equipements_df.columns:
        raise ValueError("equipements_df must contain the 'equip_id' column.")

    if "heures_dispo_mois" not in data.equipements_df.columns:
        raise ValueError(
            "equipements_df must contain 'heures_dispo_mois'."
        )

    services = data.services_df.to_dict(orient="records")
    equipment = data.equipements_df.to_dict(orient="records")

    service_ids = [str(row["service_id"]) for row in services]
    equipment_ids = [str(row["equip_id"]) for row in equipment]

    if len(service_ids) != len(set(service_ids)):
        raise ValueError("Duplicate service_id values found.")
    if len(equipment_ids) != len(set(equipment_ids)):
        raise ValueError("Duplicate equip_id values found.")

    for row in services:
        sid = str(row["service_id"])
        for column in (
            "cout_patient",
            "cout_pharma_patient",
            "poids_priorite",
            "demande_min",
            "demande_max",
        ):
            _number(row[column], f"{sid}.{column}")

        if _number(row["demande_min"], f"{sid}.demande_min") > _number(
            row["demande_max"], f"{sid}.demande_max"
        ):
            raise ValueError(
                f"demande_min exceeds demande_max for service '{sid}'."
            )

    for row in equipment:
        eid = str(row["equip_id"])
        _number(row["heures_dispo_mois"], f"{eid}.heures_dispo_mois")

    params = data.params
    if "budget_total_mensuel" not in params:
        raise ValueError(
            "params must contain 'budget_total_mensuel'."
        )

    total_budget = _number(
        params["budget_total_mensuel"],
        "budget_total_mensuel",
    )

    _number(config.facteur_budget, "facteur_budget")
    return services, equipment, total_budget


def solve_module3_pl(data, config):
    """Solve the Module 3 continuous linear resource-allocation model.

    Returns:
        Module3Result from core.schemas.
    """
    start_time = time.perf_counter()

    services, equipment, base_budget = _validate_inputs(data, config)

    service_ids = [str(row["service_id"]) for row in services]
    equipment_ids = [str(row["equip_id"]) for row in equipment]

    service_data = {
        str(row["service_id"]): row for row in services
    }
    equipment_data = {
        str(row["equip_id"]): row for row in equipment
    }

    # Scenario modifiers.
    total_budget = base_budget * float(config.facteur_budget)

    demand_factors = config.facteur_demande_services or {}
    equipment_factors = config.facteur_dispo_equipements or {}

    demand_min = {}
    demand_max = {}
    for sid in service_ids:
        factor = _number(
            demand_factors.get(sid, 1.0),
            f"facteur_demande_services[{sid}]",
        )
        demand_min[sid] = (
            float(service_data[sid]["demande_min"]) * factor
        )
        demand_max[sid] = (
            float(service_data[sid]["demande_max"]) * factor
        )

    equipment_capacity = {}
    for eid in equipment_ids:
        factor = _number(
            equipment_factors.get(eid, 1.0),
            f"facteur_dispo_equipements[{eid}]",
        )
        equipment_capacity[eid] = (
            float(equipment_data[eid]["heures_dispo_mois"]) * factor
        )

    # Verify the service CSV contains the equipment requirement columns.
    requirement_column = {}
    for eid in equipment_ids:
        column = f"besoin_{eid}_h"
        if column not in data.services_df.columns:
            raise ValueError(
                f"services_df is missing equipment requirement column "
                f"'{column}'."
            )
        requirement_column[eid] = column

    model = gp.Model("Module3_Hospital_Resource_Allocation")
    model.Params.OutputFlag = 0

    # All variables are continuous and non-negative: this is a pure LP.
    p = model.addVars(
        service_ids, lb=0.0, vtype=GRB.CONTINUOUS, name="p"
    )
    b = model.addVars(
        service_ids, lb=0.0, vtype=GRB.CONTINUOUS, name="b"
    )
    slack_min = model.addVars(
        service_ids, lb=0.0, vtype=GRB.CONTINUOUS, name="slack_min"
    )
    b_pharma = model.addVar(
        lb=0.0, vtype=GRB.CONTINUOUS, name="b_pharma"
    )

    equipment_service_pairs = [
        (eid, sid)
        for eid in equipment_ids
        for sid in service_ids
    ]
    u = model.addVars(
        equipment_service_pairs,
        lb=0.0,
        vtype=GRB.CONTINUOUS,
        name="u",
    )

    # Objective: maximize weighted patient coverage and penalize
    # unmet minimum service demand.
    model.setObjective(
        gp.quicksum(
            float(service_data[sid]["poids_priorite"]) * p[sid]
            for sid in service_ids
        )
        - P_SLACK * gp.quicksum(
            slack_min[sid] for sid in service_ids
        )
        # Regularisation: without it, when the budget is not binding the LP may
        # park the unused budget in b_s / b_pharma arbitrarily (degenerate optimum),
        # and an inflated B*_pharma would then be passed to Module 2 (Link 2).
        # EPS_BUDGET is far too small to change patient priorities.
        - EPS_BUDGET * (
            gp.quicksum(b[sid] for sid in service_ids) + b_pharma
        ),
        GRB.MAXIMIZE,
    )

    # 1. Global monthly budget.
    ct_budget_global = model.addConstr(
        gp.quicksum(b[sid] for sid in service_ids) + b_pharma
        <= total_budget,
        name="ct_budget_global",
    )

    # 2. Monthly capacity of each heavy equipment.
    ct_cap_equip = {}
    for eid in equipment_ids:
        ct_cap_equip[eid] = model.addConstr(
            gp.quicksum(u[eid, sid] for sid in service_ids)
            <= equipment_capacity[eid],
            name=f"ct_cap_equip[{eid}]",
        )

    # 3. Service operating cost.
    ct_cout_service = {}
    for sid in service_ids:
        cost = float(service_data[sid]["cout_patient"])
        ct_cout_service[sid] = model.addConstr(
            cost * p[sid] <= b[sid],
            name=f"ct_cout_service[{sid}]",
        )

    # 4. Equipment hours required by each service.
    ct_equip_service = {}
    for eid, sid in equipment_service_pairs:
        requirement = _number(
            service_data[sid][requirement_column[eid]],
            f"{sid}.{requirement_column[eid]}",
        )
        ct_equip_service[eid, sid] = model.addConstr(
            requirement * p[sid] <= u[eid, sid],
            name=f"ct_equip_service[{eid},{sid}]",
        )

    # 5. Pharmaceutical budget must cover estimated consumption.
    ct_pharma_min = model.addConstr(
        b_pharma
        >= gp.quicksum(
            float(service_data[sid]["cout_pharma_patient"]) * p[sid]
            for sid in service_ids
        ),
        name="ct_pharma_min",
    )

    # 6. Minimum and maximum monthly service demand.
    ct_demande_min = {}
    ct_demande_max = {}
    for sid in service_ids:
        ct_demande_min[sid] = model.addConstr(
            p[sid] + slack_min[sid] >= demand_min[sid],
            name=f"ct_demande_min[{sid}]",
        )
        ct_demande_max[sid] = model.addConstr(
            p[sid] <= demand_max[sid],
            name=f"ct_demande_max[{sid}]",
        )

    sol = optimize(model, time_limit=float(config.time_limit_sec))
    status = sol.status
    has_solution = sol.has_solution

    # If infeasible, identify the conflicting named constraints (Gurobi only).
    iis_constraints = []
    if status == "INFEASIBLE" and sol.is_gurobi:
        try:
            model.computeIIS()
            iis_constraints = [
                constr.ConstrName
                for constr in model.getConstrs()
                if constr.IISConstr
            ]
        except gp.GurobiError:
            iis_constraints = []

    def val(var) -> float:
        # Clamp solver round-off (e.g. -1e-12) so results stay non-negative.
        return max(0.0, sol.value(var))

    patients = (
        {sid: val(p[sid]) for sid in service_ids}
        if has_solution else {}
    )
    budgets = (
        {sid: val(b[sid]) for sid in service_ids}
        if has_solution else {}
    )
    slacks = (
        {sid: val(slack_min[sid]) for sid in service_ids}
        if has_solution else {}
    )
    pharma_budget = val(b_pharma) if has_solution else 0.0

    equipment_rows = []
    if has_solution:
        for eid, sid in equipment_service_pairs:
            equipment_rows.append({
                "equip_id": eid,
                "service_id": sid,
                "heures_allouees": val(u[eid, sid]),
            })

    # Dual prices and RHS sensitivity are meaningful for an optimal LP.
    dual_prices = {}
    if status == "OPTIMAL":
        constraints_to_report = {
            "budget_global": ct_budget_global,
            **{
                eid: constraint
                for eid, constraint in ct_cap_equip.items()
            },
        }

        for key, constraint in constraints_to_report.items():
            pi = sol.dual(constraint)
            # abs() < 1e-12 -> 0.0 also removes the "-0.0" artefact.
            dual_prices[key] = 0.0 if pi is None or abs(pi) < 1e-12 else float(pi)
            low, up = sol.sa_rhs(constraint)
            if math.isfinite(low) or math.isfinite(up):
                dual_prices[f"{key}_SARHSLow"] = low
                dual_prices[f"{key}_SARHSUp"] = up

    return Module3Result(
        status=status,
        solve_time_sec=time.perf_counter() - start_time,
        objective_value=(
            float(sol.obj) if has_solution else float("nan")
        ),
        patients_par_service=patients,
        budget_par_service=budgets,
        budget_pharma=pharma_budget,
        heures_equipements_df=pd.DataFrame(
            equipment_rows,
            columns=["equip_id", "service_id", "heures_allouees"],
        ),
        prix_duaux=dual_prices,
        slacks_demande_min=slacks,
        iis_constraints=iis_constraints,
        solver_backend=sol.backend,
    )
