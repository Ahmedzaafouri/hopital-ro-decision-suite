"""core/schemas.py - Contrats de données partagés entre tous les modules (§6.1).

Ces dataclasses sont le « contrat technique unique » du projet : les solveurs
(M3, M1, M2), le pipeline, les KPIs, la DataViz et l'IHM n'échangent QUE ces
objets. Ne pas renommer un champ sans mettre à jour ARCHITECTURE_SYSTEME_HOPITAL_RO.md (§6).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List

import pandas as pd


@dataclass
class ScenarioConfig:
    """Paramètres modifiables depuis l'IHM pour l'analyse de scénarios."""

    nom_scenario: str = "Nominal"
    facteur_budget: float = 1.0  # Ex: 0.85 pour -15 % de budget
    facteur_demande_services: Dict[str, float] = field(default_factory=dict)  # {"URG": 1.4}
    facteur_dispo_equipements: Dict[str, float] = field(default_factory=dict)  # {"IRM": 0.5}
    facteur_cout_livraison: float = 1.0  # Ex: 1.5 pour +50 % de coûts fixes
    taux_absenteisme_extra: float = 0.0  # Ex: 0.2 pour 20 % de personnel absent
    activer_boucle_feedback: bool = False  # Si True, reporte les chirurgies si rupture M2
    time_limit_sec: int = 30
    mip_gap: float = 0.01


@dataclass
class HospitalData:
    """Données brutes validées chargées depuis CSV/Excel/JSON."""

    params: dict
    services_df: pd.DataFrame
    equipements_df: pd.DataFrame
    personnel_df: pd.DataFrame
    blocs_df: pd.DataFrame
    interventions_df: pd.DataFrame
    produits_df: pd.DataFrame
    compatibilite_sang_df: pd.DataFrame
    consommation_actes_df: pd.DataFrame
    consommation_services_df: pd.DataFrame = field(default_factory=pd.DataFrame)


@dataclass
class Module3Result:
    status: str  # "OPTIMAL", "SUBOPTIMAL", "INFEASIBLE"
    solve_time_sec: float
    objective_value: float
    patients_par_service: Dict[str, float]  # p*_s
    budget_par_service: Dict[str, float]  # b*_s
    budget_pharma: float  # B*_pharma (transmis à M2)
    heures_equipements_df: pd.DataFrame  # [equip_id, service_id, heures_allouees]
    prix_duaux: Dict[str, float]  # {"budget_global": 0.0012, "IRM": 1.85}
    slacks_demande_min: Dict[str, float]
    iis_constraints: List[str] = field(default_factory=list)
    solver_backend: str = "gurobi"


@dataclass
class Module1Result:
    status: str
    solve_time_sec: float
    mip_gap: float
    objective_value: float
    planning_blocs_df: pd.DataFrame  # [acte_id, type_acte, bloc_id, creneau_t, jour, semaine, debut_dt, fin_dt, chirurgien, priorite]
    planning_staff_df: pd.DataFrame  # [staff_id, nom, role, salle_id, creneau_t, jour, semaine, duree_h]
    interventions_non_planifiees: List[str]
    heures_par_staff: Dict[str, float]
    slacks_gardes_total: int
    solver_backend: str = "gurobi"


@dataclass
class Module2Result:
    status: str
    solve_time_sec: float
    mip_gap: float
    cout_total: float
    decomposition_couts: Dict[str, float]  # fixes, achats, stockage, peremption, rupture, substitution
    commandes_df: pd.DataFrame  # [prod_id, semaine, commande_declenchee, quantite_commandee]
    stocks_df: pd.DataFrame  # [prod_id, semaine, age, stock_fin, perime, rupture, demande]
    substitutions_df: pd.DataFrame  # [semaine, prod_donneur, prod_receveur, quantite]
    alertes_rupture: List[str]  # Ruptures critiques lisibles
    solver_backend: str = "gurobi"


@dataclass
class PipelineResult:
    scenario: ScenarioConfig
    m3: Module3Result
    m1: Module1Result
    m2: Module2Result
    kpis: Dict[str, float]  # Calculés par core/kpi_calculator.py
    feedback_triggered: bool = False
    logs: List[str] = field(default_factory=list)
    demande_hebdo_df: pd.DataFrame = field(default_factory=pd.DataFrame)  # D_{p,w} (Lien 3)
    interventions_cibles_df: pd.DataFrame = field(default_factory=pd.DataFrame)  # K (Lien 1)
    semaines_bloquees: List[int] = field(default_factory=list)  # Lien 4
    use_mock: bool = False
    total_time_sec: float = 0.0
