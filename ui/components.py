"""ui/components.py - Briques communes de l'IHM (propriétaire : Membre 5).

PRINCIPE D'INDÉPENDANCE : tout ce qui vient des autres membres (core.schemas,
core.pipeline, viz.*) est importé de façon TOLÉRANTE. S'il manque, l'IHM
affiche un message au lieu de planter.
Les points marqués  ⚠ CONFIRMER  sont des noms/formats que le document
ne fixe pas : à valider avec le membre indiqué.
"""
import dataclasses
import importlib
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import streamlit as st

NOMINAL_DIR = Path("data/nominal")      # jeu par défaut (Membre 6)
SCENARIOS_DIR = Path("data/scenarios")  # presets JSON S1..S5 (Membre 7)

# Nom du fichier (sans extension) -> champ de HospitalData (sections 4 et 6.1)
FILE_TO_FIELD = {
    "services": "services_df",
    "equipements": "equipements_df",
    "personnel": "personnel_df",
    "blocs_et_gardes": "blocs_df",
    "interventions": "interventions_df",
    "produits_critiques": "produits_df",
    "compatibilite_sang": "compatibilite_sang_df",
    "consommation_actes": "consommation_actes_df",
    "consommation_services": "consommation_services_df",  # optionnel (4.8)
}
OPTIONAL = {"consommation_services_df"}

# ⚠ CONFIRMER avec M1 : nom de la fonction de validation dans core/data_loader.py
# (le document ne la nomme pas). On essaie ces noms dans l'ordre.
VALIDATOR_NAMES = ["validate_hospital_data", "validate"]

# ⚠ CONFIRMER avec M6 : les 4 fonctions plot_* sont citées en 6.2, mais le module
# exact de chacune (surtout plot_gantt_personnel) ne l'est pas -> on cherche partout.
PLOT_MODULES = ["viz.gantt_blocs", "viz.charts_resources", "viz.charts_stocks"]


# ---------------------------------------------------------------- imports tolérants
def _import(module):
    try:
        return importlib.import_module(module)
    except Exception:
        return None


def get_pipeline():
    """run_full_pipeline(data, config, use_mock) de M1, ou None."""
    m = _import("core.pipeline")
    return getattr(m, "run_full_pipeline", None) if m else None


def get_plot(name):
    for mod in PLOT_MODULES:
        m = _import(mod)
        if m is not None and hasattr(m, name):
            return getattr(m, name)
    return None


def show_plot(name, args, fallback=None):
    """Affiche le graphique de M6 ; sinon le tableau brut. Ne plante jamais."""
    fn = get_plot(name)
    if fn is None:
        st.info(f"Graphique « {name} » pas encore livré par M6 : tableau brut affiché.")
    else:
        try:
            st.plotly_chart(fn(*args))
            return
        except Exception as e:
            st.warning(f"« {name} » a échoué ({e}) : tableau brut affiché.")
    if isinstance(fallback, pd.DataFrame) and not fallback.empty:
        st.dataframe(fallback)
    elif fallback is not None:
        st.caption("Aucune donnée à afficher.")


# ---------------------------------------------------------------- données
def frames_from_uploads(files):
    """CSV individuels, parametres_globaux.json, ou classeur Excel multi-onglets
    (un onglet par fichier, nommé comme le CSV sans extension).
    ⚠ CONFIRMER avec M1/M6 : format de l'onglet « parametres_globaux » en Excel."""
    frames = {}
    for f in files:
        stem, ext = Path(f.name).stem.lower(), Path(f.name).suffix.lower()
        if ext == ".json" and stem == "parametres_globaux":
            frames["params"] = json.load(f)
        elif ext == ".csv" and stem in FILE_TO_FIELD:
            frames[FILE_TO_FIELD[stem]] = pd.read_csv(f, encoding="utf-8")
        elif ext in (".xlsx", ".xls"):
            for sheet, df in pd.read_excel(f, sheet_name=None).items():
                s = sheet.lower()
                if s in FILE_TO_FIELD:
                    frames[FILE_TO_FIELD[s]] = df
                elif s == "parametres_globaux":
                    frames["params"] = (dict(zip(df.iloc[:, 0], df.iloc[:, 1]))
                                        if df.shape[1] == 2 else df.iloc[0].to_dict())
        else:
            st.warning(f"Fichier ignoré (nom non reconnu) : {f.name}")
    return frames


def frames_from_nominal():
    frames = {}
    p = NOMINAL_DIR / "parametres_globaux.json"
    if p.exists():
        frames["params"] = json.loads(p.read_text(encoding="utf-8"))
    for stem, field in FILE_TO_FIELD.items():
        f = NOMINAL_DIR / f"{stem}.csv"
        if f.exists():
            frames[field] = pd.read_csv(f, encoding="utf-8")
    return frames


def build_hospital_data(frames):
    """frames -> HospitalData (schéma de M1). Lève une exception lisible si KO."""
    schemas = _import("core.schemas")
    if schemas is None:
        raise RuntimeError("core/schemas.py (Membre 1) n'est pas encore disponible.")
    required = ["params"] + [v for v in FILE_TO_FIELD.values() if v not in OPTIONAL]
    missing = [k for k in required if k not in frames]
    if missing:
        raise ValueError(f"Fichiers/onglets manquants : {', '.join(missing)}")
    frames = dict(frames)
    for opt in OPTIONAL:                       # table optionnelle absente -> vide
        frames.setdefault(opt, pd.DataFrame())
    data = schemas.HospitalData(**frames)
    loader = _import("core.data_loader")       # validation stricte = travail de M1
    if loader is not None:
        for n in VALIDATOR_NAMES:
            if hasattr(loader, n):
                getattr(loader, n)(data)       # doit lever une exception si invalide
                break
    return data


# ---------------------------------------------------------------- scénarios
def build_config(values):
    """dict -> ScenarioConfig. Les clés inconnues du schéma sont ignorées
    (robuste si M1 ajoute/retire un champ avant le gel)."""
    schemas = _import("core.schemas")
    cls = getattr(schemas, "ScenarioConfig", None) if schemas else None
    if cls is None:
        return SimpleNamespace(**values)
    ok = {f.name for f in dataclasses.fields(cls)}
    return cls(**{k: v for k, v in values.items() if k in ok})


def list_presets():
    """Presets S1..S5 de M7. ⚠ CONFIRMER avec M7 : JSON PLAT dont les clés
    sont exactement les champs de ScenarioConfig (section 6.1)."""
    out = {}
    if SCENARIOS_DIR.exists():
        for p in sorted(SCENARIOS_DIR.glob("*.json")):
            try:
                out[p.stem] = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                st.warning(f"Preset illisible : {p.name}")
    return out


# ---------------------------------------------------------------- résultats
def show_alerts(res):
    """Alertes de rupture + boucle de rétroaction (Lien 4).
    NB : le document ne définit PAS de classe FeedbackAlert dans schemas.py ;
    on s'appuie sur m2.alertes_rupture et PipelineResult.feedback_triggered."""
    for m_name in ("m3", "m1", "m2"):
        m = getattr(res, m_name, None)
        if m is not None and getattr(m, "status", "") == "INFEASIBLE":
            st.error(f"Module {m_name.upper()} infaisable.")
    for a in (getattr(res.m2, "alertes_rupture", None) or []):
        st.error(a)
    if getattr(res, "feedback_triggered", False):
        st.warning("Boucle de rétroaction activée : chirurgies électives reportées "
                   "sur les semaines en rupture, M1 puis M2 relancés.")


def build_excel(res):
    """Classeur d'export (planning blocs, personnel, commandes, KPIs...)."""
    def df_of(obj):
        return obj if isinstance(obj, pd.DataFrame) else pd.DataFrame()

    sheets = {
        "KPIs": pd.DataFrame(list(res.kpis.items()), columns=["KPI", "Valeur"]),
        "M3_patients": pd.DataFrame(list(res.m3.patients_par_service.items()),
                                    columns=["service", "patients"]),
        "M3_heures_equip": df_of(res.m3.heures_equipements_df),
        "M3_prix_duaux": pd.DataFrame(list(res.m3.prix_duaux.items()),
                                      columns=["contrainte", "prix_dual"]),
        "M1_planning_blocs": df_of(res.m1.planning_blocs_df),
        "M1_planning_personnel": df_of(res.m1.planning_staff_df),
        "M2_commandes": df_of(res.m2.commandes_df),
        "M2_stocks": df_of(res.m2.stocks_df),
        "M2_substitutions": df_of(res.m2.substitutions_df),
    }
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for name, df in sheets.items():
            df.to_excel(w, sheet_name=name[:31], index=False)
    return buf.getvalue()
