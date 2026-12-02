"""
Suite de tests unitaires et fonctionnels pour le Module 2 (PLM - Stocks périssables).
Propriétaire : Membre 4
"""

import pandas as pd
import pytest

from core.schemas import HospitalData, Module2Result, ScenarioConfig
from models.module2_plm import solve_module2_plm


def _make_base_hospital_data(
    produits_rows: list[dict],
    compat_rows: list[dict] | None = None,
    cap_froid: float = 500.0,
    horizon: int = 4,
) -> HospitalData:
    """Construit un objet HospitalData minimal valide pour les tests du Module 2."""
    params = {
        "budget_total_mensuel": 850000.0,
        "capacite_chambre_froide": cap_froid,
        "horizon_semaines": horizon,
        "penalite_substitution_sang": 25.0,
        "penalite_rupture_stock": 5000.0,
        "penalite_depassement_budget": 10000.0,
        "seuil_priorite_urgence": 8,
        "gurobi_time_limit_sec": 15,
        "gurobi_mip_gap": 0.001,
    }
    produits_df = pd.DataFrame(produits_rows)
    if compat_rows:
        compat_df = pd.DataFrame(compat_rows)
    else:
        compat_df = pd.DataFrame(
            columns=["prod_donneur", "prod_receveur", "compatible", "penalite_sub"]
        )

    return HospitalData(
        params=params,
        services_df=pd.DataFrame(),
        equipements_df=pd.DataFrame(),
        personnel_df=pd.DataFrame(),
        blocs_df=pd.DataFrame(),
        interventions_df=pd.DataFrame(),
        produits_df=produits_df,
        compatibilite_sang_df=compat_df,
        consommation_actes_df=pd.DataFrame(),
        consommation_services_df=pd.DataFrame(),
    )


def _default_products() -> list[dict]:
    return [
        {
            "prod_id": "SANG_O_NEG",
            "nom": "Poches Sang O-",
            "categorie": "SANG",
            "duree_vie_semaines": 4,
            "cout_fixe_livraison": 300.0,
            "cout_unitaire": 80.0,
            "cout_stockage": 4.0,
            "penalite_peremption": 150.0,
            "volume_unitaire": 0.5,
            "stock_securite": 5.0,
            "stock_initial_age1": 10.0,
        },
        {
            "prod_id": "SANG_A_POS",
            "nom": "Poches Sang A+",
            "categorie": "SANG",
            "duree_vie_semaines": 4,
            "cout_fixe_livraison": 300.0,
            "cout_unitaire": 75.0,
            "cout_stockage": 4.0,
            "penalite_peremption": 150.0,
            "volume_unitaire": 0.5,
            "stock_securite": 5.0,
            "stock_initial_age1": 10.0,
        },
        {
            "prod_id": "ANESTH_PROP",
            "nom": "Propofol 200mg",
            "categorie": "MEDICAMENT",
            "duree_vie_semaines": 6,
            "cout_fixe_livraison": 150.0,
            "cout_unitaire": 20.0,
            "cout_stockage": 1.0,
            "penalite_peremption": 40.0,
            "volume_unitaire": 0.2,
            "stock_securite": 10.0,
            "stock_initial_age1": 20.0,
        },
    ]


def _default_compat() -> list[dict]:
    return [
        {"prod_donneur": "SANG_O_NEG", "prod_receveur": "SANG_O_NEG", "compatible": 1, "penalite_sub": 0.0},
        {"prod_donneur": "SANG_O_NEG", "prod_receveur": "SANG_A_POS", "compatible": 1, "penalite_sub": 25.0},
        {"prod_donneur": "SANG_A_POS", "prod_receveur": "SANG_A_POS", "compatible": 1, "penalite_sub": 0.0},
        {"prod_donneur": "SANG_A_POS", "prod_receveur": "SANG_O_NEG", "compatible": 0, "penalite_sub": 999.0},
    ]


# ---------------------------------------------------------------------------
# Test 1 : Cas nominal
# ---------------------------------------------------------------------------
def test_1_cas_nominal():
    data = _make_base_hospital_data(_default_products(), _default_compat())
    config = ScenarioConfig(nom_scenario="Nominal")
    demande_df = pd.DataFrame(
        [
            {"prod_id": p, "semaine": w, "demande": 12.0}
            for p in ["SANG_O_NEG", "SANG_A_POS", "ANESTH_PROP"]
            for w in [1, 2, 3, 4]
        ]
    )

    res = solve_module2_plm(data, config, demande_df, budget_pharma_max=50000.0)

    assert isinstance(res, Module2Result)
    assert res.status == "OPTIMAL"
    assert res.cout_total > 0.0
    assert res.alertes_rupture == []
    assert res.decomposition_couts["rupture"] == 0.0
    assert res.decomposition_couts["depassement_budget"] == 0.0
    assert set(res.commandes_df.columns) == {
        "prod_id",
        "semaine",
        "commande_declenchee",
        "quantite_commandee",
    }
    assert set(res.stocks_df.columns) == {
        "prod_id",
        "semaine",
        "age",
        "stock_fin",
        "perime",
        "rupture",
        "demande",
    }


# ---------------------------------------------------------------------------
# Test 2 : Budget réduit (activation slack budgétaire et pénalité)
# ---------------------------------------------------------------------------
def test_2_budget_reduit():
    data = _make_base_hospital_data(_default_products(), _default_compat())
    config = ScenarioConfig(nom_scenario="Budget_Serre")
    demande_df = pd.DataFrame(
        [
            {"prod_id": p, "semaine": w, "demande": 15.0}
            for p in ["SANG_O_NEG", "SANG_A_POS", "ANESTH_PROP"]
            for w in [1, 2, 3, 4]
        ]
    )

    # Budget très faible (500 DT) insuffisant pour couvrir les achats nécessaires
    res = solve_module2_plm(data, config, demande_df, budget_pharma_max=500.0)

    assert res.status == "OPTIMAL"
    assert res.decomposition_couts["depassement_budget"] > 0.0
    depenses_reelles = res.decomposition_couts["fixes"] + res.decomposition_couts["achats"]
    assert depenses_reelles > 500.0


# ---------------------------------------------------------------------------
# Test 3 : Péremption contrôlée
# ---------------------------------------------------------------------------
def test_3_peremption():
    # Produit avec durée de vie de 2 semaines, stock initial = 30, demande = 0
    prods = [
        {
            "prod_id": "PLAQUETTES",
            "nom": "Concentré Plaquettaire",
            "categorie": "SANG",
            "duree_vie_semaines": 2,
            "cout_fixe_livraison": 200.0,
            "cout_unitaire": 100.0,
            "cout_stockage": 5.0,
            "penalite_peremption": 300.0,
            "volume_unitaire": 0.5,
            "stock_securite": 0.0,
            "stock_initial_age1": 30.0,
        }
    ]
    data = _make_base_hospital_data(prods, horizon=3)
    config = ScenarioConfig()
    demande_df = pd.DataFrame(
        [{"prod_id": "PLAQUETTES", "semaine": w, "demande": 0.0} for w in [1, 2, 3]]
    )

    res = solve_module2_plm(data, config, demande_df, budget_pharma_max=20000.0)

    assert res.status == "OPTIMAL"
    # Stock initial (âge 1 à w=0) passe à âge 2 en fin de semaine 1 -> périme en semaine 1
    perime_w1 = res.stocks_df[
        (res.stocks_df["prod_id"] == "PLAQUETTES")
        & (res.stocks_df["semaine"] == 1)
        & (res.stocks_df["age"] == 2)
    ]["perime"].iloc[0]

    assert perime_w1 == pytest.approx(30.0, abs=1e-4)
    assert res.decomposition_couts["peremption"] == pytest.approx(30.0 * 300.0, abs=1e-2)


# ---------------------------------------------------------------------------
# Test 4 : Substitution sanguine compatible et pénalisée
# ---------------------------------------------------------------------------
def test_4_substitution_compatible():
    # Pas de stock initial ni de commande possible sur A+ (budget limité au strict nécessaire
    # pour utiliser le stock initial de O- afin de couvrir la demande de A+)
    prods = [
        {
            "prod_id": "SANG_O_NEG",
            "nom": "O-",
            "categorie": "SANG",
            "duree_vie_semaines": 4,
            "cout_fixe_livraison": 5000.0,
            "cout_unitaire": 500.0,
            "cout_stockage": 1.0,
            "penalite_peremption": 150.0,
            "volume_unitaire": 0.5,
            "stock_securite": 0.0,
            "stock_initial_age1": 20.0,
        },
        {
            "prod_id": "SANG_A_POS",
            "nom": "A+",
            "categorie": "SANG",
            "duree_vie_semaines": 4,
            "cout_fixe_livraison": 5000.0,
            "cout_unitaire": 500.0,
            "cout_stockage": 1.0,
            "penalite_peremption": 150.0,
            "volume_unitaire": 0.5,
            "stock_securite": 0.0,
            "stock_initial_age1": 0.0,
        },
    ]
    data = _make_base_hospital_data(prods, _default_compat(), horizon=1)
    config = ScenarioConfig()
    demande_df = pd.DataFrame(
        [
            {"prod_id": "SANG_O_NEG", "semaine": 1, "demande": 0.0},
            {"prod_id": "SANG_A_POS", "semaine": 1, "demande": 10.0},
        ]
    )

    res = solve_module2_plm(data, config, demande_df, budget_pharma_max=10000.0)

    assert res.status == "OPTIMAL"
    assert res.alertes_rupture == []
    assert not res.substitutions_df.empty
    row = res.substitutions_df.iloc[0]
    assert row["prod_donneur"] == "SANG_O_NEG"
    assert row["prod_receveur"] == "SANG_A_POS"
    assert row["quantite"] == pytest.approx(10.0, abs=1e-4)
    assert res.decomposition_couts["substitution"] == pytest.approx(10.0 * 25.0, abs=1e-2)


# ---------------------------------------------------------------------------
# Test 5 : Substitution sanguine incompatible interdite
# ---------------------------------------------------------------------------
def test_5_substitution_incompatible():
    # A+ a du stock mais O- n'en a pas. A+ ne peut PAS substituer O-.
    prods = [
        {
            "prod_id": "SANG_O_NEG",
            "nom": "O-",
            "categorie": "SANG",
            "duree_vie_semaines": 4,
            "cout_fixe_livraison": 50000.0,
            "cout_unitaire": 5000.0,
            "cout_stockage": 1.0,
            "penalite_peremption": 150.0,
            "volume_unitaire": 0.5,
            "stock_securite": 0.0,
            "stock_initial_age1": 0.0,
        },
        {
            "prod_id": "SANG_A_POS",
            "nom": "A+",
            "categorie": "SANG",
            "duree_vie_semaines": 4,
            "cout_fixe_livraison": 50000.0,
            "cout_unitaire": 5000.0,
            "cout_stockage": 1.0,
            "penalite_peremption": 150.0,
            "volume_unitaire": 0.5,
            "stock_securite": 0.0,
            "stock_initial_age1": 25.0,
        },
    ]
    data = _make_base_hospital_data(prods, _default_compat(), horizon=1)
    config = ScenarioConfig()
    demande_df = pd.DataFrame(
        [
            {"prod_id": "SANG_O_NEG", "semaine": 1, "demande": 8.0},
            {"prod_id": "SANG_A_POS", "semaine": 1, "demande": 0.0},
        ]
    )

    res = solve_module2_plm(data, config, demande_df, budget_pharma_max=0.0)

    assert res.status == "OPTIMAL"
    # Aucune substitution A+ -> O- ne doit avoir lieu
    if not res.substitutions_df.empty:
        bad = res.substitutions_df[
            (res.substitutions_df["prod_donneur"] == "SANG_A_POS")
            & (res.substitutions_df["prod_receveur"] == "SANG_O_NEG")
        ]
        assert bad.empty
    # La demande de O- finit donc en rupture
    rup_o_neg = res.stocks_df[
        (res.stocks_df["prod_id"] == "SANG_O_NEG")
        & (res.stocks_df["semaine"] == 1)
        & (res.stocks_df["age"] == 1)
    ]["rupture"].iloc[0]
    assert rup_o_neg == pytest.approx(8.0, abs=1e-4)


# ---------------------------------------------------------------------------
# Test 6 : Rupture et génération d'alerte
# ---------------------------------------------------------------------------
def test_6_rupture_et_alerte():
    # Budget nul + pénalité budget très élevée > pénalité rupture -> force une rupture
    prods = [
        {
            "prod_id": "SANG_B_NEG",
            "nom": "B-",
            "categorie": "SANG",
            "duree_vie_semaines": 4,
            "cout_fixe_livraison": 300.0,
            "cout_unitaire": 100.0,
            "cout_stockage": 2.0,
            "penalite_peremption": 150.0,
            "penalite_rupture": 500.0,
            "volume_unitaire": 0.5,
            "stock_securite": 0.0,
            "stock_initial_age1": 2.0,
        }
    ]
    data = _make_base_hospital_data(prods, horizon=2)
    data.params["penalite_depassement_budget"] = 100000.0
    config = ScenarioConfig()
    demande_df = pd.DataFrame(
        [
            {"prod_id": "SANG_B_NEG", "semaine": 1, "demande": 7.0},
            {"prod_id": "SANG_B_NEG", "semaine": 2, "demande": 0.0},
        ]
    )

    res = solve_module2_plm(data, config, demande_df, budget_pharma_max=0.0)

    assert res.status == "OPTIMAL"
    assert len(res.alertes_rupture) >= 1
    assert "SANG_B_NEG" in res.alertes_rupture[0]
    assert "semaine 1" in res.alertes_rupture[0]
    assert "5.00" in res.alertes_rupture[0]


# ---------------------------------------------------------------------------
# Test 7 : Conservation exacte de la masse
# ---------------------------------------------------------------------------
def test_7_conservation_masse():
    data = _make_base_hospital_data(_default_products(), _default_compat(), horizon=4)
    config = ScenarioConfig()
    demande_df = pd.DataFrame(
        [
            {"prod_id": "SANG_O_NEG", "semaine": 1, "demande": 8.0},
            {"prod_id": "SANG_O_NEG", "semaine": 2, "demande": 14.0},
            {"prod_id": "SANG_O_NEG", "semaine": 3, "demande": 10.0},
            {"prod_id": "SANG_O_NEG", "semaine": 4, "demande": 12.0},
            {"prod_id": "SANG_A_POS", "semaine": 1, "demande": 6.0},
            {"prod_id": "SANG_A_POS", "semaine": 2, "demande": 9.0},
            {"prod_id": "SANG_A_POS", "semaine": 3, "demande": 11.0},
            {"prod_id": "SANG_A_POS", "semaine": 4, "demande": 7.0},
            {"prod_id": "ANESTH_PROP", "semaine": 1, "demande": 15.0},
            {"prod_id": "ANESTH_PROP", "semaine": 2, "demande": 15.0},
            {"prod_id": "ANESTH_PROP", "semaine": 3, "demande": 15.0},
            {"prod_id": "ANESTH_PROP", "semaine": 4, "demande": 15.0},
        ]
    )

    res = solve_module2_plm(data, config, demande_df, budget_pharma_max=80000.0)
    assert res.status == "OPTIMAL"

    # Bilan global sur tout l'horizon :
    # sum(Stock_initial) + sum(Commandes) == sum(Stock_final_w4) + sum(Demande_satisfaite) + sum(Peremptions)
    stock_init_total = sum(p["stock_initial_age1"] for p in _default_products())
    cmd_total = res.commandes_df["quantite_commandee"].sum()
    stock_fin_w4 = res.stocks_df[res.stocks_df["semaine"] == 4]["stock_fin"].sum()
    perime_total = res.stocks_df["perime"].sum()
    demande_totale = demande_df["demande"].sum()
    rupture_totale = res.stocks_df["rupture"].sum()
    conso_totale = demande_totale - rupture_totale

    assert (stock_init_total + cmd_total) == pytest.approx(
        stock_fin_w4 + conso_totale + perime_total, abs=1e-3
    )


# ---------------------------------------------------------------------------
# Test 8 : Respect du stock de sécurité
# ---------------------------------------------------------------------------
def test_8_stock_securite():
    data = _make_base_hospital_data(_default_products(), _default_compat(), horizon=4)
    config = ScenarioConfig()
    demande_df = pd.DataFrame(
        [
            {"prod_id": p["prod_id"], "semaine": w, "demande": 5.0}
            for p in _default_products()
            for w in [1, 2, 3, 4]
        ]
    )

    res = solve_module2_plm(data, config, demande_df, budget_pharma_max=80000.0)
    assert res.status == "OPTIMAL"

    for prod in _default_products():
        pid = prod["prod_id"]
        A_p = prod["duree_vie_semaines"]
        s_sec = prod["stock_securite"]
        for w in [1, 2, 3, 4]:
            stock_utilisable = res.stocks_df[
                (res.stocks_df["prod_id"] == pid)
                & (res.stocks_df["semaine"] == w)
                & (res.stocks_df["age"] < A_p)
            ]["stock_fin"].sum()
            assert stock_utilisable >= s_sec - 1e-4


# ---------------------------------------------------------------------------
# Test 9 : Respect de la capacité de la chambre froide
# ---------------------------------------------------------------------------
def test_9_capacite_chambre_froide():
    cap_froid_test = 18.0
    data = _make_base_hospital_data(
        _default_products(), _default_compat(), cap_froid=cap_froid_test, horizon=4
    )
    # Réduction des stocks initiaux pour respecter la capacité réduite dès w=0
    data.produits_df["stock_initial_age1"] = 4.0
    data.produits_df["stock_securite"] = 2.0

    config = ScenarioConfig()
    demande_df = pd.DataFrame(
        [
            {"prod_id": p["prod_id"], "semaine": w, "demande": 10.0}
            for p in _default_products()
            for w in [1, 2, 3, 4]
        ]
    )

    res = solve_module2_plm(data, config, demande_df, budget_pharma_max=80000.0)
    assert res.status == "OPTIMAL"

    vol_map = dict(zip(data.produits_df["prod_id"], data.produits_df["volume_unitaire"]))
    for w in [1, 2, 3, 4]:
        sub_w = res.stocks_df[res.stocks_df["semaine"] == w]
        vol_occupe = sum(
            row["stock_fin"] * vol_map[row["prod_id"]] for _, row in sub_w.iterrows()
        )
        assert vol_occupe <= cap_froid_test + 1e-4