# Module 1 – Integration Guide

This document explains how other team members should integrate with my work (Module 1 – Integer Linear Programming: operating rooms and on-call duty assignment).
It follows the official architecture document and the Module 3 integration guide.

## 1. My Module

Files I own (nobody else edits them):

```text
models/module1_plne.py      # solver
tests/test_m1.py            # unit tests
integration_module1.md      # this guide
```

Main function (signature frozen, ARCHITECTURE §6.2):

```python
result = solve_module1_plne(
    data,                       # HospitalData
    config,                     # ScenarioConfig
    interventions_cibles_df,    # DataFrame, columns of interventions.csv
    semaines_bloquees_electif=None   # Optional[List[int]], weeks 1..4
)
```

Output: `Module1Result` from `core/schemas.py` (I do **not** define my own result class).

Public helpers (same file, safe to import – no Gurobi needed for these):

```python
from models.module1_plne import (
    solve_module1_plne,
    compute_n_chir,               # Link 1: min(|K|, floor(p*_CHIR))
    select_interventions_cibles,  # Link 1: top-priority interventions
    staffing_diagnostic,          # on-call staffing check, no solve
    STATUTS_EXPLOITABLES,         # ("OPTIMAL", "SUBOPTIMAL")
    slot_to_day, slot_to_week, slot_type, slot_bounds,
)
```

`import models.module1_plne` works even if `gurobipy` is not installed; the `ImportError` is raised only when the solver is called.

## 2. What Other Members Must Know

### Member 1 – Architecture and Pipeline

Order: Module 3 → Module 1 → Module 2 (+ feedback loop).

**Link 1 (M3 → M1):**

```python
m3 = solve_module3_pl(data, config)
n_chir = compute_n_chir(m3.patients_par_service.get("CHIR", 0.0), len(data.interventions_df))
cibles = select_interventions_cibles(data, n_chir)   # priority desc, then CSV order
m1 = solve_module1_plne(data, config, cibles)
```

These two helpers implement exactly the formula of ARCHITECTURE §3.2 (with a 1e-9 tolerance on the floor because Module 3 is a continuous LP). You may use them or re-implement the same rule, but not a different one.

**Always check the status** before using the result:

```python
if m1.status not in STATUTS_EXPLOITABLES:   # "OPTIMAL" or "SUBOPTIMAL"
    ...  # "INFEASIBLE" / "NO_SOLUTION": dataframes are empty, do not use them
```

`SUBOPTIMAL` = feasible solution returned when the time limit/gap stopped the search. It is usable.

**Link 4 (feedback loop M2 → M1):** pass the weeks (integers 1..4) with a shortage:

```python
m1 = solve_module1_plne(data, config, cibles, semaines_bloquees_electif=[2, 3])
```

Elective = `priorite < params["seuil_priorite_urgence"]` (default 8). Elective interventions cannot be scheduled in those weeks; urgent ones still can. Blocked interventions show up in `interventions_non_planifiees`.

**Link 3 (M1 part of the weekly demand):** use `planning_blocs_df[["acte_id", "semaine"]]`:

```python
pb = m1.planning_blocs_df[["acte_id", "semaine"]]
conso = data.consommation_actes_df      # acte_id, prod_id, quantite_par_acte
d_bloc = (pb.merge(conso, on="acte_id")
            .groupby(["prod_id", "semaine"], as_index=False)["quantite_par_acte"].sum()
            .rename(columns={"quantite_par_acte": "demande"}))
# then add the M3 routine part: delta[p, s] * p*_s / 4 for each week
```

Only **scheduled** interventions consume products (unscheduled ones are in `interventions_non_planifiees`). If `consommation_actes.csv` is keyed by `type_acte` instead of `acte_id`, merge on `type_acte` (this column is in `planning_blocs_df`).

**Data loader / mocks:**
- `data_loader.py` must guarantee the columns listed in §4. `jours_indispo` may be empty, `NaN`, a single number or `"5;6;19"`; I parse all of them.
- `models/mocks.py` should return a `Module1Result` with the same columns (§5) so that UI and plots behave identically in mock mode.
- Optional keys I read from `params` (defaults in brackets, nothing breaks if they are absent): `horizon_semaines` [4], `date_reference` ["2026-12-01 08:00"], `seuil_priorite_urgence` [8]. Solver limits come from `config.time_limit_sec` and `config.mip_gap`.

### Member 2 – Module 3 (PL)

My only dependency on Module 3 is `m3.patients_par_service["CHIR"]` (service id must stay exactly `CHIR`). I never call Module 3 myself; the pipeline does. Nothing else is needed. Please keep this key stable.

### Member 4 – Module 2 (PLM)

Module 2 receives its weekly demand from the pipeline (Link 3), which reads my `planning_blocs_df` (`acte_id`, `semaine`). Two consequences:
- The surgical demand depends on which interventions Module 1 actually scheduled, not on the target list.
- When the feedback loop re-runs Module 1, the demand must be recomputed before re-running Module 2.

### Member 5 – Streamlit Interface

Display from `Module1Result`:
- `status`, `solve_time_sec`, `mip_gap`, `objective_value`.
- `planning_blocs_df` and `planning_staff_df` (tables, with week/room filters).
- `interventions_non_planifiees` (list the unscheduled interventions).
- **`slacks_gardes_total` > 0 → show a warning**: on-call posts are covered by emergency temporary staff (strike / lack of staff scenarios).
- `heures_par_staff` (hours per person).

Scenario controls that act on Module 1: `taux_absenteisme_extra`, `time_limit_sec`, `mip_gap`, `activer_boucle_feedback`. Wrap the call in `try/except` (an `ImportError` means Gurobi is missing → suggest mock mode; a `ValueError` means a missing/invalid CSV column, the message names it).

### Member 6 – KPI, Visualization and Nominal Dataset

**Plots** – `plot_gantt_blocs(planning_blocs_df)` and `plot_gantt_personnel(planning_staff_df)`:
- `debut_dt` / `fin_dt` are real `pd.Timestamp` values (Gantt-ready). They are also in `planning_staff_df`.
- Extra columns after the contractual ones: `specialite` (blocs) for colour coding by specialty; `debut_dt`, `fin_dt`, `type_salle` (staff). Never rely on their absence.
- DataFrames can be empty but always keep their columns.

**KPIs** (formulas of ARCHITECTURE §8.1, with the exact meaning of each term for Module 1):
- `KPI_blocs = 100 * len(planning_blocs_df) / (n_bloc_rooms * n_day_slots)`, where `n_bloc_rooms` = rows with `type_salle == "BLOC"` and **`n_day_slots` = M and A slots only = 2 × 28 = 56** (not 84, not 28).
- `KPI_chir = 100 * len(planning_blocs_df) / |K|`, where `|K|` = number of interventions sent to Module 1 = `len(planning_blocs_df) + len(interventions_non_planifiees)`.
- `KPI_equite = np.std(list(heures_par_staff.values()))`. The dict contains **all** staff (0 h included).

**Nominal dataset – on-call sizing (important).** On-call duty is a 24 h/24 requirement. One required person on a post = 24 × 28 = **672 h/month**, while `heures_max_mois` is typically 160. A post with 1 doctor + 2 nurses already needs ~4.2 doctors and ~8.4 nurses. If the dataset is too small, Module 1 does not fail but uses slack (5000 per missing person-slot), and the nominal scenario will show `slacks_gardes_total > 0`. Check your files without solving:

```python
from models.module1_plne import staffing_diagnostic
print(staffing_diagnostic(data))   # columns: salle_id, categorie, heures_requises,
                                   # capacite_eligible, couverture, suffisant
```

The nominal scenario (S1) should have `suffisant == True` on all rows (the `TOTAL` rows too) with some margin, because rest-after-night rules reduce the usable hours.

### Member 7 – Testing

Scenario-specific checks for Module 1:
- **S2 (epidemic):** more `CHIR` patients → larger `cibles`; check priority ordering of what is scheduled and what is left out.
- **S5 (strike, `taux_absenteisme_extra=0.25`):** status stays `OPTIMAL`/`SUBOPTIMAL` (never a crash/`INFEASIBLE`), `slacks_gardes_total` ≥ nominal, elective surgeries are dropped before urgent ones.
- **Feedback loop:** with `semaines_bloquees_electif=[w]`, no elective `acte_id` has `semaine == w`.
- **Invariants to assert on any result:** no `(staff_id, creneau_t)` appears twice; no night on-call (`creneau_t % 3 == 2`, `type_salle == "GARDE"`) is followed by any shift at `creneau_t + 1`; `heures_par_staff[m] <= heures_max_mois[m]`; no surgery in a night slot; each surgery inside `[creneau_min, creneau_max]`.
- Determinism: same data + same config = same objective (absenteeism uses `np.random.default_rng(42)`, Gurobi `Seed=42`).

`tests/test_m1.py` already covers these on small instances; run `pytest tests/test_m1.py` before building end-to-end tests.

## 3. Important Rules for Integration

1. Use the official schemas from `core/schemas.py` (Member 1). No second `Module1Result`.
2. Keep the signature of `solve_module1_plne` unchanged.
3. Same IDs everywhere: services `URG`, `CHIR`, …; rooms/staff/acts exactly as in the CSV files.
4. Time convention: `t ∈ [0, 83]`; day `= t // 3 + 1`; week `= t // 21 + 1`; type `["M","A","N"][t % 3]` with durations 6/6/12 h. Use my `slot_*` helpers instead of rewriting this.
5. Costs and weights in DT, durations in hours.
6. Surgeries only in `M` or `A` slots; one surgery = one 6 h slot.
7. Check `status in STATUTS_EXPLOITABLES` before reading any DataFrame.
8. Do not modify `models/module1_plne.py` without coordinating with me.
9. Any change to a shared interface (columns, signature, parameter keys) must go through Member 1.

## 4. Data Required by Module 1 (CSV contracts)

| File | Columns I read | Notes |
| :--- | :--- | :--- |
| `personnel.csv` | `staff_id, nom, role, specialite, heures_max_mois, cout_creneau, jours_indispo` | `role` ∈ `MEDECIN`, `INFIRMIER` |
| `blocs_et_gardes.csv` | `salle_id, nom, type_salle, specialite_requise, min_medecins_garde, min_infirmiers_garde` | `type_salle` ∈ `BLOC`, `GARDE`; the two `min_*` may be missing (= 0) |
| `interventions.csv` (via `interventions_cibles_df`) | `acte_id, type_acte, specialite_requise, priorite, nb_infirmiers, creneau_min, creneau_max` | `acte_id` unique, else `ValueError` |

Eligibility rules implied by these files (please build the dataset accordingly):

| Need | Eligible staff |
| :--- | :--- |
| Surgeon for an intervention | `role=MEDECIN` and `specialite == specialite_requise` of the intervention |
| Operating room for an intervention | `specialite_requise` of the room is `ALL` or equal to the intervention's |
| Nurses in an operating room | `role=INFIRMIER` and `specialite=INF_BLOC` (exactly `nb_infirmiers` per surgery) |
| Doctor on an on-call post | `role=MEDECIN` and `specialite == specialite_requise` of the post (any doctor if `ALL`) |
| Nurse on an on-call post | `role=INFIRMIER` and `specialite=INF_GARDE` |

A missing or misspelt specialty never crashes the solver: the intervention is simply never schedulable (listed in `interventions_non_planifiees`) or the post is covered by slack.

## 5. Output Contract (`Module1Result`)

| Field | Content |
| :--- | :--- |
| `status` | `OPTIMAL`, `SUBOPTIMAL`, `INFEASIBLE`, `NO_SOLUTION` |
| `solve_time_sec`, `mip_gap`, `objective_value` | `mip_gap = 1.0` and `objective_value = 0.0` when there is no solution |
| `planning_blocs_df` | `acte_id, type_acte, bloc_id, creneau_t, jour, semaine, debut_dt, fin_dt, chirurgien (name), priorite` + extra `specialite` |
| `planning_staff_df` | `staff_id, nom, role, salle_id, creneau_t, jour, semaine, duree_h` + extras `debut_dt, fin_dt, type_salle` |
| `interventions_non_planifiees` | `acte_id` list (all targets if no solution) |
| `heures_par_staff` | `{staff_id: hours}` for **all** staff |
| `slacks_gardes_total` | `int`, missing doctor + nurse person-slots on on-call posts |

## 6. Modelling Choices Member 1 Should Validate

These are the only places where I made a decision the architecture document leaves open or where I extended it:

1. **Two slack variables on on-call posts:** `slack_garde[b,t]` (doctors) and `slack_garde_inf[b,t]` (nurses), because posts have both `min_medecins_garde` and `min_infirmiers_garde`. Penalty 5000 each; `slacks_gardes_total` is their sum. The contract of `Module1Result` is unchanged.
2. **Extra output columns** (listed in §5), always placed after the contractual columns.
3. **Extra status `NO_SOLUTION`** (time limit reached without any feasible solution). Treated like `INFEASIBLE` by the pipeline.
4. **Exact staffing:** an operating room uses exactly 1 surgeon and `nb_infirmiers` nurses per surgery; an on-call post uses exactly `min_*` people (no over-staffing).
5. **Absenteeism (`taux_absenteisme_extra`):** each (staff member, day) is unavailable with probability `taux`, drawn with `np.random.default_rng(42)`, on top of `jours_indispo`.
6. **Objective weights** are the official ones (`100 * r_k`, `alpha = cout_creneau` per slot, 5000 per slack). Consequence: a surgery is scheduled only if `100 * r_k` exceeds its staffing cost (e.g. surgeon 150 + 2 nurses × 80 = 310 DT → `r_k ≥ 4`). Low-priority interventions may stay unscheduled even with free capacity. The constants are at the top of the file (`POIDS_PRIORITE`, `PENALITE_SLACK_GARDE`, `FACTEUR_COUT_NUIT`) if we decide to change them together.
7. No other rule than the official ones (no daily maximum of consecutive slots, only the post-night rest).

## 7. Current Development Status

- [x] MILP model implemented (`x`, `y`, slack variables, all constraints of ARCHITECTURE §5.2).
- [x] Gurobi execution tested (small instances, restricted licence).
- [x] Unit tests in `tests/test_m1.py` (17 tests) passing.
- [x] Nominal-size model builds (≈12,700 variables for 4 weeks / 55 interventions).
- [ ] Solve time on the real nominal dataset (needs Member 6's `data/nominal/` and a full licence; target < 15 s at 1 % gap).
- [ ] Integration with the official pipeline (Link 1, Link 3, Link 4).
- [ ] Full end-to-end scenario testing (S1–S5).

**Main idea:** Module 1 turns the surgical target of Module 3 into a real schedule (who operates where and when, who is on call). Module 2 sizes its demand on what Module 1 actually scheduled; Modules 5 and 6 display and analyze the plan.
