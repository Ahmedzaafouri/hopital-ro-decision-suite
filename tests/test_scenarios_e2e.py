"""Tests de bout en bout des 5 scénarios officiels (Membre 7 — QA).

Ce fichier vérifie la chaîne complète M3 -> M1 -> M2 (+ boucle de rétroaction)
pour chacun des scénarios de ``data/scenarios/``, selon le contrat technique
(sections 3.2, 6 et 8 de ARCHITECTURE_SYSTEME_HOPITAL_RO.md).

Organisation
------------
A. Tests des fichiers JSON         -> tournent dès maintenant, sans aucun code.
B. Tests de plomberie du pipeline  -> mode mock ET mode réel.
C. Invariants des solveurs         -> mode réel uniquement (un mock n'est pas
                                      une vraie solution optimisée).
D. Calibration des scénarios       -> mode réel uniquement : vérifie que chaque
                                      scénario produit l'effet attendu (8.2).

Exécution
---------
    pytest tests/test_scenarios_e2e.py -v -rs               # mode mock (défaut)
    RO_USE_MOCK=0 pytest tests/test_scenarios_e2e.py -v -rs # vrais solveurs
    (PowerShell : $env:RO_USE_MOCK="0"; pytest tests/test_scenarios_e2e.py -v -rs)

Tant que ``core/`` ou ``data/nominal/`` n'existent pas, les tests B/C/D sont
SKIPPED avec la raison affichée (option ``-rs``) ; les tests A s'exécutent.
"""

from __future__ import annotations

import dataclasses
import json
import math
import os
import statistics
import sys
import warnings
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

# --------------------------------------------------------------------------- #
# Chemins et mode d'exécution
# --------------------------------------------------------------------------- #
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCENARIOS_DIR = ROOT / "data" / "scenarios"
NOMINAL_DIR = ROOT / "data" / "nominal"

USE_MOCK = os.environ.get("RO_USE_MOCK", "1").strip().lower() not in {
    "0", "false", "non", "no",
}
MODE = "mock" if USE_MOCK else "reel"

reel_seulement = pytest.mark.skipif(
    USE_MOCK,
    reason="Mode mock : invariant vérifié seulement avec les vrais solveurs "
           "(lancer avec RO_USE_MOCK=0).",
)

# --------------------------------------------------------------------------- #
# Référentiel des scénarios (section 8.2) — source de vérité du QA
# --------------------------------------------------------------------------- #
SCENARIO_FILES = {
    "S1": "s1_nominal.json",
    "S2": "s2_epidemie.json",
    "S3": "s3_panne_irm.json",
    "S4": "s4_crise_budget.json",
    "S5": "s5_greve.json",
}
CODES = list(SCENARIO_FILES)

EXPECTED_PARAMS: dict[str, dict[str, Any]] = {
    "S1": {},
    "S2": {"facteur_demande_services": {"URG": 1.4, "CHIR": 1.25}},
    "S3": {"facteur_dispo_equipements": {"IRM": 0.5}},
    "S4": {"facteur_budget": 0.85, "facteur_cout_livraison": 1.5},
    "S5": {"taux_absenteisme_extra": 0.25},
}
NEUTRAL_PARAMS: dict[str, Any] = {
    "facteur_budget": 1.0,
    "facteur_demande_services": {},
    "facteur_dispo_equipements": {},
    "facteur_cout_livraison": 1.0,
    "taux_absenteisme_extra": 0.0,
}
# Scénarios où une rupture M2 est plausible -> on y teste la rétroaction M2 -> M1.
FEEDBACK_ON = {"S2", "S4"}

# Champs de ScenarioConfig (section 6.1) et leur type JSON attendu.
SCENARIO_FIELDS: dict[str, type | tuple[type, ...]] = {
    "nom_scenario": str,
    "facteur_budget": float,
    "facteur_demande_services": dict,
    "facteur_dispo_equipements": dict,
    "facteur_cout_livraison": float,
    "taux_absenteisme_extra": float,
    "activer_boucle_feedback": bool,
    "time_limit_sec": int,
    "mip_gap": float,
}

# Colonnes imposées par les contrats de résultats (section 6.1).
COLONNES = {
    "heures_equipements_df": ["equip_id", "service_id", "heures_allouees"],
    "planning_blocs_df": ["acte_id", "type_acte", "bloc_id", "creneau_t", "jour",
                          "semaine", "debut_dt", "fin_dt", "chirurgien", "priorite"],
    "planning_staff_df": ["staff_id", "nom", "role", "salle_id", "creneau_t",
                          "jour", "semaine", "duree_h"],
    "commandes_df": ["prod_id", "semaine", "commande_declenchee",
                     "quantite_commandee"],
    "stocks_df": ["prod_id", "semaine", "age", "stock_fin", "perime", "rupture",
                  "demande"],
    "substitutions_df": ["semaine", "prod_donneur", "prod_receveur", "quantite"],
}
COUTS_M2 = {"fixes", "achats", "stockage", "peremption", "rupture", "substitution"}

# Libellés KPI. La spec (8.1) fixe les formules mais pas les clés du dict ;
# integrations_interface.md (Membre 5) demande des libellés lisibles avec unité.
# Les 3 premiers reprennent les libellés de kpi_calculator.py (branche m6) ;
# les autres KPIs de 8.1 n'y existent pas encore : libellés proposés au Membre 6.
KPI_KEYS = {
    "blocs": "Occupation des blocs (%)",
    "chir": "Interventions planifiées (%)",
    "equite": "Écart-type des heures par membre du personnel (h)",
    "peremption": "Perte par péremption (%)",
    "stock": "Satisfaction logistique (%)",
}


def kpi_equip(equip_id: str) -> str:
    return f"Utilisation {equip_id} (%)"


def est_pourcentage(cle: str) -> bool:
    return cle.rstrip().endswith("(%)") or cle.startswith("taux_")

# Fonctions candidates de core/data_loader.py (nom non fixé par la spec).
LOADER_CANDIDATES = ("load_hospital_data", "load_data", "charger_donnees",
                     "load_nominal_data", "load_from_directory")

STATUTS_AVEC_SOLUTION = {"OPTIMAL", "SUBOPTIMAL", "TIME_LIMIT"}
DUREE_CRENEAU = {0: 6.0, 1: 6.0, 2: 12.0}  # M, A, N
NB_CRENEAUX_JOUR_PAR_BLOC = 28 * 2          # |T_jour| : créneaux M et A
TOL = 1e-6
TOL_KPI = 0.05  # points de pourcentage


# --------------------------------------------------------------------------- #
# Utilitaires
# --------------------------------------------------------------------------- #
def lire_json(code: str) -> dict[str, Any]:
    with open(SCENARIOS_DIR / SCENARIO_FILES[code], encoding="utf-8") as f:
        return json.load(f)


def jour_de(t: int) -> int:
    return t // 3 + 1


def semaine_de(t: int) -> int:
    return t // 21 + 1


def est_fini(x: Any) -> bool:
    try:
        return math.isfinite(float(x))
    except (TypeError, ValueError):
        return False


def valeurs_numeriques(df: pd.DataFrame) -> pd.DataFrame:
    return df.select_dtypes(include="number").astype(float)


def capacite_effective(data, config, equip_id: str) -> float:
    row = data.equipements_df.set_index("equip_id").loc[equip_id]
    facteur = (config.facteur_dispo_equipements or {}).get(equip_id, 1.0)
    return float(row["heures_dispo_mois"]) * float(facteur)


def jours_indispo(valeur: Any) -> set[int]:
    if valeur is None or (isinstance(valeur, float) and math.isnan(valeur)):
        return set()
    return {int(float(x)) for x in str(valeur).split(";") if x.strip()}


def ruptures_par_produit_semaine(m2) -> pd.DataFrame:
    """R*_{p,w} et D_{p,w} : une valeur par (produit, semaine).

    stocks_df est au grain (prod, semaine, âge) ; rupture/demande sont
    éventuellement répétées sur chaque âge, d'où le max (et non la somme).
    """
    df = m2.stocks_df
    if df.empty:
        return pd.DataFrame(columns=["prod_id", "semaine", "rupture", "demande",
                                     "perime"])
    return (df.groupby(["prod_id", "semaine"], as_index=False)
              [["rupture", "demande", "perime"]].max())


# --------------------------------------------------------------------------- #
# A. Fichiers JSON des scénarios (aucune dépendance)
# --------------------------------------------------------------------------- #
def test_les_5_fichiers_scenarios_existent():
    manquants = [f for f in SCENARIO_FILES.values()
                 if not (SCENARIOS_DIR / f).is_file()]
    assert not manquants, f"Fichiers absents de data/scenarios/ : {manquants}"


@pytest.mark.parametrize("code", CODES)
def test_json_champs_et_types(code):
    cfg = lire_json(code)
    assert set(cfg) == set(SCENARIO_FIELDS), (
        f"{code} : champs en trop {set(cfg) - set(SCENARIO_FIELDS)}, "
        f"manquants {set(SCENARIO_FIELDS) - set(cfg)}")
    for champ, typ in SCENARIO_FIELDS.items():
        val = cfg[champ]
        # bool est une sous-classe de int : on l'exclut explicitement.
        ok = isinstance(val, typ) and not (typ is int and isinstance(val, bool))
        assert ok, f"{code}.{champ} = {val!r} devrait être de type {typ.__name__}"
    for champ in ("facteur_demande_services", "facteur_dispo_equipements"):
        for cle, fac in cfg[champ].items():
            assert isinstance(cle, str) and isinstance(fac, float) and fac > 0, (
                f"{code}.{champ}[{cle!r}] = {fac!r} invalide")


@pytest.mark.parametrize("code", CODES)
def test_json_conforme_au_tableau_8_2(code):
    cfg = lire_json(code)
    attendu = {**NEUTRAL_PARAMS, **EXPECTED_PARAMS[code]}
    for champ, val in attendu.items():
        assert cfg[champ] == val, f"{code}.{champ} = {cfg[champ]!r}, attendu {val!r}"
    assert cfg["nom_scenario"].startswith(code), "nom_scenario doit commencer par le code"
    assert cfg["activer_boucle_feedback"] is (code in FEEDBACK_ON)
    assert cfg["time_limit_sec"] > 0 and 0 < cfg["mip_gap"] < 1
    assert 0.0 <= cfg["taux_absenteisme_extra"] < 1.0
    assert cfg["facteur_budget"] > 0 and cfg["facteur_cout_livraison"] > 0


def test_json_identiques_hors_parametres_du_scenario():
    """Seuls les paramètres du tableau 8.2 changent : comparaison toutes choses égales."""
    communs = {"time_limit_sec", "mip_gap"}
    s1 = lire_json("S1")
    for code in CODES[1:]:
        cfg = lire_json(code)
        for champ in communs:
            assert cfg[champ] == s1[champ], f"{code}.{champ} diffère de S1"


@pytest.mark.parametrize("code", CODES)
def test_json_instancie_ScenarioConfig(code):
    schemas = pytest.importorskip(
        "core.schemas", reason="core/schemas.py pas encore livré (Membre 1)")
    noms = {f.name for f in dataclasses.fields(schemas.ScenarioConfig)}
    assert noms == set(SCENARIO_FIELDS), (
        "ScenarioConfig a changé par rapport à la section 6.1 : "
        f"{noms ^ set(SCENARIO_FIELDS)} -> mettre à jour les JSON et ce test")
    config = schemas.ScenarioConfig(**lire_json(code))
    assert config.nom_scenario.startswith(code)


# --------------------------------------------------------------------------- #
# Fixtures du pipeline
# --------------------------------------------------------------------------- #
@pytest.fixture(scope="module")
def schemas():
    return pytest.importorskip(
        "core.schemas", reason="core/schemas.py pas encore livré (Membre 1)")


@pytest.fixture(scope="module")
def run_full_pipeline():
    pipeline = pytest.importorskip(
        "core.pipeline", reason="core/pipeline.py pas encore livré (Membre 1)")
    return pipeline.run_full_pipeline


@pytest.fixture(scope="module")
def data():
    loader = pytest.importorskip(
        "core.data_loader", reason="core/data_loader.py pas encore livré (Membre 1)")
    if not NOMINAL_DIR.is_dir() or not any(NOMINAL_DIR.iterdir()):
        pytest.skip("data/nominal/ vide ou absent (Membre 6)")
    for nom in LOADER_CANDIDATES:
        fn = getattr(loader, nom, None)
        if callable(fn):
            return fn(NOMINAL_DIR)
    pytest.fail("Aucune fonction de chargement trouvée dans core/data_loader.py. "
                f"Noms essayés : {LOADER_CANDIDATES}. Ajouter le vrai nom ici.")


@pytest.fixture(scope="module")
def resultats(schemas, run_full_pipeline, data):
    """Exécute chaque scénario une seule fois (cache), à la demande."""
    cache: dict[str, Any] = {}

    def obtenir(code: str):
        if code not in cache:
            config = schemas.ScenarioConfig(**lire_json(code))
            try:
                cache[code] = run_full_pipeline(data, config, use_mock=USE_MOCK)
            except Exception as exc:  # noqa: BLE001 - message QA explicite
                pytest.fail(f"[{MODE}] {code} : run_full_pipeline a levé "
                            f"{type(exc).__name__}: {exc}")
        return cache[code]

    return obtenir


# --------------------------------------------------------------------------- #
# B. Plomberie du pipeline (mock et réel)
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("code", CODES)
def test_pipeline_retourne_un_PipelineResult(code, schemas, resultats):
    res = resultats(code)
    assert isinstance(res, schemas.PipelineResult)
    assert isinstance(res.m3, schemas.Module3Result)
    assert isinstance(res.m1, schemas.Module1Result)
    assert isinstance(res.m2, schemas.Module2Result)
    assert res.scenario.nom_scenario == lire_json(code)["nom_scenario"]
    assert isinstance(res.logs, list) and all(isinstance(x, str) for x in res.logs)


@pytest.mark.parametrize("code", CODES)
def test_statuts_des_solveurs(code, resultats):
    res = resultats(code)
    # M3 est un PL avec variables d'écart : il doit toujours être OPTIMAL.
    assert res.m3.status == "OPTIMAL", f"M3 : {res.m3.status}, IIS={res.m3.iis_constraints}"
    assert not res.m3.iis_constraints
    assert res.m1.status in STATUTS_AVEC_SOLUTION, f"M1 : {res.m1.status}"
    assert res.m2.status in STATUTS_AVEC_SOLUTION, f"M2 : {res.m2.status}"
    for m in (res.m3, res.m1, res.m2):
        assert m.solve_time_sec >= 0
    for m in (res.m1, res.m2):
        assert est_fini(m.mip_gap) and m.mip_gap >= -TOL


@pytest.mark.parametrize("code", CODES)
def test_contrats_des_dataframes(code, resultats):
    res = resultats(code)
    sources = {
        "heures_equipements_df": res.m3, "planning_blocs_df": res.m1,
        "planning_staff_df": res.m1, "commandes_df": res.m2,
        "stocks_df": res.m2, "substitutions_df": res.m2,
    }
    for nom, module in sources.items():
        df = getattr(module, nom)
        assert isinstance(df, pd.DataFrame), f"{nom} n'est pas un DataFrame"
        manquantes = set(COLONNES[nom]) - set(df.columns)
        assert not manquantes, f"{nom} : colonnes manquantes {sorted(manquantes)}"
    manquants = COUTS_M2 - set(res.m2.decomposition_couts)
    assert not manquants, f"decomposition_couts incomplet : {sorted(manquants)}"


@pytest.mark.parametrize("code", CODES)
def test_aucune_valeur_nan_ou_negative(code, resultats):
    res = resultats(code)
    dicts = {
        "m3.patients_par_service": res.m3.patients_par_service,
        "m3.budget_par_service": res.m3.budget_par_service,
        "m3.slacks_demande_min": res.m3.slacks_demande_min,
        "m1.heures_par_staff": res.m1.heures_par_staff,
        "m2.decomposition_couts": res.m2.decomposition_couts,
        "kpis": res.kpis,
    }
    for nom, d in dicts.items():
        for cle, val in d.items():
            assert est_fini(val), f"{nom}[{cle}] = {val!r} non fini"
            assert float(val) >= -TOL, f"{nom}[{cle}] = {val} négatif"
    for nom, val in {"m3.budget_pharma": res.m3.budget_pharma,
                     "m2.cout_total": res.m2.cout_total,
                     "m1.slacks_gardes_total": res.m1.slacks_gardes_total}.items():
        assert est_fini(val) and float(val) >= -TOL, f"{nom} = {val!r}"
    for nom in ("m3.objective_value", "m1.objective_value"):
        mod, attr = nom.split(".")
        assert est_fini(getattr(getattr(res, mod), attr)), f"{nom} non fini"
    # Prix duaux : finis et >= 0 (contraintes <= d'un problème de maximisation).
    # Les bornes SARHSLow/Up peuvent valoir ±inf (GRB.INFINITY) : non testées.
    for cle, val in res.m3.prix_duaux.items():
        if "SARHS" in cle:
            continue
        assert est_fini(val) and float(val) >= -TOL, f"prix_duaux[{cle}] = {val}"
    for nom in ("heures_equipements_df", "stocks_df", "commandes_df",
                "substitutions_df"):
        module = res.m3 if nom == "heures_equipements_df" else res.m2
        num = valeurs_numeriques(getattr(module, nom))
        assert not num.isna().any().any(), f"{nom} contient des NaN"
        assert (num >= -TOL).all().all(), f"{nom} contient des valeurs négatives"


@pytest.mark.parametrize("code", CODES)
def test_kpis_presents_et_bornes(code, resultats):
    kpis = resultats(code).kpis
    assert kpis, "Le dict de KPIs est vide"
    for cle, val in kpis.items():
        if est_pourcentage(cle):
            assert -TOL <= float(val) <= 100 + TOL, f"KPI {cle} = {val} hors [0, 100]"


def test_kpis_memes_cles_pour_tous_les_scenarios(resultats):
    """Le comparateur de l'IHM construit une colonne par scénario (interface 3.3)."""
    reference = set(resultats("S1").kpis)
    for code in CODES[1:]:
        assert set(resultats(code).kpis) == reference, (
            f"{code} : clés KPI différentes de S1 : {set(resultats(code).kpis) ^ reference}")


def test_noms_des_kpis_alignes(resultats, data):
    """Signale (skip) les clés KPI non alignées avec la proposition QA."""
    kpis = resultats("S1").kpis
    attendues = set(KPI_KEYS.values()) | {
        kpi_equip(str(e)) for e in data.equipements_df["equip_id"]}
    manquantes = sorted(attendues - set(kpis))
    if manquantes:
        pytest.skip(f"Clés KPI à aligner avec le Membre 6 : {manquantes} "
                    f"(clés reçues : {sorted(kpis)})")


@pytest.mark.parametrize("code", CODES)
def test_alertes_coherentes_avec_les_ruptures(code, resultats):
    res = resultats(code)
    total_rupture = float(ruptures_par_produit_semaine(res.m2)["rupture"].sum())
    if total_rupture > TOL:
        assert res.m2.alertes_rupture, (
            f"{total_rupture:.2f} unités en rupture mais alertes_rupture est vide")
    else:
        assert not res.m2.alertes_rupture, (
            f"Alertes sans rupture : {res.m2.alertes_rupture}")
    assert all(isinstance(a, str) and a.strip() for a in res.m2.alertes_rupture)


@pytest.mark.parametrize("code", CODES)
def test_boucle_de_retroaction(code, resultats):
    res = resultats(code)
    if res.feedback_triggered:
        assert res.scenario.activer_boucle_feedback, (
            "Ré-optimisation M1 lancée alors que l'option est désactivée")
    if not res.scenario.activer_boucle_feedback:
        assert res.feedback_triggered is False


def test_determinisme_S5(schemas, run_full_pipeline, data, resultats):
    """S5 contient un tirage aléatoire (absentéisme) : seed 42 -> mêmes chiffres."""
    premier = resultats("S5")
    second = run_full_pipeline(data, schemas.ScenarioConfig(**lire_json("S5")),
                               use_mock=USE_MOCK)
    assert set(premier.kpis) == set(second.kpis)
    for cle in premier.kpis:
        assert premier.kpis[cle] == pytest.approx(second.kpis[cle], abs=1e-6), cle
    pd.testing.assert_frame_equal(
        premier.m1.planning_staff_df.reset_index(drop=True),
        second.m1.planning_staff_df.reset_index(drop=True), check_dtype=False)


# --------------------------------------------------------------------------- #
# C. Invariants des solveurs et des liens (mode réel)
# --------------------------------------------------------------------------- #
@reel_seulement
@pytest.mark.parametrize("code", CODES)
def test_m3_respecte_ses_contraintes(code, resultats, data):
    res = resultats(code)
    cfg, m3 = res.scenario, res.m3
    services = data.services_df.set_index("service_id")
    budget_tot = float(data.params["budget_total_mensuel"]) * cfg.facteur_budget
    assert sum(m3.budget_par_service.values()) + m3.budget_pharma <= budget_tot + 1e-3
    heures = m3.heures_equipements_df.groupby("equip_id")["heures_allouees"].sum()
    for e, h in heures.items():
        assert h <= capacite_effective(data, cfg, e) + 1e-4, f"Capacité {e} dépassée"
    conso_pharma = 0.0
    for s, p in m3.patients_par_service.items():
        fac = (cfg.facteur_demande_services or {}).get(s, 1.0)
        assert p <= float(services.loc[s, "demande_max"]) * fac + 1e-4, s
        assert m3.budget_par_service[s] >= float(services.loc[s, "cout_patient"]) * p - 1e-3
        conso_pharma += float(services.loc[s, "cout_pharma_patient"]) * p
    assert m3.budget_pharma >= conso_pharma - 1e-3


@reel_seulement
@pytest.mark.parametrize("code", CODES)
def test_lien1_liste_K(code, resultats, data):
    res = resultats(code)
    plan = res.m1.planning_blocs_df
    taille_K = len(plan) + len(res.m1.interventions_non_planifiees)
    p_chir = res.m3.patients_par_service.get("CHIR", 0.0)
    assert taille_K <= math.floor(p_chir + 1e-6), (
        f"|K| = {taille_K} > floor(p*_CHIR) = {math.floor(p_chir + 1e-6)}")
    assert taille_K <= len(data.interventions_df)
    ids = set(data.interventions_df["acte_id"])
    assert set(plan["acte_id"]) <= ids
    assert set(res.m1.interventions_non_planifiees) <= ids
    assert not set(plan["acte_id"]) & set(res.m1.interventions_non_planifiees)


@reel_seulement
def test_lien2_budget_pharma_respecte_en_nominal(resultats):
    res = resultats("S1")
    achats = res.m2.decomposition_couts["fixes"] + res.m2.decomposition_couts["achats"]
    assert achats <= res.m3.budget_pharma * (1 + 1e-4) + 1e-3, (
        f"M2 dépense {achats:.2f} DT > B*_pharma = {res.m3.budget_pharma:.2f} DT")


@reel_seulement
@pytest.mark.parametrize("code", ["S2", "S3", "S4", "S5"])
def test_lien2_depassement_budget_signale(code, resultats):
    """En crise, s^bud peut être > 0 : on le signale au rapport sans échouer."""
    res = resultats(code)
    achats = res.m2.decomposition_couts["fixes"] + res.m2.decomposition_couts["achats"]
    if achats > res.m3.budget_pharma * (1 + 1e-4) + 1e-3:
        warnings.warn(f"{code} : dépassement budgétaire pharma de "
                      f"{achats - res.m3.budget_pharma:.2f} DT (slack_budget > 0)")


@reel_seulement
@pytest.mark.parametrize("code", CODES)
def test_m1_planning_blocs_realisable(code, resultats, data):
    plan = resultats(code).m1.planning_blocs_df
    if plan.empty:
        return
    interv = data.interventions_df.set_index("acte_id")
    blocs = set(data.blocs_df.loc[data.blocs_df["type_salle"] == "BLOC", "salle_id"])
    assert not plan["acte_id"].duplicated().any(), "Acte programmé deux fois"
    assert not plan.duplicated(["bloc_id", "creneau_t"]).any(), "Deux actes dans un bloc"
    assert set(plan["bloc_id"]) <= blocs, "Acte placé hors d'une salle BLOC"
    for row in plan.itertuples():
        t = int(row.creneau_t)
        assert t % 3 != 2, f"{row.acte_id} programmé la nuit (t={t})"
        assert row.jour == jour_de(t) and row.semaine == semaine_de(t), row.acte_id
        lo, hi = interv.loc[row.acte_id, ["creneau_min", "creneau_max"]]
        assert int(lo) <= t <= int(hi), f"{row.acte_id} hors fenêtre [{lo}, {hi}]"


@reel_seulement
@pytest.mark.parametrize("code", CODES)
def test_m1_planning_personnel_realisable(code, resultats, data):
    staff = resultats(code).m1.planning_staff_df
    if staff.empty:
        return
    perso = data.personnel_df.set_index("staff_id")
    gardes = set(data.blocs_df.loc[data.blocs_df["type_salle"] == "GARDE", "salle_id"])
    assert not staff.duplicated(["staff_id", "creneau_t"]).any(), "Soignant à deux endroits"
    occupe = set(zip(staff["staff_id"], staff["creneau_t"].astype(int)))
    for row in staff.itertuples():
        t = int(row.creneau_t)
        assert row.jour == jour_de(t) and row.semaine == semaine_de(t)
        assert float(row.duree_h) == pytest.approx(DUREE_CRENEAU[t % 3])
        assert jour_de(t) not in jours_indispo(perso.loc[row.staff_id, "jours_indispo"]), (
            f"{row.staff_id} planifié un jour d'indisponibilité ({jour_de(t)})")
        if row.salle_id in gardes and t % 3 == 2 and t + 1 <= 83:
            assert (row.staff_id, t + 1) not in occupe, (
                f"{row.staff_id} travaille au créneau {t + 1} après une garde de nuit")
    heures = staff.groupby("staff_id")["duree_h"].sum()
    for sid, h in heures.items():
        assert h <= float(perso.loc[sid, "heures_max_mois"]) + TOL, f"{sid} : {h} h"


@reel_seulement
@pytest.mark.parametrize("code", CODES)
def test_m1_equipes_qualifiees_au_bloc(code, resultats, data):
    m1 = resultats(code).m1
    if m1.planning_blocs_df.empty:
        return
    interv = data.interventions_df.set_index("acte_id")
    perso = data.personnel_df.set_index("staff_id")
    staff = m1.planning_staff_df.join(perso[["specialite"]], on="staff_id")
    for row in m1.planning_blocs_df.itertuples():
        equipe = staff[(staff["salle_id"] == row.bloc_id)
                       & (staff["creneau_t"] == row.creneau_t)]
        spe = interv.loc[row.acte_id, "specialite_requise"]
        assert ((equipe["role"] == "MEDECIN") & (equipe["specialite"] == spe)).any(), (
            f"{row.acte_id} sans chirurgien {spe}")
        nb_inf = int((equipe["role"] == "INFIRMIER").sum())
        assert nb_inf >= int(interv.loc[row.acte_id, "nb_infirmiers"]), (
            f"{row.acte_id} : {nb_inf} infirmier(s)")


@reel_seulement
@pytest.mark.parametrize("code", CODES)
def test_m2_commandes_et_substitutions(code, resultats, data):
    m2 = resultats(code).m2
    cmd = m2.commandes_df
    sans_declenchement = cmd[(cmd["quantite_commandee"] > TOL)
                             & (cmd["commande_declenchee"].astype(float) < 0.5)]
    assert sans_declenchement.empty, "Quantité commandée sans livraison (Big-M violé)"
    compat = data.compatibilite_sang_df
    autorise = set(zip(compat.loc[compat["compatible"] == 1, "prod_donneur"],
                       compat.loc[compat["compatible"] == 1, "prod_receveur"]))
    for row in m2.substitutions_df.itertuples():
        if row.quantite > TOL and row.prod_donneur != row.prod_receveur:
            assert (row.prod_donneur, row.prod_receveur) in autorise, (
                f"Substitution interdite {row.prod_donneur} -> {row.prod_receveur}")


@reel_seulement
@pytest.mark.parametrize("code", CODES)
def test_kpis_recalcules_independamment(code, resultats, data):
    """Recalcule les KPIs de la section 8.1 et les compare à kpi_calculator."""
    res = resultats(code)
    kpis, m1, m2 = res.kpis, res.m1, res.m2
    attendu: dict[str, float | tuple[float, ...]] = {}

    n_plan = len(m1.planning_blocs_df)
    taille_K = n_plan + len(m1.interventions_non_planifiees)
    n_blocs = int((data.blocs_df["type_salle"] == "BLOC").sum())
    attendu[KPI_KEYS["blocs"]] = 100 * n_plan / (n_blocs * NB_CRENEAUX_JOUR_PAR_BLOC)
    if taille_K:
        attendu[KPI_KEYS["chir"]] = 100 * n_plan / taille_K

    rp = ruptures_par_produit_semaine(m2)
    if rp["demande"].sum() > 0:
        attendu[KPI_KEYS["stock"]] = 100 * (1 - rp["rupture"].sum() / rp["demande"].sum())
    entrees = (m2.commandes_df["quantite_commandee"].sum()
               + data.produits_df["stock_initial_age1"].sum())
    if entrees > 0:
        attendu[KPI_KEYS["peremption"]] = 100 * rp["perime"].sum() / entrees

    heures = m1.planning_staff_df.groupby("staff_id")["duree_h"].sum()
    charges = [float(heures.get(s, 0.0)) for s in data.personnel_df["staff_id"]]
    if len(charges) >= 2:  # σ population ou échantillon : les deux sont acceptés
        attendu[KPI_KEYS["equite"]] = (statistics.pstdev(charges),
                                       statistics.stdev(charges))

    u = res.m3.heures_equipements_df.groupby("equip_id")["heures_allouees"].sum()
    for e in data.equipements_df["equip_id"]:
        base = float(data.equipements_df.set_index("equip_id").loc[e, "heures_dispo_mois"])
        eff = capacite_effective(data, res.scenario, e)
        # H_e nominal (formule 8.1) ou capacité effective du scénario : à trancher.
        attendu[kpi_equip(str(e))] = tuple(
            100 * float(u.get(e, 0.0)) / h for h in (base, eff) if h > 0)

    compares = 0
    for cle, valeur in attendu.items():
        if cle not in kpis:
            continue
        options = valeur if isinstance(valeur, tuple) else (valeur,)
        assert any(abs(kpis[cle] - v) <= TOL_KPI for v in options), (
            f"{code} : KPI {cle} = {kpis[cle]:.3f}, recalcul QA = "
            f"{', '.join(f'{v:.3f}' for v in options)}")
        compares += 1
    if compares == 0:
        pytest.skip("Aucune clé KPI alignée : voir test_noms_des_kpis_alignes")


# --------------------------------------------------------------------------- #
# D. Calibration : chaque scénario produit l'effet attendu (8.2) — mode réel
#    Un échec ici = scénario mal calibré (ou modèle incohérent) -> à analyser.
# --------------------------------------------------------------------------- #
@reel_seulement
def test_calibration_S1_reference_equilibree(resultats):
    res = resultats("S1")
    assert float(ruptures_par_produit_semaine(res.m2)["rupture"].sum()) <= TOL
    assert not res.m2.alertes_rupture and not res.feedback_triggered
    assert all(v <= TOL for v in res.m3.slacks_demande_min.values()), (
        f"S1 viole une demande minimale : {res.m3.slacks_demande_min}")
    assert res.m1.slacks_gardes_total == 0, "S1 a besoin d'intérim : instance déséquilibrée"


@reel_seulement
def test_calibration_S2_afflux(resultats):
    s1, s2 = resultats("S1"), resultats("S2")
    assert (s2.m3.patients_par_service.get("URG", 0)
            >= s1.m3.patients_par_service.get("URG", 0) - TOL)
    stress_m2 = (not s2.m2.substitutions_df.empty or bool(s2.m2.alertes_rupture)
                 or s2.m2.cout_total > s1.m2.cout_total)
    assert stress_m2, "S2 n'a aucun effet visible sur M2 : augmenter les facteurs ?"


@reel_seulement
def test_calibration_S3_panne_irm(resultats, data):
    s1, s3 = resultats("S1"), resultats("S3")
    u = s3.m3.heures_equipements_df
    h_irm = float(u.loc[u["equip_id"] == "IRM", "heures_allouees"].sum())
    assert h_irm <= capacite_effective(data, s3.scenario, "IRM") + 1e-4

    def flux(r):
        return sum(r.m3.patients_par_service.get(s, 0) for s in ("CARD", "CHIR"))

    assert flux(s3) <= flux(s1) + TOL
    if flux(s3) >= flux(s1) - TOL:
        warnings.warn("S3 : l'IRM n'est pas un goulot en nominal, panne sans effet")


@reel_seulement
def test_calibration_S4_tension_budgetaire(resultats, data):
    s1, s4 = resultats("S1"), resultats("S4")
    budget = float(data.params["budget_total_mensuel"]) * 0.85
    assert sum(s4.m3.budget_par_service.values()) + s4.m3.budget_pharma <= budget + 1e-3

    def livraisons(r):
        return float(r.m2.commandes_df["commande_declenchee"].astype(float).sum())

    assert livraisons(s4) <= livraisons(s1) + TOL, (
        "S4 : coûts fixes +50 % mais plus de livraisons qu'en nominal")


@reel_seulement
def test_calibration_S5_greve(resultats):
    s1, s5 = resultats("S1"), resultats("S5")
    assert s5.m1.slacks_gardes_total >= s1.m1.slacks_gardes_total
    effet = (s5.m1.slacks_gardes_total > 0
             or len(s5.m1.planning_blocs_df) < len(s1.m1.planning_blocs_df))
    assert effet, "S5 sans effet : 25 % d'absentéisme absorbé sans intérim ni report"
