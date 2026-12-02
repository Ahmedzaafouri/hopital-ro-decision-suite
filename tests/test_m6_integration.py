"""
Tests de contrat M6 avec les interfaces de résultats M1/M2/M3 et M5.
Lancer depuis la racine du dépôt :
    python -m pytest tests/test_m6_integration.py -v

Ces tests utilisent des résultats synthétiques conformes aux contrats transmis.
Ils vérifient les signatures, les colonnes consommées, les KPIs et les figures.
Ils ne remplacent pas un test de bout en bout avec Gurobi et le pipeline réel.
"""
from types import SimpleNamespace
import json
from pathlib import Path

import pandas as pd
import pytest
import plotly.graph_objects as go

from core.kpi_calculator import compute_all_kpis
from viz.gantt_blocs import plot_gantt_blocs, plot_gantt_personnel
from viz.charts_resources import plot_allocation_resources
from viz.charts_stocks import plot_stocks_evolution


ROOT = Path(__file__).resolve().parents[1]
NOMINAL = ROOT / "data" / "nominal"


@pytest.fixture
def sample_data():
    return SimpleNamespace(
        params={"n_bloc_rooms": 4, "budget_total_mensuel": 850000.0},
        services_df=pd.DataFrame([
            {"service_id": "URG", "besoin_IRM_h": 0.01},
            {"service_id": "CHIR", "besoin_IRM_h": 0.02},
        ]),
        equipements_df=pd.DataFrame([
            {"equip_id": "IRM", "heures_dispo_mois": 420.0},
        ]),
        personnel_df=pd.DataFrame([
            {"staff_id": "MED01"}, {"staff_id": "INF01"},
        ]),
        produits_df=pd.DataFrame([
            {"prod_id": "MED001"}, {"prod_id": "MED002"},
        ]),
    )


@pytest.fixture
def sample_results():
    m1 = SimpleNamespace(
        status="OPTIMAL",
        solve_time_sec=1.25,
        planning_blocs_df=pd.DataFrame([
            {
                "acte_id": "ACT001", "type_acte": "M", "bloc_id": "BLOC01",
                "jour": 0, "semaine": 1, "debut_dt": pd.Timestamp("2027-01-04 08:00"),
                "fin_dt": pd.Timestamp("2027-01-04 10:00"), "chirurgien": "MED01",
                "priorite": 1,
            }
        ]),
        planning_staff_df=pd.DataFrame([
            {
                "staff_id": "MED01", "nom": "Dr Test", "role": "Médecin",
                "salle_id": "BLOC01", "jour": 0, "semaine": 1,
                "debut_dt": pd.Timestamp("2027-01-04 08:00"),
                "fin_dt": pd.Timestamp("2027-01-04 10:00"), "duree_h": 2.0,
            }
        ]),
        interventions_non_planifiees=[],
        heures_par_staff={"MED01": 2.0, "INF01": 0.0},
        slacks_gardes_total={},
    )
    m2 = SimpleNamespace(
        status="OPTIMAL",
        solve_time_sec=0.8,
        decomposition_couts={},
        commandes_df=pd.DataFrame([
            {"prod_id": "MED001", "semaine": 1, "commande_declenchee": 1,
             "quantite_commandee": 100}
        ]),
        stocks_df=pd.DataFrame([
            {"prod_id": "MED001", "semaine": 1, "age": 0, "stock_fin": 120,
             "perime": 0, "rupture": 0, "demande": 80},
            {"prod_id": "MED001", "semaine": 2, "age": 0, "stock_fin": 90,
             "perime": 0, "rupture": 5, "demande": 115},
        ]),
        substitutions_df=pd.DataFrame(columns=["semaine", "prod_donneur",
                                                "prod_receveur", "quantite"]),
        alertes_rupture=["Rupture MED001 semaine 2 : manque 5 unités"],
    )
    m3 = SimpleNamespace(
        status="OPTIMAL",
        solve_time_sec=0.5,
        objective_value=100.0,
        patients_par_service={"URG": 120.0, "CHIR": 40.0},
        budget_par_service={"URG": 50000.0, "CHIR": 80000.0},
        budget_pharma=20000.0,
        heures_equipements_df=pd.DataFrame([
            {"equip_id": "IRM", "service_id": "CARD", "heures_allouees": 80.0}
        ]),
        prix_duaux={"budget": 1.2},
        slacks_demande_min={},
        iis_constraints=[],
    )
    return m1, m2, m3


def test_nominal_files_exist_and_json_is_readable():
    expected = [
        "parametres_globaux.json", "services.csv", "equipements.csv",
        "personnel.csv", "blocs_et_gardes.csv", "interventions.csv",
        "produits_critiques.csv", "compatibilite_sang.csv",
        "consommation_actes.csv", "consommation_services.csv",
    ]
    for name in expected:
        assert (NOMINAL / name).is_file(), f"Fichier nominal manquant : {name}"
    with (NOMINAL / "parametres_globaux.json").open(encoding="utf-8") as f:
        params = json.load(f)
    assert params["budget_total_mensuel"] > 0


def test_equipment_columns_match_equipment_ids():
    services = pd.read_csv(NOMINAL / "services.csv")
    equipment = pd.read_csv(NOMINAL / "equipements.csv")
    for equip_id in equipment["equip_id"].astype(str):
        assert f"besoin_{equip_id}_h" in services.columns


def test_kpi_contract_is_stable_and_finite(sample_data, sample_results):
    m1, m2, m3 = sample_results
    result = compute_all_kpis(sample_data, m3, m1, m2)
    assert isinstance(result, dict)
    assert result
    assert all(isinstance(k, str) for k in result)
    assert all(isinstance(v, float) for v in result.values())
    assert all(pd.notna(v) and abs(v) != float("inf") for v in result.values())

    # Le contrat exige les mêmes libellés quel que soit le scénario.
    empty_m1 = SimpleNamespace(
        planning_blocs_df=pd.DataFrame(), planning_staff_df=pd.DataFrame(),
        interventions_non_planifiees=[], heures_par_staff={}
    )
    empty_m2 = SimpleNamespace(stocks_df=pd.DataFrame(), commandes_df=pd.DataFrame(),
                               alertes_rupture=[])
    empty_m3 = SimpleNamespace(patients_par_service={}, budget_par_service={},
                               budget_pharma=0.0, heures_equipements_df=pd.DataFrame())
    result_empty = compute_all_kpis(sample_data, empty_m3, empty_m1, empty_m2)
    assert result.keys() == result_empty.keys()


def test_all_visualizations_return_plotly_figures(sample_data, sample_results):
    m1, m2, m3 = sample_results
    figures = [
        plot_gantt_blocs(m1.planning_blocs_df),
        plot_gantt_personnel(m1.planning_staff_df),
        plot_allocation_resources(m3, sample_data),
        plot_stocks_evolution(m2, "MED001"),
    ]
    assert all(isinstance(fig, go.Figure) for fig in figures)


def test_empty_visualizations_do_not_crash():
    figures = [
        plot_gantt_blocs(pd.DataFrame()),
        plot_gantt_personnel(pd.DataFrame()),
        plot_allocation_resources(None, None),
        plot_stocks_evolution(None, "MED001"),
    ]
    assert all(isinstance(fig, go.Figure) for fig in figures)
    assert all(fig.layout.title.text == "Aucune donnée" for fig in figures)


def test_expected_m5_import_paths():
    # Correspond exactement aux chemins de recherche indiqués dans ui/components.py.
    import viz.gantt_blocs
    import viz.charts_resources
    import viz.charts_stocks

    assert callable(viz.gantt_blocs.plot_gantt_blocs)
    assert callable(viz.gantt_blocs.plot_gantt_personnel)
    assert callable(viz.charts_resources.plot_allocation_resources)
    assert callable(viz.charts_stocks.plot_stocks_evolution)
