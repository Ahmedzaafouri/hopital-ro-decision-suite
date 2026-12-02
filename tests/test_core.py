"""Tests du socle (Membre 1) : chargement/validation, liens du pipeline, solveur, mocks."""
import os
from pathlib import Path

import pandas as pd
import pytest

from core import data_loader as dl
from core import pipeline
from core.schemas import Module1Result, Module2Result, Module3Result, PipelineResult, ScenarioConfig

ROOT = Path(__file__).resolve().parents[1]
NOMINAL = ROOT / "data" / "nominal"


@pytest.fixture(scope="module")
def data():
    return dl.load_hospital_data(NOMINAL)


# ------------------------------------------------------------------ data_loader
def test_nominal_dataset_is_valid_and_sized_as_specified(data):
    assert len(data.services_df) == 4 and set(data.equipements_df["equip_id"]) == {"IRM", "SCAN"}
    assert 18 <= len(data.personnel_df) <= 25
    assert (data.blocs_df["type_salle"] == "BLOC").sum() == 4 and (data.blocs_df["type_salle"] == "GARDE").sum() == 2
    assert 45 <= len(data.interventions_df) <= 60
    assert len(data.produits_df) == 8
    assert dl.validate_hospital_data(data) == []


def test_excel_roundtrip(data, tmp_path):
    path = tmp_path / "donnees.xlsx"
    path.write_bytes(dl.to_excel_bytes(data))
    again = dl.load_hospital_data(path)
    pd.testing.assert_frame_equal(again.services_df, data.services_df, check_dtype=False)
    assert again.params["budget_total_mensuel"] == data.params["budget_total_mensuel"]


def _broken(data, field, fn):
    frames = {"params": dict(data.params)}
    for f in dl.FILE_TO_FIELD.values():
        frames[f] = getattr(data, f).copy()
    frames[field] = fn(frames[field])
    return frames


@pytest.mark.parametrize("field, fn, message", [
    ("services_df", lambda d: d.drop(columns=["cout_patient"]), "colonnes manquantes"),
    ("services_df", lambda d: d.assign(cout_patient=-1.0), "valeurs négatives"),
    ("personnel_df", lambda d: pd.concat([d, d.head(1)]), "dupliqués"),
    ("services_df", lambda d: d.drop(columns=["besoin_IRM_h"]), "besoin_IRM_h"),
    ("interventions_df", lambda d: d.assign(creneau_min=80, creneau_max=10), "creneau_min > creneau_max"),
    ("consommation_actes_df", lambda d: d.assign(prod_id="INCONNU"), "produits inconnus"),
    ("services_df", lambda d: d.assign(demande_min=1e6), "demande_min > demande_max"),
])
def test_validation_errors_are_readable(data, field, fn, message):
    with pytest.raises(dl.DataValidationError, match=message):
        dl.load_hospital_data(_broken(data, field, fn))


def test_missing_file_is_reported(data):
    frames = {"params": data.params, "services_df": data.services_df}
    with pytest.raises(dl.DataValidationError, match="manquant"):
        dl.build_hospital_data(frames)


# ------------------------------------------------------------------ liens
def test_link1_selection_by_priority(data):
    assert pipeline.compute_n_chir(40.9999999999, 60) == 41
    assert pipeline.compute_n_chir(70.2, 60) == 60
    k = pipeline.select_interventions_cibles(data, 10)
    assert len(k) == 10
    assert k["priorite"].is_monotonic_decreasing
    assert k["priorite"].min() >= data.interventions_df["priorite"].nlargest(10).min()


def test_link3_weekly_demand_formula(data):
    from types import SimpleNamespace

    plan = pd.DataFrame([{"acte_id": "X", "type_acte": "Pontage coronarien", "semaine": 2}])
    m1 = SimpleNamespace(planning_blocs_df=plan)
    m3 = SimpleNamespace(patients_par_service={"URG": 400.0})
    d = pipeline.compute_weekly_demand(data, m3, m1).set_index(["prod_id", "semaine"])["demande"]
    # beta(Pontage, O+) = 1.6 en semaine 2 ; delta(URG, O+) = 0.06 * 400 / 4 = 6 chaque semaine
    assert d["SANG_O_POS", 1] == pytest.approx(6.0)
    assert d["SANG_O_POS", 2] == pytest.approx(7.6)
    assert d["PLAQ_STD", 2] == pytest.approx(1.0 + 0.01 * 400 / 4)


# ------------------------------------------------------------------ mock pipeline (contrat complet)
def test_mock_pipeline_contract(data):
    res = pipeline.run_full_pipeline(data, ScenarioConfig(activer_boucle_feedback=True), use_mock=True)
    assert isinstance(res, PipelineResult)
    assert isinstance(res.m3, Module3Result) and isinstance(res.m1, Module1Result) and isinstance(res.m2, Module2Result)
    assert res.m2.alertes_rupture and res.feedback_triggered  # exigence 1.7 (démo des alertes)
    assert res.m2.stocks_df["prod_id"].nunique() >= 2
    assert {"debut_dt", "fin_dt"} <= set(res.m1.planning_blocs_df.columns)
    assert res.m3.prix_duaux and res.kpis
    assert all(isinstance(v, float) for v in res.kpis.values())


def test_pipeline_module_does_not_import_gurobi_at_top_level():
    src = (ROOT / "core" / "pipeline.py").read_text(encoding="utf-8")
    top_imports = [ln for ln in src.splitlines() if ln.startswith(("import ", "from "))]
    assert not any("gurobipy" in ln or "models" in ln for ln in top_imports), top_imports


# ------------------------------------------------------------------ solveur (Gurobi + repli HiGHS)
gp = pytest.importorskip("gurobipy")


def _small_lp():
    m = gp.Model()
    m.Params.OutputFlag = 0
    x, y = m.addVar(name="x"), m.addVar(name="y")
    c1 = m.addConstr(x + 2 * y <= 10)
    c2 = m.addConstr(3 * x + y <= 15)
    m.setObjective(2 * x + 3 * y, gp.GRB.MAXIMIZE)
    return m, x, (c1, c2)


@pytest.mark.parametrize("mode", ["auto", "highs"])
def test_solver_same_optimum_and_duals(mode, monkeypatch):
    from core.solver import optimize

    monkeypatch.setenv("RO_SOLVER", mode)
    m, x, cs = _small_lp()
    sol = optimize(m)
    assert sol.status == "OPTIMAL"
    assert sol.obj == pytest.approx(17.0)
    assert sol.value(x) == pytest.approx(4.0)
    assert [sol.dual(c) for c in cs] == pytest.approx([1.4, 0.2])


def test_solver_falls_back_when_model_exceeds_restricted_license(monkeypatch):
    from core.solver import optimize

    monkeypatch.setenv("RO_SOLVER", "auto")
    m = gp.Model()
    m.Params.OutputFlag = 0
    z = m.addVars(2500, vtype=gp.GRB.BINARY)
    m.addConstrs(z[i] + z[i + 1] <= 1 for i in range(2499))
    m.setObjective(z.sum(), gp.GRB.MAXIMIZE)
    sol = optimize(m, time_limit=20, start={z[i]: 1.0 for i in range(0, 2500, 2)})
    assert sol.has_solution and sol.obj == pytest.approx(1250.0)
    assert sol.expr(z.sum()) == pytest.approx(1250.0)


def test_m1_decomposition_is_exact_partition(data):
    from models import module1_plne as m1

    k = pipeline.select_interventions_cibles(data, 40)
    inst = m1._prepare_instance(data, ScenarioConfig(), k, None)
    subs = m1._split_instance(inst)
    assert len(subs) == 2  # blocs (chirurgiens + IBODE) | gardes (urgentistes, cardiologues, IDE de garde)
    rooms = [r.salle_id for s in subs for r in s.rooms]
    assert sorted(rooms) == sorted(r.salle_id for r in inst.rooms)
    staff = [sid for s in subs for sid in s.staff]
    assert len(staff) == len(set(staff))  # aucun soignant partagé entre sous-problèmes
    ivs = [kid for s in subs for kid in s.interventions]
    assert sorted(ivs) == sorted(inst.interventions)
