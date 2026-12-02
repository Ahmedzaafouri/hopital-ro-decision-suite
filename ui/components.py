"""ui/components.py - Briques communes de l'IHM Streamlit.

Toute la logique métier vient de core/ (données, pipeline, KPIs) et viz/
(graphiques) : l'IHM ne fait qu'orchestrer et afficher. Chaque appel risqué est
encapsulé pour que l'application ne plante jamais.
"""
from __future__ import annotations

import dataclasses
import io
import json
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd
import streamlit as st

from core.data_loader import (
    DataValidationError, build_hospital_data, frames_from_directory, frames_from_files, validate_hospital_data,
)
from core.schemas import HospitalData, PipelineResult, ScenarioConfig

ROOT = Path(__file__).resolve().parents[1]
NOMINAL_DIR = ROOT / "data" / "nominal"
SCENARIOS_DIR = ROOT / "data" / "scenarios"
MAX_SCENARIOS = 6

CSS = """
<style>
  .block-container {padding-top: 1.6rem; padding-bottom: 2rem; max-width: 1400px;}
  [data-testid="stMetric"] {background: #ffffff; border: 1px solid rgba(11,11,11,.10); border-radius: 10px;
                            padding: 12px 14px;}
  [data-testid="stMetricLabel"] p {font-size: .82rem; color: #555;}
  .hero {background: linear-gradient(120deg,#0d47a1 0%,#1565c0 55%,#1e88e5 100%); color: #fff;
         border-radius: 14px; padding: 26px 30px; margin-bottom: 18px;}
  .hero h1 {color:#fff; margin: 0 0 6px 0; font-size: 1.9rem;}
  .hero p {color:#e3f2fd; margin: 0; font-size: 1.02rem;}
  .card {border: 1px solid rgba(11,11,11,.10); border-radius: 12px; padding: 16px 18px; background:#fff; min-height: 250px;}
  .card h4 {margin: 0 0 6px 0; color: #0d2b4e;}
  .pill {display:inline-block; padding: 2px 10px; border-radius: 999px; font-size: .78rem; font-weight: 600;
         margin-right: 6px; background:#e3f2fd; color:#0d47a1;}
  .pill.plne {background:#fff3e0; color:#b45309;} .pill.plm {background:#e0f7f1; color:#00695c;}
  .muted {color:#666; font-size:.9rem;}
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


# ------------------------------------------------------------------ état de session
def init_state() -> None:
    for key, default in (("frames", {}), ("hospital_data", None), ("data_warnings", []),
                         ("data_source", ""), ("scenarios", {}), ("last_scenario", None)):
        st.session_state.setdefault(key, default)


def gurobi_available() -> bool:
    try:
        import gurobipy  # noqa: F401
        return True
    except ImportError:
        return False


# ------------------------------------------------------------------ données
def set_frames(frames: dict, source: str) -> None:
    st.session_state["frames"] = frames
    st.session_state["data_source"] = source
    st.session_state["hospital_data"] = None


def validate_frames(frames: dict) -> Optional[HospitalData]:
    """Construit + valide HospitalData. Affiche les erreurs ; renvoie None si invalide."""
    try:
        data = build_hospital_data(frames)
        warnings = validate_hospital_data(data)
    except DataValidationError as e:
        st.session_state["hospital_data"] = None
        st.error("**Validation échouée** - corrigez les points suivants :")
        st.markdown("\n".join(f"- {m}" for m in e.errors))
        return None
    except Exception as e:  # noqa: BLE001
        st.session_state["hospital_data"] = None
        st.error(f"Lecture impossible : {e}")
        return None
    st.session_state["hospital_data"] = data
    st.session_state["data_warnings"] = warnings
    st.session_state["scenarios"] = {}
    return data


def load_nominal() -> Optional[HospitalData]:
    set_frames(frames_from_directory(NOMINAL_DIR), "Jeu nominal (data/nominal)")
    return validate_frames(st.session_state["frames"])


def read_uploads(files) -> None:
    frames, ignored = frames_from_files(files)
    for name in ignored:
        st.warning(f"Fichier ignoré (nom non reconnu) : {name}")
    set_frames(frames, "Fichiers importés")


# ------------------------------------------------------------------ scénarios
def list_presets() -> Dict[str, dict]:
    out = {}
    if SCENARIOS_DIR.exists():
        for p in sorted(SCENARIOS_DIR.glob("*.json")):
            try:
                cfg = json.loads(p.read_text(encoding="utf-8"))
                out[cfg.get("nom_scenario", p.stem)] = cfg
            except Exception:  # noqa: BLE001
                st.warning(f"Preset illisible : {p.name}")
    return out


def build_config(values: dict) -> ScenarioConfig:
    ok = {f.name for f in dataclasses.fields(ScenarioConfig)}
    return ScenarioConfig(**{k: v for k, v in values.items() if k in ok})


def run_scenario(data: HospitalData, config: ScenarioConfig, use_mock: bool) -> Optional[PipelineResult]:
    """Lance le pipeline avec barre de progression ; stocke le résultat en session."""
    from core.pipeline import run_full_pipeline

    scenarios = st.session_state["scenarios"]
    if config.nom_scenario not in scenarios and len(scenarios) >= MAX_SCENARIOS:
        st.error(f"{MAX_SCENARIOS} scénarios maximum : supprimez-en un dans le Comparateur.")
        return None
    bar = st.progress(0.0, text=f"{config.nom_scenario} : démarrage...")

    def progress(frac: float, msg: str) -> None:
        bar.progress(min(1.0, max(0.0, frac)), text=f"{config.nom_scenario} - {msg}")

    try:
        res = run_full_pipeline(data, config, use_mock=use_mock, progress=progress)
    except Exception as e:  # noqa: BLE001
        bar.empty()
        st.error(f"Le pipeline a échoué pour « {config.nom_scenario} » : {e}")
        return None
    bar.empty()
    scenarios[config.nom_scenario] = res
    st.session_state["last_scenario"] = config.nom_scenario
    return res


# ------------------------------------------------------------------ affichage
def fmt(v: float, unit: str = "") -> str:
    if abs(v) >= 1000:
        s = f"{v:,.0f}".replace(",", " ")
    elif abs(v - round(v)) < 1e-9:
        s = f"{v:.0f}"
    else:
        s = f"{v:.1f}"
    return f"{s} {unit}".strip()


def kpi_unit(label: str) -> str:
    if label.endswith("(%)"):
        return "%"
    if "(h)" in label:
        return "h"
    if "(DT)" in label:
        return "DT"
    return ""


HEADLINE_KPIS = [
    "Occupation des blocs (%)", "Satisfaction chirurgicale (%)", "Satisfaction logistique (%)",
    "Patients pris en charge", "Intérim de garde (créneaux)", "Perte par péremption (%)",
    "Équité de charge (h)", "Budget consommé (%)",
]
LOWER_IS_BETTER = {"Intérim de garde (créneaux)", "Perte par péremption (%)", "Équité de charge (h)",
                   "Demande vitale non couverte (patients)", "Unités en rupture", "Dépenses pharma M2 (DT)"}


def kpi_tiles(res: PipelineResult, reference: Optional[PipelineResult] = None, keys: Optional[List[str]] = None,
              per_row: int = 4) -> None:
    kpis = res.kpis or {}
    keys = [k for k in (keys or list(kpis)) if k in kpis]
    for i in range(0, len(keys), per_row):
        cols = st.columns(per_row)
        for col, k in zip(cols, keys[i:i + per_row]):
            label = k.replace(" (%)", "").replace(" (h)", "").replace(" (DT)", "")
            delta = None
            if reference is not None and k in reference.kpis and reference is not res:
                d = kpis[k] - reference.kpis[k]
                if abs(d) > 1e-6:
                    delta = fmt(d, kpi_unit(k))
            col.metric(label, fmt(kpis[k], kpi_unit(k)), delta=delta,
                       delta_color="inverse" if k in LOWER_IS_BETTER else "normal")


def show_alerts(res: PipelineResult) -> None:
    for name, m in (("M3", res.m3), ("M1", res.m1), ("M2", res.m2)):
        if getattr(m, "status", "") in ("INFEASIBLE", "NO_SOLUTION", "TIME_LIMIT"):
            st.error(f"Module {name} : statut {m.status}")
    slack = {k: v for k, v in res.m3.slacks_demande_min.items() if v > 1e-6}
    if slack:
        st.error("🚨 Demande minimale vitale non couverte (M3) : "
                 + ", ".join(f"{k} : {v:.0f} patients" for k, v in slack.items()))
    if res.m1.slacks_gardes_total > 0:
        st.warning(f"👥 {res.m1.slacks_gardes_total} créneau(x) de garde sans titulaire → recours à l'intérim (M1).")
    for a in res.m2.alertes_rupture:
        st.error("🩸 " + a)
    if res.feedback_triggered:
        st.info(f"🔁 Boucle de rétroaction activée : chirurgies électives bloquées en semaine(s) "
                f"{res.semaines_bloquees}, puis M1 et M2 relancés.")


def results_excel(res: PipelineResult) -> bytes:
    def df_of(obj) -> pd.DataFrame:
        if not isinstance(obj, pd.DataFrame):
            return pd.DataFrame()
        out = obj.copy()
        for c in out.columns:  # Excel refuse les dates avec fuseau horaire
            if isinstance(out[c].dtype, pd.DatetimeTZDtype):
                out[c] = out[c].dt.tz_localize(None)
        return out

    cfg = dataclasses.asdict(res.scenario)
    sheets = {
        "Scenario": pd.DataFrame([(k, json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else v)
                                  for k, v in cfg.items()], columns=["parametre", "valeur"]),
        "KPIs": pd.DataFrame(list(res.kpis.items()), columns=["KPI", "Valeur"]),
        "M3_services": pd.DataFrame({
            "service_id": list(res.m3.patients_par_service),
            "patients": list(res.m3.patients_par_service.values()),
            "budget_DT": [res.m3.budget_par_service.get(s, 0.0) for s in res.m3.patients_par_service],
            "demande_vitale_non_couverte": [res.m3.slacks_demande_min.get(s, 0.0) for s in res.m3.patients_par_service],
        }),
        "M3_heures_equip": df_of(res.m3.heures_equipements_df),
        "M3_prix_duaux": pd.DataFrame(list(res.m3.prix_duaux.items()), columns=["contrainte", "valeur"]),
        "M1_planning_blocs": df_of(res.m1.planning_blocs_df),
        "M1_planning_personnel": df_of(res.m1.planning_staff_df),
        "M1_non_planifiees": pd.DataFrame({"acte_id": res.m1.interventions_non_planifiees}),
        "Lien3_demande": df_of(res.demande_hebdo_df),
        "M2_commandes": df_of(res.m2.commandes_df),
        "M2_stocks": df_of(res.m2.stocks_df),
        "M2_substitutions": df_of(res.m2.substitutions_df),
        "M2_couts": pd.DataFrame(list(res.m2.decomposition_couts.items()), columns=["poste", "DT"]),
        "Journal": pd.DataFrame({"etape": res.logs}),
    }
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for name, df in sheets.items():
            df.to_excel(w, sheet_name=name[:31], index=False)
    return buf.getvalue()


def comparison_table(scenarios: Dict[str, PipelineResult]) -> pd.DataFrame:
    return pd.DataFrame({n: r.kpis for n, r in scenarios.items()})
