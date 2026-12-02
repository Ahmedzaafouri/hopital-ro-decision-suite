from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

import numpy as np
import pandas as pd

try:  
    import gurobipy as gp
    from gurobipy import GRB
except ImportError:  
    gp = None
    GRB = None

from core.schemas import HospitalData, Module1Result, ScenarioConfig

# Constantes (référentiel temporel officiel - ARCHITECTURE 1.1)
SLOTS_PER_DAY = 3
SLOTS_PER_WEEK = 21
SLOT_TYPES = ("M", "A", "N")
SLOT_DURATION_H = (6.0, 6.0, 12.0)
SLOT_START_HOUR = (8, 14, 20)
DEFAULT_HORIZON_WEEKS = 4
DEFAULT_REF_DATE = "2026-12-01 08:00"

# Paramètres de l'objectif (ARCHITECTURE 5.2)
POIDS_PRIORITE = 100.0
PENALITE_SLACK_GARDE = 5000.0
FACTEUR_COUT_NUIT = 1.0  
SEED_ABSENTEISME = 42  
DEFAULT_SEUIL_URGENCE = 8

ROLE_MEDECIN = "MEDECIN"
ROLE_INFIRMIER = "INFIRMIER"
SPEC_INF_BLOC = "INF_BLOC"
SPEC_INF_GARDE = "INF_GARDE"
TYPE_BLOC = "BLOC"
TYPE_GARDE = "GARDE"
SPEC_ALL = "ALL"

COLS_PLANNING_BLOCS = [
    "acte_id", "type_acte", "bloc_id", "creneau_t", "jour", "semaine",
    "debut_dt", "fin_dt", "chirurgien", "priorite",
]
COLS_PLANNING_STAFF = [
    "staff_id", "nom", "role", "salle_id", "creneau_t", "jour", "semaine", "duree_h",
]
# Colonnes SUPPLÉMENTAIRES (ajoutées après les colonnes contractuelles)
COLS_PLANNING_BLOCS_EXTRA = ["specialite"]
COLS_PLANNING_STAFF_EXTRA = ["debut_dt", "fin_dt", "type_salle"]

STATUS_OPTIMAL = "OPTIMAL"
STATUS_SUBOPTIMAL = "SUBOPTIMAL"
STATUS_INFEASIBLE = "INFEASIBLE"
STATUS_NO_SOLUTION = "NO_SOLUTION"
STATUTS_EXPLOITABLES = (STATUS_OPTIMAL, STATUS_SUBOPTIMAL)


# Utilitaires temporels
def slot_to_day(t: int) -> int:
    return int(t) // SLOTS_PER_DAY + 1


def slot_to_week(t: int) -> int:
    return int(t) // SLOTS_PER_WEEK + 1


def slot_type(t: int) -> str:
    return SLOT_TYPES[int(t) % SLOTS_PER_DAY]


def slot_duration(t: int) -> float:
    return SLOT_DURATION_H[int(t) % SLOTS_PER_DAY]


def slot_bounds(t: int, ref_date: str = DEFAULT_REF_DATE) -> Tuple[pd.Timestamp, pd.Timestamp]:
    base = pd.Timestamp(ref_date).normalize()
    start = (
        base
        + pd.Timedelta(days=slot_to_day(t) - 1)
        + pd.Timedelta(hours=SLOT_START_HOUR[int(t) % SLOTS_PER_DAY])
    )
    return start, start + pd.Timedelta(hours=slot_duration(t))

# Lien 1 (M3 -> M1) : helpers que le pipeline (Membre 1) peut importer
def compute_n_chir(patients_chir: float, n_disponibles: int) -> int:
    p = max(0.0, float(patients_chir))
    return int(min(int(n_disponibles), math.floor(p + 1e-9)))


def select_interventions_cibles(data: HospitalData, n_chir: int) -> pd.DataFrame:
    
    df = data.interventions_df
    n = max(0, min(int(n_chir), len(df)))
    return (
        df.reset_index(drop=True)
        .sort_values("priorite", ascending=False, kind="mergesort")
        .head(n)
        .reset_index(drop=True)
    )


# Pré-traitement des données
@dataclass
class _Staff:
    staff_id: str
    nom: str
    role: str
    spec: str
    hmax: float
    cout: float
    indispo: Set[int] = field(default_factory=set)


@dataclass
class _Room:
    salle_id: str
    nom: str
    type_salle: str
    spec: str
    gmin_med: int
    gmin_inf: int


@dataclass
class _Interv:
    acte_id: str
    type_acte: str
    spec: str
    priorite: int
    nb_inf: int
    cmin: int
    cmax: int


@dataclass
class _Instance:
    T: int
    n_days: int
    ref_date: str
    seuil_urgence: float
    staff: Dict[str, _Staff]
    rooms: List[_Room]
    interventions: Dict[str, _Interv]
    blocked_weeks: Set[int]


def _require_columns(df: pd.DataFrame, cols: List[str], name: str) -> None:
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise ValueError(f"[Module 1] Colonnes manquantes dans {name} : {missing}")


def _norm(value) -> str:
    return str(value).strip().upper()


def _parse_jours_indispo(value) -> Set[int]:
    """'5;6;19' -> {5, 6, 19}.  Accepte vide, NaN, int ou float (CSV à un seul jour)."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return set()
    if isinstance(value, (int, np.integer)):
        return {int(value)}
    if isinstance(value, (float, np.floating)):
        return {int(value)}
    days = set()
    for token in str(value).replace(",", ";").split(";"):
        token = token.strip()
        if token:
            days.add(int(float(token)))
    return days


def _absenteisme_extra(staff_ids: List[str], n_days: int, taux: float) -> Dict[str, Set[int]]:
    out: Dict[str, Set[int]] = {sid: set() for sid in staff_ids}
    if taux <= 0:
        return out
    rng = np.random.default_rng(SEED_ABSENTEISME)
    for sid in sorted(staff_ids):
        draws = rng.random(n_days) < taux
        out[sid] = {d + 1 for d in range(n_days) if draws[d]}
    return out


def _prepare_instance(
    data: HospitalData,
    config: ScenarioConfig,
    interventions_cibles_df: Optional[pd.DataFrame],
    semaines_bloquees_electif: Optional[List[int]],
) -> _Instance:
    params = data.params or {}
    weeks = int(params.get("horizon_semaines", DEFAULT_HORIZON_WEEKS))
    T = SLOTS_PER_WEEK * weeks
    n_days = 7 * weeks

    # ---- personnel
    pers = data.personnel_df
    _require_columns(
        pers, ["staff_id", "nom", "role", "specialite", "heures_max_mois", "cout_creneau"],
        "personnel_df",
    )
    absences = _absenteisme_extra(
        [str(s) for s in pers["staff_id"]], n_days, float(config.taux_absenteisme_extra)
    )
    staff: Dict[str, _Staff] = {}
    for row in pers.itertuples(index=False):
        sid = str(row.staff_id)
        indispo = _parse_jours_indispo(getattr(row, "jours_indispo", None)) | absences[sid]
        staff[sid] = _Staff(
            staff_id=sid,
            nom=str(row.nom),
            role=_norm(row.role),
            spec=_norm(row.specialite),
            hmax=float(row.heures_max_mois),
            cout=float(row.cout_creneau),
            indispo=indispo,
        )

    # ---- salles
    blocs = data.blocs_df
    _require_columns(
        blocs, ["salle_id", "nom", "type_salle", "specialite_requise"], "blocs_df"
    )
    rooms: List[_Room] = []
    for row in blocs.itertuples(index=False):
        gmed = getattr(row, "min_medecins_garde", 0)
        ginf = getattr(row, "min_infirmiers_garde", 0)
        rooms.append(
            _Room(
                salle_id=str(row.salle_id),
                nom=str(row.nom),
                type_salle=_norm(row.type_salle),
                spec=_norm(row.specialite_requise),
                gmin_med=0 if pd.isna(gmed) else int(gmed),
                gmin_inf=0 if pd.isna(ginf) else int(ginf),
            )
        )

    # ---- interventions ciblées
    interventions: Dict[str, _Interv] = {}
    if interventions_cibles_df is not None and len(interventions_cibles_df) > 0:
        _require_columns(
            interventions_cibles_df,
            ["acte_id", "type_acte", "specialite_requise", "priorite", "nb_infirmiers",
             "creneau_min", "creneau_max"],
            "interventions_cibles_df",
        )
        for row in interventions_cibles_df.itertuples(index=False):
            kid = str(row.acte_id)
            if kid in interventions:
                raise ValueError(f"[Module 1] acte_id dupliqué dans interventions_cibles_df : {kid}")
            interventions[kid] = _Interv(
                acte_id=kid,
                type_acte=str(row.type_acte),
                spec=_norm(row.specialite_requise),
                priorite=int(row.priorite),
                nb_inf=int(row.nb_infirmiers),
                cmin=int(row.creneau_min),
                cmax=int(row.creneau_max),
            )

    return _Instance(
        T=T,
        n_days=n_days,
        ref_date=str(params.get("date_reference", DEFAULT_REF_DATE)),
        seuil_urgence=float(params.get("seuil_priorite_urgence", DEFAULT_SEUIL_URGENCE)),
        staff=staff,
        rooms=rooms,
        interventions=interventions,
        blocked_weeks={int(w) for w in (semaines_bloquees_electif or [])},
    )


def staffing_diagnostic(data: HospitalData, config: Optional[ScenarioConfig] = None) -> pd.DataFrame:
    config = config or ScenarioConfig()
    inst = _prepare_instance(data, config, None, None)
    hours_horizon = 24.0 * inst.n_days
    docs = [s for s in inst.staff.values() if s.role == ROLE_MEDECIN]
    nurs = [s for s in inst.staff.values() if s.role == ROLE_INFIRMIER and s.spec == SPEC_INF_GARDE]

    def cap(s: _Staff) -> float:
        days_ok = inst.n_days - len({d for d in s.indispo if 1 <= d <= inst.n_days})
        return min(s.hmax, 24.0 * days_ok)

    rows = []
    tot_req = {ROLE_MEDECIN: 0.0, ROLE_INFIRMIER: 0.0}
    tot_pool: Dict[str, Dict[str, _Staff]] = {ROLE_MEDECIN: {}, ROLE_INFIRMIER: {}}
    for r in inst.rooms:
        if r.type_salle != TYPE_GARDE:
            continue
        for cat, gmin, pool in (
            (ROLE_MEDECIN, r.gmin_med, [s for s in docs if r.spec == SPEC_ALL or s.spec == r.spec]),
            (ROLE_INFIRMIER, r.gmin_inf, nurs),
        ):
            if gmin <= 0:
                continue
            req = gmin * hours_horizon
            capa = sum(cap(s) for s in pool)
            rows.append(dict(salle_id=r.salle_id, categorie=cat, heures_requises=req,
                             capacite_eligible=capa, couverture=capa / req, suffisant=capa >= req))
            tot_req[cat] += req
            tot_pool[cat].update({s.staff_id: s for s in pool})
    for cat in (ROLE_MEDECIN, ROLE_INFIRMIER):
        if tot_req[cat] > 0:
            capa = sum(cap(s) for s in tot_pool[cat].values())
            rows.append(dict(salle_id="TOTAL", categorie=cat, heures_requises=tot_req[cat],
                             capacite_eligible=capa, couverture=capa / tot_req[cat],
                             suffisant=capa >= tot_req[cat]))
    return pd.DataFrame(rows, columns=["salle_id", "categorie", "heures_requises",
                                       "capacite_eligible", "couverture", "suffisant"])

# Construction du modèle
@dataclass
class _Handles:
    inst: _Instance
    x: Dict[Tuple[str, str, int], "gp.Var"]
    y: Dict[Tuple[str, str, int], "gp.Var"]
    sg_med: Dict[Tuple[str, int], "gp.Var"]
    sg_inf: Dict[Tuple[str, int], "gp.Var"]
    interventions_sans_variable: List[str]


def _require_gurobi() -> None:
    if gp is None:
        raise ImportError(
            "[Module 1] gurobipy est introuvable. Installez-le (pip install gurobipy) et "
            "activez la licence académique, ou utilisez le mode mock (models/mocks.py)."
        )


def _san(s: str) -> str:
    return str(s).replace(" ", "_")


def _build_model(inst: _Instance) -> Tuple["gp.Model", _Handles]:
    _require_gurobi()
    T = inst.T
    m_ = gp.Model("module1_plne")

    staff = inst.staff
    doctors = [s for s in staff.values() if s.role == ROLE_MEDECIN]
    nurses_bloc = [s for s in staff.values() if s.role == ROLE_INFIRMIER and s.spec == SPEC_INF_BLOC]
    nurses_garde = [s for s in staff.values() if s.role == ROLE_INFIRMIER and s.spec == SPEC_INF_GARDE]

    def avail(s: _Staff, t: int) -> bool:
        return slot_to_day(t) not in s.indispo

    bloc_rooms = [r for r in inst.rooms if r.type_salle == TYPE_BLOC]
    garde_rooms = [r for r in inst.rooms if r.type_salle == TYPE_GARDE]
    garde_ids = {r.salle_id for r in garde_rooms}

    # Disponibilités agrégées (élagage des variables y inutiles)
    n_doc_av: Dict[Tuple[str, int], int] = {}
    n_nur_av: Dict[int, int] = {}
    for t in range(T):
        n_nur_av[t] = sum(1 for s in nurses_bloc if avail(s, t))
        for spec in {s.spec for s in doctors}:
            n_doc_av[(spec, t)] = sum(1 for s in doctors if s.spec == spec and avail(s, t))

    # ---------------- variables y[k,b,t]
    y: Dict[Tuple[str, str, int], "gp.Var"] = {}
    y_by_k: Dict[str, List["gp.Var"]] = {}
    by_bt: Dict[Tuple[str, int], List[str]] = {}
    sans_variable: List[str] = []
    for k, iv in inst.interventions.items():
        elective = iv.priorite < inst.seuil_urgence
        has_var = False
        for r in bloc_rooms:
            if r.spec not in (SPEC_ALL, iv.spec):
                continue
            for t in range(max(0, iv.cmin), min(T - 1, iv.cmax) + 1):
                if t % SLOTS_PER_DAY == 2:  # pas de chirurgie programmée la nuit
                    continue
                if elective and slot_to_week(t) in inst.blocked_weeks:
                    continue
                if n_doc_av.get((iv.spec, t), 0) < 1 or n_nur_av[t] < iv.nb_inf:
                    continue
                y[k, r.salle_id, t] = m_.addVar(vtype=GRB.BINARY, name=f"y[{_san(k)},{_san(r.salle_id)},{t}]")
                y_by_k.setdefault(k, []).append(y[k, r.salle_id, t])
                by_bt.setdefault((r.salle_id, t), []).append(k)
                has_var = True
        if not has_var:
            sans_variable.append(k)

    # ---------------- variables x[m,b,t]
    x: Dict[Tuple[str, str, int], "gp.Var"] = {}

    def add_x(s: _Staff, b: str, t: int) -> None:
        x[s.staff_id, b, t] = m_.addVar(vtype=GRB.BINARY, name=f"x[{_san(s.staff_id)},{_san(b)},{t}]")

    # gardes
    for r in garde_rooms:
        for t in range(T):
            if r.gmin_med > 0:
                for s in doctors:
                    if (r.spec == SPEC_ALL or s.spec == r.spec) and avail(s, t):
                        add_x(s, r.salle_id, t)
            if r.gmin_inf > 0:
                for s in nurses_garde:
                    if avail(s, t):
                        add_x(s, r.salle_id, t)
    # blocs (uniquement là où une intervention est possible)
    for (b, t), ks in by_bt.items():
        specs = {inst.interventions[k].spec for k in ks}
        for s in doctors:
            if s.spec in specs and avail(s, t):
                add_x(s, b, t)
        for s in nurses_bloc:
            if avail(s, t):
                add_x(s, b, t)

    # ---------------- variables d'écart de garde
    sg_med: Dict[Tuple[str, int], "gp.Var"] = {}
    sg_inf: Dict[Tuple[str, int], "gp.Var"] = {}
    for r in garde_rooms:
        for t in range(T):
            if r.gmin_med > 0:
                sg_med[r.salle_id, t] = m_.addVar(
                    vtype=GRB.INTEGER, lb=0, ub=r.gmin_med, name=f"slack_garde[{_san(r.salle_id)},{t}]"
                )
            if r.gmin_inf > 0:
                sg_inf[r.salle_id, t] = m_.addVar(
                    vtype=GRB.INTEGER, lb=0, ub=r.gmin_inf, name=f"slack_garde_inf[{_san(r.salle_id)},{t}]"
                )
    m_.update()

    # index de x
    x_by_mt: Dict[Tuple[str, int], List[Tuple[str, "gp.Var"]]] = {}
    x_by_m: Dict[str, List[Tuple[int, "gp.Var"]]] = {}
    x_by_bt: Dict[Tuple[str, int], List[Tuple[str, "gp.Var"]]] = {}
    for (sid, b, t), v in x.items():
        x_by_mt.setdefault((sid, t), []).append((b, v))
        x_by_m.setdefault(sid, []).append((t, v))
        x_by_bt.setdefault((b, t), []).append((sid, v))

    # ---------------- contraintes
    # (1) unité d'acte
    for k, vs in y_by_k.items():
        m_.addConstr(gp.quicksum(vs) <= 1, name=f"ct_unite_acte[{_san(k)}]")

    # (2) blocs : exclusivité + qualification + effectifs exacts
    for (b, t), ks in by_bt.items():
        ysum = gp.quicksum(y[k, b, t] for k in ks)
        m_.addConstr(ysum <= 1, name=f"ct_excl_bloc[{_san(b)},{t}]")
        docs_bt = [(sid, v) for sid, v in x_by_bt.get((b, t), []) if staff[sid].role == ROLE_MEDECIN]
        nurs_bt = [(sid, v) for sid, v in x_by_bt.get((b, t), []) if staff[sid].role == ROLE_INFIRMIER]
        for k in ks:
            spec_k = inst.interventions[k].spec
            m_.addConstr(
                gp.quicksum(v for sid, v in docs_bt if staff[sid].spec == spec_k) >= y[k, b, t],
                name=f"ct_qualif_chir[{_san(k)},{_san(b)},{t}]",
            )
        need_inf = gp.quicksum(inst.interventions[k].nb_inf * y[k, b, t] for k in ks)
        m_.addConstr(gp.quicksum(v for _, v in nurs_bt) >= need_inf, name=f"ct_inf_bloc_min[{_san(b)},{t}]")
        m_.addConstr(gp.quicksum(v for _, v in nurs_bt) <= need_inf, name=f"ct_inf_bloc_max[{_san(b)},{t}]")
        m_.addConstr(gp.quicksum(v for _, v in docs_bt) <= ysum, name=f"ct_chir_max[{_san(b)},{t}]")

    # (3) gardes : permanence 24h/24
    for r in garde_rooms:
        for t in range(T):
            entries = x_by_bt.get((r.salle_id, t), [])
            if r.gmin_med > 0:
                docs = gp.quicksum(v for sid, v in entries if staff[sid].role == ROLE_MEDECIN)
                m_.addConstr(docs + sg_med[r.salle_id, t] >= r.gmin_med,
                             name=f"ct_garde_med[{_san(r.salle_id)},{t}]")
                m_.addConstr(docs <= r.gmin_med, name=f"ct_garde_med_max[{_san(r.salle_id)},{t}]")
            if r.gmin_inf > 0:
                nurs = gp.quicksum(v for sid, v in entries if staff[sid].role == ROLE_INFIRMIER)
                m_.addConstr(nurs + sg_inf[r.salle_id, t] >= r.gmin_inf,
                             name=f"ct_garde_inf[{_san(r.salle_id)},{t}]")
                m_.addConstr(nurs <= r.gmin_inf, name=f"ct_garde_inf_max[{_san(r.salle_id)},{t}]")

    # (4) ubiquité : au plus une salle par créneau
    for (sid, t), lst in x_by_mt.items():
        if len(lst) > 1:
            m_.addConstr(gp.quicksum(v for _, v in lst) <= 1, name=f"ct_ubiquite[{_san(sid)},{t}]")

    # (5) plafond légal d'heures
    for sid, lst in x_by_m.items():
        m_.addConstr(
            gp.quicksum(slot_duration(t) * v for t, v in lst) <= staff[sid].hmax,
            name=f"ct_heures_max[{_san(sid)}]",
        )

    # (6) repos après garde de nuit : garde de nuit en t => aucun shift en t+1
    for sid in x_by_m:
        for t in range(T - 1):
            if t % SLOTS_PER_DAY != 2:
                continue
            night_garde = [v for b, v in x_by_mt.get((sid, t), []) if b in garde_ids]
            next_any = [v for _, v in x_by_mt.get((sid, t + 1), [])]
            if night_garde and next_any:
                m_.addConstr(
                    gp.quicksum(night_garde) + gp.quicksum(next_any) <= 1,
                    name=f"ct_repos_nuit[{_san(sid)},{t}]",
                )

    # ---------------- objectif
    benefit = gp.quicksum(POIDS_PRIORITE * inst.interventions[k].priorite * v for (k, _, _), v in y.items())
    cost = gp.quicksum(
        staff[sid].cout * (FACTEUR_COUT_NUIT if t % SLOTS_PER_DAY == 2 else 1.0) * v
        for (sid, _, t), v in x.items()
    )
    penalty = PENALITE_SLACK_GARDE * (gp.quicksum(sg_med.values()) + gp.quicksum(sg_inf.values()))
    m_.setObjective(benefit - cost - penalty, GRB.MAXIMIZE)
    m_.update()

    return m_, _Handles(inst, x, y, sg_med, sg_inf, sans_variable)

# Extraction des résultats
def _empty_blocs_df() -> pd.DataFrame:
    return pd.DataFrame(columns=COLS_PLANNING_BLOCS + COLS_PLANNING_BLOCS_EXTRA)


def _empty_staff_df() -> pd.DataFrame:
    return pd.DataFrame(columns=COLS_PLANNING_STAFF + COLS_PLANNING_STAFF_EXTRA)


def _extract(model: "gp.Model", h: _Handles) -> Tuple[pd.DataFrame, pd.DataFrame, List[str], Dict[str, float], int]:
    inst = h.inst
    on = lambda v: v.X > 0.5  

    # --- planning du personnel
    staff_rows = []
    heures: Dict[str, float] = {sid: 0.0 for sid in inst.staff}
    type_by_room = {r.salle_id: r.type_salle for r in inst.rooms}
    surgeon_of: Dict[Tuple[str, int], List[str]] = {}
    for (sid, b, t), v in h.x.items():
        if not on(v):
            continue
        s = inst.staff[sid]
        d = slot_duration(t)
        heures[sid] += d
        debut, fin = slot_bounds(t, inst.ref_date)
        staff_rows.append(
            dict(staff_id=sid, nom=s.nom, role=s.role, salle_id=b, creneau_t=t,
                 jour=slot_to_day(t), semaine=slot_to_week(t), duree_h=d,
                 debut_dt=debut, fin_dt=fin, type_salle=type_by_room.get(b, ""))
        )
        if s.role == ROLE_MEDECIN and type_by_room.get(b) == TYPE_BLOC:
            surgeon_of.setdefault((b, t), []).append(s.nom)
    planning_staff = (
        pd.DataFrame(staff_rows, columns=COLS_PLANNING_STAFF + COLS_PLANNING_STAFF_EXTRA)
        .sort_values(["creneau_t", "salle_id", "staff_id"]).reset_index(drop=True)
        if staff_rows else _empty_staff_df()
    )

    # --- planning des blocs
    bloc_rows = []
    done: Set[str] = set()
    for (k, b, t), v in h.y.items():
        if not on(v):
            continue
        iv = inst.interventions[k]
        debut, fin = slot_bounds(t, inst.ref_date)
        bloc_rows.append(
            dict(acte_id=k, type_acte=iv.type_acte, bloc_id=b, creneau_t=t,
                 jour=slot_to_day(t), semaine=slot_to_week(t), debut_dt=debut, fin_dt=fin,
                 chirurgien=", ".join(surgeon_of.get((b, t), [])), priorite=iv.priorite,
                 specialite=iv.spec)
        )
        done.add(k)
    planning_blocs = (
        pd.DataFrame(bloc_rows, columns=COLS_PLANNING_BLOCS + COLS_PLANNING_BLOCS_EXTRA)
        .sort_values(["creneau_t", "bloc_id"]).reset_index(drop=True)
        if bloc_rows else _empty_blocs_df()
    )

    non_planifiees = [k for k in inst.interventions if k not in done]
    slacks = int(round(sum(v.X for v in h.sg_med.values()) + sum(v.X for v in h.sg_inf.values())))
    return planning_blocs, planning_staff, non_planifiees, heures, slacks


def _map_status(model: "gp.Model") -> str:
    st = model.Status
    has_sol = model.SolCount > 0
    if st == GRB.OPTIMAL:
        return STATUS_OPTIMAL
    if st in (GRB.INFEASIBLE, GRB.INF_OR_UNBD):
        return STATUS_INFEASIBLE
    if has_sol:  
        return STATUS_SUBOPTIMAL
    return STATUS_NO_SOLUTION

# POINT D'ENTRÉE

def solve_module1_plne(
    data: HospitalData,
    config: ScenarioConfig,
    interventions_cibles_df: pd.DataFrame,
    semaines_bloquees_electif: Optional[List[int]] = None,
) -> Module1Result:
    
    _require_gurobi()
    inst = _prepare_instance(data, config, interventions_cibles_df, semaines_bloquees_electif)
    model, handles = _build_model(inst)

    model.Params.OutputFlag = 0
    model.Params.TimeLimit = float(config.time_limit_sec)
    model.Params.MIPGap = float(config.mip_gap)
    model.Params.Seed = 42  
    model.optimize()

    status = _map_status(model)
    solve_time = float(model.Runtime)

    if status in STATUTS_EXPLOITABLES:
        blocs_df, staff_df, non_plan, heures, slacks = _extract(model, handles)
        gap = float(model.MIPGap) if model.IsMIP else 0.0
        obj = float(model.ObjVal)
        result_non_plan = non_plan
    else:
        blocs_df, staff_df = _empty_blocs_df(), _empty_staff_df()
        heures = {sid: 0.0 for sid in inst.staff}
        slacks, gap, obj = 0, 1.0, 0.0
        result_non_plan = list(inst.interventions)

    return Module1Result(
        status=status,
        solve_time_sec=solve_time,
        mip_gap=gap,
        objective_value=obj,
        planning_blocs_df=blocs_df,
        planning_staff_df=staff_df,
        interventions_non_planifiees=result_non_plan,
        heures_par_staff=heures,
        slacks_gardes_total=slacks,
    )
