
from types import SimpleNamespace

import pandas as pd

from models.module3_pl import solve_module3_pl


def make_test_data():
    """Create a small artificial hospital dataset."""

    services_df = pd.DataFrame([
        {
            "service_id": "URG",
            "cout_patient": 100.0,
            "cout_pharma_patient": 10.0,
            "poids_priorite": 2.0,
            "demande_min": 0.0,
            "demande_max": 10.0,
            "besoin_IRM_h": 1.0,
            "besoin_SCAN_h": 1.0,
        },
        {
            "service_id": "CHIR",
            "cout_patient": 100.0,
            "cout_pharma_patient": 10.0,
            "poids_priorite": 1.0,
            "demande_min": 0.0,
            "demande_max": 10.0,
            "besoin_IRM_h": 1.0,
            "besoin_SCAN_h": 1.0,
        },
    ])

    equipements_df = pd.DataFrame([
        {
            "equip_id": "IRM",
            "heures_dispo_mois": 10.0,
        },
        {
            "equip_id": "SCAN",
            "heures_dispo_mois": 10.0,
        },
    ])

    return SimpleNamespace(
        params={"budget_total_mensuel": 1000.0},
        services_df=services_df,
        equipements_df=equipements_df,
    )


def make_test_config():
    return SimpleNamespace(
        facteur_budget=1.0,
        facteur_demande_services={},
        facteur_dispo_equipements={},
        time_limit_sec=30,
    )


def test_module3_returns_optimal_solution():
    data = make_test_data()
    config = make_test_config()

    result = solve_module3_pl(data, config)

    assert result.status == "OPTIMAL"
    assert result.objective_value > 0

    assert set(result.patients_par_service) == {"URG", "CHIR"}

    assert result.budget_pharma >= 0

    assert not result.heures_equipements_df.empty

    # No service can exceed its maximum demand.
    assert result.patients_par_service["URG"] <= 10.0 + 1e-6
    assert result.patients_par_service["CHIR"] <= 10.0 + 1e-6

    # All allocations must be non-negative.
    for patients in result.patients_par_service.values():
        assert patients >= -1e-6
