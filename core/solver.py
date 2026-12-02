"""core/solver.py - Résolution d'un modèle gurobipy avec repli automatique HiGHS.

Pourquoi ?
    Le `pip install gurobipy` fournit une licence *restreinte* (2 000 variables /
    2 000 contraintes). Le modèle M1 (PLNE) nominal dépasse cette taille : sans
    licence académique, `model.optimize()` lève `GurobiError 10010`.

Principe
    1. Le modèle est TOUJOURS construit avec gurobipy (formulation inchangée).
    2. On appelle `model.optimize()` (Gurobi = solveur principal).
    3. Uniquement si Gurobi refuse pour taille de licence (10010), la matrice du
       modèle (A, bornes, coûts, types, sens) est extraite et résolue par HiGHS
       (solveur libre, MIT) - même modèle, même optimum.

Variables d'environnement
    RO_SOLVER=auto    (défaut) Gurobi puis HiGHS si licence trop petite
    RO_SOLVER=gurobi  Gurobi uniquement (lève l'erreur de licence)
    RO_SOLVER=highs   Force HiGHS (tests / machines sans licence)

Les modules lisent la solution via l'objet `SolveOutcome` renvoyé :
    sol.value(var), sol.expr(linexpr), sol.dual(constr), sol.status, sol.obj ...
"""
from __future__ import annotations

import math
import os
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Mapping, Optional

import numpy as np

try:
    import gurobipy as gp
    from gurobipy import GRB
except ImportError:  # pragma: no cover - mode mock sans Gurobi
    gp = None
    GRB = None

LICENSE_SIZE_LIMIT_ERRNO = 10010

STATUS_OPTIMAL = "OPTIMAL"
STATUS_SUBOPTIMAL = "SUBOPTIMAL"
STATUS_INFEASIBLE = "INFEASIBLE"
STATUS_UNBOUNDED = "UNBOUNDED"
STATUS_INF_OR_UNBD = "INF_OR_UNBD"
STATUS_TIME_LIMIT = "TIME_LIMIT"
STATUS_NO_SOLUTION = "NO_SOLUTION"


@dataclass
class SolveOutcome:
    """Résultat neutre (Gurobi ou HiGHS) lu par les modules M1/M2/M3."""

    backend: str
    status: str
    has_solution: bool
    obj: float = float("nan")
    mip_gap: float = 0.0
    runtime: float = 0.0
    is_mip: bool = False
    message: str = ""
    _model: Any = None
    _x: Optional[np.ndarray] = None
    _row_dual: Optional[np.ndarray] = None
    _obj_sign: float = 1.0
    extra: Dict[str, Any] = field(default_factory=dict)

    # -- lecture de la solution ------------------------------------------
    @property
    def is_gurobi(self) -> bool:
        return self.backend.startswith("gurobi")

    def value(self, var) -> float:
        if not self.has_solution:
            return 0.0
        if self.is_gurobi:
            return float(var.X)
        return float(self._x[var.index])

    def expr(self, linexpr) -> float:
        """Valeur d'une expression linéaire gurobipy (LinExpr ou Var)."""
        if not self.has_solution:
            return 0.0
        if self.is_gurobi:
            return float(linexpr.getValue())
        if gp is not None and isinstance(linexpr, gp.Var):
            return self.value(linexpr)
        total = float(linexpr.getConstant())
        for i in range(linexpr.size()):
            total += float(linexpr.getCoeff(i)) * self.value(linexpr.getVar(i))
        return total

    def dual(self, constr) -> Optional[float]:
        """Prix dual (convention Gurobi `Pi`) d'une contrainte - PL uniquement."""
        if self.is_mip or not self.has_solution or self.status != STATUS_OPTIMAL:
            return None
        if self.is_gurobi:
            return float(constr.Pi)
        if self._row_dual is None:
            return None
        return float(self._row_dual[constr.index])

    def sa_rhs(self, constr) -> tuple[float, float]:
        """Plage de validité du second membre (SARHSLow, SARHSUp) - Gurobi seulement."""
        if self.is_gurobi and not self.is_mip and self.status == STATUS_OPTIMAL:
            return float(constr.SARHSLow), float(constr.SARHSUp)
        return float("nan"), float("nan")


def _mode() -> str:
    return os.environ.get("RO_SOLVER", "auto").strip().lower()


def _gurobi_status(model) -> str:
    st = model.Status
    has_sol = model.SolCount > 0
    if st == GRB.OPTIMAL:
        return STATUS_OPTIMAL
    if st == GRB.INFEASIBLE:
        return STATUS_INFEASIBLE
    if st == GRB.INF_OR_UNBD:
        return STATUS_INF_OR_UNBD
    if st == GRB.UNBOUNDED:
        return STATUS_UNBOUNDED
    if has_sol:
        return STATUS_SUBOPTIMAL
    if st == GRB.TIME_LIMIT:
        return STATUS_TIME_LIMIT
    return STATUS_NO_SOLUTION


def optimize(
    model,
    *,
    time_limit: Optional[float] = None,
    mip_gap: Optional[float] = None,
    start: Optional[Mapping[Any, float]] = None,
) -> SolveOutcome:
    """Résout `model` (gurobipy) ; bascule sur HiGHS si la licence est trop petite.

    `start` : solution de départ {Var: valeur} (MIP start, ex. heuristique gloutonne).
    Les variables absentes valent 0.
    """
    if gp is None:
        raise ImportError("gurobipy est requis pour construire les modèles (pip install gurobipy).")
    model.update()
    if time_limit is not None:
        model.Params.TimeLimit = float(time_limit)
    if mip_gap is not None and model.IsMIP:
        model.Params.MIPGap = float(mip_gap)

    mode = _mode()
    if start and mode != "highs" and model.IsMIP:
        for v in model.getVars():
            v.Start = 0.0
        for v, val in start.items():
            v.Start = float(val)
    if mode != "highs":
        try:
            t0 = time.perf_counter()
            model.optimize()
            runtime = time.perf_counter() - t0
            status = _gurobi_status(model)
            has_sol = model.SolCount > 0
            return SolveOutcome(
                backend=f"gurobi {'.'.join(map(str, gp.gurobi.version()))}",
                status=status,
                has_solution=has_sol,
                obj=float(model.ObjVal) if has_sol else float("nan"),
                mip_gap=float(model.MIPGap) if (model.IsMIP and has_sol) else 0.0,
                runtime=float(getattr(model, "Runtime", runtime)),
                is_mip=bool(model.IsMIP),
                _model=model,
            )
        except gp.GurobiError as exc:
            if mode == "gurobi" or getattr(exc, "errno", None) != LICENSE_SIZE_LIMIT_ERRNO:
                raise
    return _optimize_highs(model, time_limit=time_limit, mip_gap=mip_gap, start=start)


def _optimize_highs(
    model, *, time_limit: Optional[float], mip_gap: Optional[float], start: Optional[Mapping[Any, float]] = None
) -> SolveOutcome:
    try:
        import highspy
    except ImportError as exc:  # pragma: no cover
        raise ImportError(
            "Le modèle dépasse la licence Gurobi restreinte et le solveur de repli "
            "HiGHS est absent : `pip install highspy` ou installez une licence "
            "académique Gurobi."
        ) from exc

    t0 = time.perf_counter()
    vars_ = model.getVars()
    constrs = model.getConstrs()
    n, m = len(vars_), len(constrs)

    lb = np.array(model.getAttr("LB", vars_), dtype=float)
    ub = np.array(model.getAttr("UB", vars_), dtype=float)
    cost = np.array(model.getAttr("Obj", vars_), dtype=float)
    vtype = model.getAttr("VType", vars_)
    rhs = np.array(model.getAttr("RHS", constrs), dtype=float) if m else np.zeros(0)
    sense = model.getAttr("Sense", constrs) if m else []
    inf = highspy.kHighsInf
    lb[lb <= -GRB.INFINITY] = -inf
    ub[ub >= GRB.INFINITY] = inf

    row_lo = np.full(m, -inf)
    row_hi = np.full(m, inf)
    for i, s in enumerate(sense):
        if s == "<":
            row_hi[i] = rhs[i]
        elif s == ">":
            row_lo[i] = rhs[i]
        else:
            row_lo[i] = row_hi[i] = rhs[i]

    A = model.getA().tocsc() if m else None

    lp = highspy.HighsLp()
    lp.num_col_ = n
    lp.num_row_ = m
    lp.col_cost_ = cost
    lp.col_lower_ = lb
    lp.col_upper_ = ub
    lp.row_lower_ = row_lo
    lp.row_upper_ = row_hi
    lp.offset_ = float(model.getObjective().getConstant())
    lp.sense_ = highspy.ObjSense.kMaximize if model.ModelSense == GRB.MAXIMIZE else highspy.ObjSense.kMinimize
    if A is not None:
        lp.a_matrix_.format_ = highspy.MatrixFormat.kColwise
        lp.a_matrix_.start_ = A.indptr.astype(np.int32)
        lp.a_matrix_.index_ = A.indices.astype(np.int32)
        lp.a_matrix_.value_ = A.data.astype(float)
    is_mip = any(t in ("B", "I") for t in vtype)
    if is_mip:
        lp.integrality_ = [
            highspy.HighsVarType.kInteger if t in ("B", "I") else highspy.HighsVarType.kContinuous
            for t in vtype
        ]

    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    h.setOptionValue("random_seed", 42)
    if time_limit is not None:
        h.setOptionValue("time_limit", float(time_limit))
    if mip_gap is not None and is_mip:
        h.setOptionValue("mip_rel_gap", float(mip_gap))
    h.passModel(lp)
    if start and is_mip:
        x0 = np.zeros(n)
        for v, val in start.items():
            x0[v.index] = float(val)
        sol0 = highspy.HighsSolution()
        sol0.col_value = x0.tolist()
        sol0.value_valid = True
        h.setSolution(sol0)
    h.run()

    ms = h.getModelStatus()
    info = h.getInfo()
    MS = highspy.HighsModelStatus
    has_sol = info.primal_solution_status == 2  # kSolutionStatusFeasible
    if ms == MS.kOptimal:
        status = STATUS_OPTIMAL
    elif ms == MS.kInfeasible:
        status, has_sol = STATUS_INFEASIBLE, False
    elif ms == MS.kUnbounded:
        status = STATUS_UNBOUNDED
    elif ms == MS.kUnboundedOrInfeasible:
        status, has_sol = STATUS_INF_OR_UNBD, False
    elif has_sol:
        status = STATUS_SUBOPTIMAL
    elif ms == MS.kTimeLimit:
        status = STATUS_TIME_LIMIT
    else:
        status = STATUS_NO_SOLUTION

    x = row_dual = None
    if has_sol:
        sol = h.getSolution()
        x = np.array(sol.col_value, dtype=float)
        if not is_mip and sol.dual_valid:
            # HiGHS et Gurobi partagent la même convention de signe pour les duaux
            # (dérivée de l'objectif par rapport au second membre).
            row_dual = np.array(sol.row_dual, dtype=float)

    obj = float(info.objective_function_value) if has_sol else float("nan")
    gap = float(info.mip_gap) if (is_mip and has_sol and math.isfinite(info.mip_gap)) else 0.0
    return SolveOutcome(
        backend=f"highs {h.version()} (repli licence Gurobi restreinte)",
        status=status,
        has_solution=has_sol,
        obj=obj,
        mip_gap=gap,
        runtime=time.perf_counter() - t0,
        is_mip=is_mip,
        _model=model,
        _x=x,
        _row_dual=row_dual,
    )
