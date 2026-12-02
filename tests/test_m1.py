
import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from core.schemas import HospitalData, ScenarioConfig  
from models import module1_plne as m1  

gurobi_required = pytest.mark.skipif(m1.gp is None, reason="gurobipy non installé")


# Fabrique d'instances
def make_data(weeks=1, hmax_urg=100, indispo_c1="", extra_cols=True, n_interv=5):
    personnel = []
    for i in range(1, 4):
        personnel.append(dict(staff_id=f"MED_U{i}", nom=f"Dr U{i}", role="MEDECIN",
                              specialite="URG", heures_max_mois=hmax_urg, cout_creneau=120.0, jours_indispo=""))
    personnel.append(dict(staff_id="MED_C1", nom="Dr C1", role="MEDECIN", specialite="CHIR_GEN",
                          heures_max_mois=60, cout_creneau=150.0, jours_indispo=indispo_c1))
    personnel.append(dict(staff_id="MED_C2", nom="Dr C2", role="MEDECIN", specialite="CHIR_GEN",
                          heures_max_mois=60, cout_creneau=150.0, jours_indispo=""))
    for i in range(1, 4):
        personnel.append(dict(staff_id=f"INF_G{i}", nom=f"Inf G{i}", role="INFIRMIER", specialite="INF_GARDE",
                              heures_max_mois=100, cout_creneau=80.0, jours_indispo=""))
        personnel.append(dict(staff_id=f"INF_B{i}", nom=f"Inf B{i}", role="INFIRMIER", specialite="INF_BLOC",
                              heures_max_mois=60, cout_creneau=80.0, jours_indispo=""))
    blocs = [
        dict(salle_id="BLOC_1", nom="Bloc 1", type_salle="BLOC", specialite_requise="CHIR_GEN",
             min_medecins_garde=0, min_infirmiers_garde=0),
        dict(salle_id="GARDE_URG", nom="Garde Urgences", type_salle="GARDE", specialite_requise="URG",
             min_medecins_garde=1, min_infirmiers_garde=1),
    ]
    prios = [10, 9, 8, 6, 5][:n_interv]
    interventions = [
        dict(acte_id=f"ACT_{i + 1:03d}", type_acte=f"Acte {i + 1}", specialite_requise="CHIR_GEN",
             priorite=p, nb_infirmiers=2, creneau_min=0, creneau_max=7 * 3 * weeks - 1)
        for i, p in enumerate(prios)
    ]
    empty = pd.DataFrame()
    return HospitalData(
        params={"horizon_semaines": weeks, "seuil_priorite_urgence": 8},
        services_df=empty, equipements_df=empty,
        personnel_df=pd.DataFrame(personnel), blocs_df=pd.DataFrame(blocs),
        interventions_df=pd.DataFrame(interventions), produits_df=empty,
        compatibilite_sang_df=empty, consommation_actes_df=empty, consommation_services_df=empty,
    )


def cfg(**kw):
    return ScenarioConfig(time_limit_sec=20, mip_gap=0.0, **kw)


# Utilitaires purs (sans Gurobi)
def test_time_helpers():
    assert m1.slot_to_day(0) == 1 and m1.slot_to_day(83) == 28
    assert m1.slot_to_week(20) == 1 and m1.slot_to_week(21) == 2 and m1.slot_to_week(83) == 4
    assert [m1.slot_type(t) for t in range(4)] == ["M", "A", "N", "M"]
    assert [m1.slot_duration(t) for t in range(3)] == [6.0, 6.0, 12.0]
    d0, f0 = m1.slot_bounds(0, "2026-12-01 08:00")
    assert d0 == pd.Timestamp("2026-12-01 08:00") and f0 == pd.Timestamp("2026-12-01 14:00")
    d2, f2 = m1.slot_bounds(2, "2026-12-01 08:00")
    assert d2 == pd.Timestamp("2026-12-01 20:00") and f2 == pd.Timestamp("2026-12-02 08:00")
    d3, _ = m1.slot_bounds(3, "2026-12-01 08:00")
    assert d3 == pd.Timestamp("2026-12-02 08:00")


def test_compute_n_chir():
    assert m1.compute_n_chir(3.7, 10) == 3
    assert m1.compute_n_chir(12.2, 5) == 5
    assert m1.compute_n_chir(-1.0, 5) == 0
    assert m1.compute_n_chir(2.9999999999, 10) == 3


def test_select_interventions_cibles_order():
    data = make_data()
    sel = m1.select_interventions_cibles(data, 3)
    assert list(sel["acte_id"]) == ["ACT_001", "ACT_002", "ACT_003"]
    assert m1.select_interventions_cibles(data, 0).empty
    assert len(m1.select_interventions_cibles(data, 999)) == 5
    # ex aequo : ordre d'arrivée conservé
    df = data.interventions_df.copy()
    df["priorite"] = 5
    data.interventions_df = df
    assert list(m1.select_interventions_cibles(data, 2)["acte_id"]) == ["ACT_001", "ACT_002"]


def test_parse_jours_indispo():
    assert m1._parse_jours_indispo("5;6;19") == {5, 6, 19}
    assert m1._parse_jours_indispo("") == set()
    assert m1._parse_jours_indispo(float("nan")) == set()
    assert m1._parse_jours_indispo(5.0) == {5}
    assert m1._parse_jours_indispo(" 2 ; 3 ") == {2, 3}


def test_absenteisme_reproductible():
    ids = ["A", "B", "C"]
    a = m1._absenteisme_extra(ids, 28, 0.25)
    b = m1._absenteisme_extra(list(reversed(ids)), 28, 0.25)
    assert a == b
    assert all(len(v) == 0 for v in m1._absenteisme_extra(ids, 28, 0.0).values())


def test_staffing_diagnostic():
    ok = m1.staffing_diagnostic(make_data())
    row = ok[(ok.salle_id == "GARDE_URG") & (ok.categorie == "MEDECIN")].iloc[0]
    assert row.heures_requises == 168.0 and row.capacite_eligible == 300.0 and row.suffisant
    bad = m1.staffing_diagnostic(make_data(hmax_urg=24))
    row = bad[(bad.salle_id == "GARDE_URG") & (bad.categorie == "MEDECIN")].iloc[0]
    assert not row.suffisant and row.couverture == pytest.approx(72 / 168)
    assert {"TOTAL"} <= set(bad.salle_id)


@gurobi_required
def test_missing_columns_raise():
    data = make_data()
    data.personnel_df = data.personnel_df.drop(columns=["heures_max_mois"])
    with pytest.raises(ValueError, match="heures_max_mois"):
        m1.solve_module1_plne(data, cfg(), data.interventions_df)


@gurobi_required
def test_duplicate_acte_raises():
    data = make_data()
    dup = pd.concat([data.interventions_df, data.interventions_df.head(1)])
    with pytest.raises(ValueError, match="dupliqué"):
        m1.solve_module1_plne(data, cfg(), dup)

# Résolution : cas nominal
@gurobi_required
def test_nominal_contract_and_constraints():
    data = make_data()
    res = m1.solve_module1_plne(data, cfg(), data.interventions_df)

    assert res.status == "OPTIMAL"
    assert res.slacks_gardes_total == 0
    assert res.interventions_non_planifiees == []
    assert list(res.planning_blocs_df.columns[: len(m1.COLS_PLANNING_BLOCS)]) == m1.COLS_PLANNING_BLOCS
    assert list(res.planning_staff_df.columns[: len(m1.COLS_PLANNING_STAFF)]) == m1.COLS_PLANNING_STAFF
    assert len(res.planning_blocs_df) == 5

    st = res.planning_staff_df
    # ubiquité : jamais 2 salles au même créneau
    assert st.groupby(["staff_id", "creneau_t"]).size().max() == 1
    # plafond d'heures + cohérence heures_par_staff
    hmax = data.personnel_df.set_index("staff_id")["heures_max_mois"]
    for sid, h in res.heures_par_staff.items():
        assert h <= hmax[sid] + 1e-6
        assert h == pytest.approx(st.loc[st.staff_id == sid, "duree_h"].sum())
    # garde couverte à CHAQUE créneau (1 médecin + 1 infirmier)
    g = st[st.salle_id == "GARDE_URG"]
    for t in range(21):
        gt = g[g.creneau_t == t]
        assert (gt.role == "MEDECIN").sum() == 1 and (gt.role == "INFIRMIER").sum() == 1
    # repos : aucune garde de nuit suivie d'un shift
    nights = g[g.creneau_t % 3 == 2]
    for r in nights.itertuples():
        assert st[(st.staff_id == r.staff_id) & (st.creneau_t == r.creneau_t + 1)].empty


@gurobi_required
def test_bloc_staffing_and_windows():
    data = make_data()
    res = m1.solve_module1_plne(data, cfg(), data.interventions_df)
    pb, st = res.planning_blocs_df, res.planning_staff_df
    spec = data.personnel_df.set_index("nom")["specialite"]
    assert pb.groupby(["bloc_id", "creneau_t"]).size().max() == 1  
    assert (pb.creneau_t % 3 != 2).all()  
    for r in pb.itertuples():
        assert spec[r.chirurgien] == "CHIR_GEN"
        at = st[(st.salle_id == r.bloc_id) & (st.creneau_t == r.creneau_t)]
        assert (at.role == "MEDECIN").sum() == 1
        assert (at.role == "INFIRMIER").sum() == 2  
        assert r.fin_dt - r.debut_dt == pd.Timedelta(hours=6)


@gurobi_required
def test_jours_indispo_respected():
    data = make_data(indispo_c1="1;2;3;4;5;6;7")
    res = m1.solve_module1_plne(data, cfg(), data.interventions_df)
    assert res.status == "OPTIMAL"
    assert not (res.planning_staff_df.staff_id == "MED_C1").any()


@gurobi_required
def test_semaines_bloquees_electif():
    data = make_data()
    res = m1.solve_module1_plne(data, cfg(), data.interventions_df, semaines_bloquees_electif=[1])
    planned = set(res.planning_blocs_df.acte_id)
    assert {"ACT_001", "ACT_002", "ACT_003"} <= planned
    assert set(res.interventions_non_planifiees) == {"ACT_004", "ACT_005"}


@gurobi_required
def test_empty_targets_plans_gardes_only():
    data = make_data()
    res = m1.solve_module1_plne(data, cfg(), data.interventions_df.iloc[0:0])
    assert res.status == "OPTIMAL"
    assert res.planning_blocs_df.empty
    assert list(res.planning_blocs_df.columns[:10]) == m1.COLS_PLANNING_BLOCS
    assert (res.planning_staff_df.salle_id == "GARDE_URG").all()


@gurobi_required
def test_no_target_df_none():
    data = make_data()
    res = m1.solve_module1_plne(data, cfg(), None)
    assert res.status == "OPTIMAL" and res.planning_blocs_df.empty


# Résolution : scénarios de crise (les slacks évitent INFEASIBLE)
@gurobi_required
def test_greve_uses_slacks_and_is_reproducible():
    data = make_data()
    c = cfg(taux_absenteisme_extra=0.9)
    r1 = m1.solve_module1_plne(data, c, data.interventions_df)
    r2 = m1.solve_module1_plne(data, c, data.interventions_df)
    assert r1.status in m1.STATUTS_EXPLOITABLES
    assert r1.slacks_gardes_total > 0
    assert r1.slacks_gardes_total == r2.slacks_gardes_total
    assert r1.objective_value == pytest.approx(r2.objective_value)


@gurobi_required
def test_insufficient_hours_gives_slack_not_infeasible():
    data = make_data(hmax_urg=24)  # 3 médecins x 24 h << 168 h de garde à couvrir
    res = m1.solve_module1_plne(data, cfg(), data.interventions_df)
    assert res.status in m1.STATUTS_EXPLOITABLES
    assert res.slacks_gardes_total > 0

# Taille du modèle nominal (construction seule : pas de limite de licence à la construction)
@gurobi_required
def test_nominal_size_model_builds():
    """Instance de taille nominale (4 semaines, ~22 soignants, 4 blocs, 2 gardes, 55 actes)."""
    weeks, pers = 4, []
    specs_doc = ["CHIR_GEN"] * 4 + ["CHIR_CARD"] * 3 + ["URG"] * 6
    for i, sp in enumerate(specs_doc):
        pers.append(dict(staff_id=f"MED_{i:02d}", nom=f"Dr {i}", role="MEDECIN", specialite=sp,
                         heures_max_mois=160, cout_creneau=120.0, jours_indispo=""))
    for i in range(5):
        pers.append(dict(staff_id=f"INFB_{i}", nom=f"InfB {i}", role="INFIRMIER", specialite="INF_BLOC",
                         heures_max_mois=160, cout_creneau=80.0, jours_indispo=""))
    for i in range(8):
        pers.append(dict(staff_id=f"INFG_{i}", nom=f"InfG {i}", role="INFIRMIER", specialite="INF_GARDE",
                         heures_max_mois=160, cout_creneau=80.0, jours_indispo=""))
    rooms = [
        dict(salle_id="BLOC_1", nom="B1", type_salle="BLOC", specialite_requise="CHIR_GEN"),
        dict(salle_id="BLOC_2", nom="B2", type_salle="BLOC", specialite_requise="CHIR_GEN"),
        dict(salle_id="BLOC_3", nom="B3", type_salle="BLOC", specialite_requise="CHIR_CARD"),
        dict(salle_id="BLOC_4", nom="B4", type_salle="BLOC", specialite_requise="ALL"),
        dict(salle_id="GARDE_URG", nom="GU", type_salle="GARDE", specialite_requise="URG",
             min_medecins_garde=1, min_infirmiers_garde=2),
        dict(salle_id="GARDE_CARD", nom="GC", type_salle="GARDE", specialite_requise="CHIR_CARD",
             min_medecins_garde=1, min_infirmiers_garde=1),
    ]
    iv = [dict(acte_id=f"ACT_{i:03d}", type_acte="x", specialite_requise="CHIR_CARD" if i % 3 == 0 else "CHIR_GEN",
               priorite=1 + i % 10, nb_infirmiers=2, creneau_min=0, creneau_max=83) for i in range(55)]
    empty = pd.DataFrame()
    data = HospitalData({"horizon_semaines": weeks}, empty, empty, pd.DataFrame(pers), pd.DataFrame(rooms),
                        pd.DataFrame(iv), empty, empty, empty, empty)
    inst = m1._prepare_instance(data, cfg(), data.interventions_df, None)
    model, h = m1._build_model(inst)
    n_vars = model.NumVars
    print(f"\n[nominal-size] variables={n_vars} (x={len(h.x)}, y={len(h.y)}), contraintes={model.NumConstrs}")
    assert 0 < n_vars < 200_000
