"""core/data_loader.py - Chargement & validation des données (CSV / Excel / JSON).

Sources acceptées
    * un dossier contenant les 9 (+1 optionnel) fichiers de la section 4 ;
    * un classeur Excel multi-onglets (un onglet par fichier, nommé comme le CSV
      sans extension ; onglet `parametres_globaux` sur 2 colonnes cle/valeur) ;
    * un dict {champ HospitalData: DataFrame} + "params" (utilisé par l'IHM).

API publique
    load_hospital_data(source)        -> HospitalData   (valide, sinon lève)
    validate_hospital_data(data)      -> list[str]      (avertissements ; lève si erreur)
    frames_from_excel(fichier)        -> dict
    to_excel_bytes(data)              -> bytes          (modèle Excel ré-importable)
"""
from __future__ import annotations

import io
import json
import math
from pathlib import Path
from typing import Dict, List, Union

import pandas as pd

from core.schemas import HospitalData

# Nom de fichier (sans extension) -> champ de HospitalData
FILE_TO_FIELD: Dict[str, str] = {
    "services": "services_df",
    "equipements": "equipements_df",
    "personnel": "personnel_df",
    "blocs_et_gardes": "blocs_df",
    "interventions": "interventions_df",
    "produits_critiques": "produits_df",
    "compatibilite_sang": "compatibilite_sang_df",
    "consommation_actes": "consommation_actes_df",
    "consommation_services": "consommation_services_df",
}
FIELD_TO_FILE = {v: k for k, v in FILE_TO_FIELD.items()}
OPTIONAL_FIELDS = {"consommation_services_df"}

# Colonnes obligatoires (section 4) : nom -> type attendu ("str", "num", "int")
SCHEMA: Dict[str, Dict[str, str]] = {
    "services_df": {
        "service_id": "str", "cout_patient": "num", "cout_pharma_patient": "num",
        "poids_priorite": "num", "demande_min": "num", "demande_max": "num",
    },
    "equipements_df": {"equip_id": "str", "heures_dispo_mois": "num"},
    "personnel_df": {
        "staff_id": "str", "nom": "str", "role": "str", "specialite": "str",
        "heures_max_mois": "num", "cout_creneau": "num",
    },
    "blocs_df": {"salle_id": "str", "nom": "str", "type_salle": "str", "specialite_requise": "str"},
    "interventions_df": {
        "acte_id": "str", "type_acte": "str", "specialite_requise": "str", "priorite": "int",
        "nb_infirmiers": "int", "creneau_min": "int", "creneau_max": "int",
    },
    "produits_df": {
        "prod_id": "str", "duree_vie_semaines": "int", "cout_fixe_livraison": "num",
        "cout_unitaire": "num", "cout_stockage": "num", "penalite_peremption": "num",
        "volume_unitaire": "num", "stock_securite": "num", "stock_initial_age1": "num",
    },
    "compatibilite_sang_df": {"prod_donneur": "str", "prod_receveur": "str", "compatible": "int"},
    "consommation_actes_df": {"prod_id": "str", "quantite_par_acte": "num"},
    "consommation_services_df": {"service_id": "str", "prod_id": "str", "quantite_par_patient": "num"},
}
PRIMARY_KEYS = {
    "services_df": "service_id", "equipements_df": "equip_id", "personnel_df": "staff_id",
    "blocs_df": "salle_id", "interventions_df": "acte_id", "produits_df": "prod_id",
}
REQUIRED_PARAMS = {"budget_total_mensuel": "num", "horizon_semaines": "int"}
PARAM_DEFAULTS = {
    "capacite_chambre_froide": 500.0,
    "penalite_substitution_sang": 25.0,
    "penalite_rupture_stock": 5000.0,
    "penalite_depassement_budget": 10000.0,
    "seuil_priorite_urgence": 8,
    "gurobi_time_limit_sec": 30,
    "gurobi_mip_gap": 0.01,
    "date_reference": "2026-12-01 08:00",
}


class DataValidationError(ValueError):
    """Erreur de validation lisible (liste de messages en français)."""

    def __init__(self, errors: List[str]):
        self.errors = list(errors)
        super().__init__("Données invalides :\n- " + "\n- ".join(self.errors))


# --------------------------------------------------------------------- lecture
def _read_csv(path_or_buffer) -> pd.DataFrame:
    df = pd.read_csv(path_or_buffer, encoding="utf-8", sep=",", keep_default_na=True)
    df.columns = [str(c).strip() for c in df.columns]
    return df


def _params_from_sheet(df: pd.DataFrame) -> dict:
    """Onglet `parametres_globaux` : 2 colonnes (cle, valeur) ou 1 ligne d'en-têtes."""
    if df.shape[1] == 2 and df.shape[0] >= 1:
        out = {}
        for k, v in zip(df.iloc[:, 0], df.iloc[:, 1]):
            if pd.isna(k):
                continue
            if isinstance(v, str):
                try:
                    v = json.loads(v)
                except (ValueError, TypeError):
                    pass
            out[str(k).strip()] = v.item() if hasattr(v, "item") else v
        return out
    row = df.iloc[0].to_dict()
    return {str(k): (v.item() if hasattr(v, "item") else v) for k, v in row.items()}


def frames_from_directory(directory: Union[str, Path]) -> dict:
    directory = Path(directory)
    if not directory.is_dir():
        raise FileNotFoundError(f"Dossier de données introuvable : {directory}")
    frames: dict = {}
    p = directory / "parametres_globaux.json"
    if p.exists():
        frames["params"] = json.loads(p.read_text(encoding="utf-8"))
    for stem, fld in FILE_TO_FIELD.items():
        f = directory / f"{stem}.csv"
        if f.exists():
            frames[fld] = _read_csv(f)
    return frames


def frames_from_excel(source) -> dict:
    frames: dict = {}
    for sheet, df in pd.read_excel(source, sheet_name=None).items():
        s = str(sheet).strip().lower()
        df.columns = [str(c).strip() for c in df.columns]
        if s in FILE_TO_FIELD:
            frames[FILE_TO_FIELD[s]] = df
        elif s == "parametres_globaux":
            frames["params"] = _params_from_sheet(df)
    return frames


def frames_from_files(files) -> tuple[dict, List[str]]:
    """Fichiers uploadés (objets avec .name et lecture) -> (frames, fichiers ignorés)."""
    frames: dict = {}
    ignored: List[str] = []
    for f in files:
        name = Path(getattr(f, "name", str(f)))
        stem, ext = name.stem.lower(), name.suffix.lower()
        if ext == ".json" and stem == "parametres_globaux":
            frames["params"] = json.load(f)
        elif ext == ".csv" and stem in FILE_TO_FIELD:
            frames[FILE_TO_FIELD[stem]] = _read_csv(f)
        elif ext in (".xlsx", ".xls"):
            frames.update(frames_from_excel(f))
        else:
            ignored.append(name.name)
    return frames, ignored


def build_hospital_data(frames: dict) -> HospitalData:
    required = ["params"] + [f for f in FILE_TO_FIELD.values() if f not in OPTIONAL_FIELDS]
    missing = [FIELD_TO_FILE.get(k, k) for k in required if k not in frames]
    if missing:
        raise DataValidationError([f"Fichier/onglet manquant : {m}" for m in missing])
    kwargs = {k: frames[k] for k in FILE_TO_FIELD.values() if k in frames}
    for opt in OPTIONAL_FIELDS:
        kwargs.setdefault(opt, pd.DataFrame(columns=list(SCHEMA[opt])))
    params = {**PARAM_DEFAULTS, **dict(frames["params"])}
    return HospitalData(params=params, **{k: v.copy() for k, v in kwargs.items()})


def load_hospital_data(source: Union[str, Path, dict]) -> HospitalData:
    """Charge (dossier, fichier Excel ou dict de frames) puis valide."""
    if isinstance(source, dict):
        frames = source
    else:
        path = Path(source)
        if path.is_dir():
            frames = frames_from_directory(path)
        elif path.suffix.lower() in (".xlsx", ".xls"):
            frames = frames_from_excel(path)
        else:
            raise ValueError(f"Source non reconnue : {source} (dossier ou .xlsx attendu)")
    data = build_hospital_data(frames)
    validate_hospital_data(data)
    return data


# Alias tolérés par l'IHM et les tests QA
load_data = load_hospital_data
load_from_directory = load_hospital_data


# ------------------------------------------------------------------ validation
def _is_num(v) -> bool:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return False
    return math.isfinite(x)


def validate_hospital_data(data: HospitalData) -> List[str]:
    """Lève DataValidationError si les données sont incohérentes.

    Retourne la liste des avertissements non bloquants.
    """
    errors: List[str] = []
    warnings: List[str] = []

    # -- paramètres
    params = data.params or {}
    for k, kind in REQUIRED_PARAMS.items():
        if k not in params:
            errors.append(f"parametres_globaux : clé obligatoire « {k} » absente")
        elif not _is_num(params[k]) or float(params[k]) <= 0:
            errors.append(f"parametres_globaux : « {k} » doit être un nombre > 0 (reçu {params[k]!r})")

    # -- colonnes, types, valeurs négatives, clés primaires
    for fld, cols in SCHEMA.items():
        df = getattr(data, fld, None)
        fname = FIELD_TO_FILE[fld] + ".csv"
        if df is None or not isinstance(df, pd.DataFrame):
            errors.append(f"{fname} : table absente")
            continue
        if fld == "consommation_actes_df" and not ({"acte_id", "type_acte"} & set(df.columns)):
            errors.append(f"{fname} : il faut une colonne « acte_id » ou « type_acte »")
        if fld in OPTIONAL_FIELDS and df.empty:
            continue
        missing = [c for c in cols if c not in df.columns]
        if missing:
            errors.append(f"{fname} : colonnes manquantes {missing}")
            continue
        if df.empty and fld not in ("compatibilite_sang_df", "consommation_actes_df"):
            errors.append(f"{fname} : la table est vide")
            continue
        for c, kind in cols.items():
            if kind == "str":
                if df[c].isna().any():
                    errors.append(f"{fname} : valeurs vides dans « {c} »")
                continue
            bad = [i + 2 for i, v in enumerate(df[c]) if not _is_num(v)]
            if bad:
                errors.append(f"{fname} : « {c} » non numérique aux lignes {bad[:5]}")
                continue
            if (pd.to_numeric(df[c]) < 0).any():
                errors.append(f"{fname} : valeurs négatives dans « {c} »")
        pk = PRIMARY_KEYS.get(fld)
        if pk and pk in df.columns:
            dup = df[pk].astype(str)[df[pk].astype(str).duplicated()].unique().tolist()
            if dup:
                errors.append(f"{fname} : identifiants dupliqués dans « {pk} » : {dup[:5]}")

    if errors:
        raise DataValidationError(errors)

    # -- cohérence inter-fichiers (clés étrangères)
    services, equip = data.services_df, data.equipements_df
    for eid in equip["equip_id"].astype(str):
        if f"besoin_{eid}_h" not in services.columns:
            errors.append(f"services.csv : colonne « besoin_{eid}_h » attendue pour l'équipement {eid}")
    bad = services[pd.to_numeric(services["demande_min"]) > pd.to_numeric(services["demande_max"])]
    for sid in bad["service_id"]:
        errors.append(f"services.csv : demande_min > demande_max pour {sid}")

    pers = data.personnel_df
    roles = set(pers["role"].astype(str).str.upper())
    if not roles <= {"MEDECIN", "INFIRMIER"}:
        errors.append(f"personnel.csv : rôle inconnu {sorted(roles - {'MEDECIN', 'INFIRMIER'})} (MEDECIN/INFIRMIER)")
    if "jours_indispo" in pers.columns:
        horizon_days = 7 * int(float(params.get("horizon_semaines", 4)))
        for sid, val in zip(pers["staff_id"], pers["jours_indispo"]):
            if pd.isna(val) or str(val).strip() == "":
                continue
            try:
                days = [int(float(x)) for x in str(val).replace(",", ";").split(";") if x.strip()]
            except ValueError:
                errors.append(f"personnel.csv : jours_indispo illisible pour {sid} ({val!r})")
                continue
            if any(d < 1 or d > horizon_days for d in days):
                warnings.append(f"personnel.csv : {sid} a des jours d'absence hors horizon 1..{horizon_days}")

    blocs = data.blocs_df
    types = set(blocs["type_salle"].astype(str).str.upper())
    if not types <= {"BLOC", "GARDE"}:
        errors.append(f"blocs_et_gardes.csv : type_salle inconnu {sorted(types - {'BLOC', 'GARDE'})}")
    if "BLOC" not in types:
        warnings.append("blocs_et_gardes.csv : aucune salle de type BLOC (aucune chirurgie planifiable)")

    interv = data.interventions_df
    T = 21 * int(float(params.get("horizon_semaines", 4)))
    for r in interv.itertuples(index=False):
        if int(r.creneau_min) > int(r.creneau_max):
            errors.append(f"interventions.csv : {r.acte_id} creneau_min > creneau_max")
        if int(r.creneau_max) > T - 1:
            warnings.append(f"interventions.csv : {r.acte_id} creneau_max > {T - 1} (tronqué à l'horizon)")
        if not 1 <= int(r.priorite) <= 10:
            errors.append(f"interventions.csv : {r.acte_id} priorite hors [1, 10]")
    specs_staff = set(pers.loc[pers["role"].astype(str).str.upper() == "MEDECIN", "specialite"].astype(str).str.upper())
    missing_specs = set(interv["specialite_requise"].astype(str).str.upper()) - specs_staff
    if missing_specs:
        warnings.append(f"interventions.csv : aucune chirurgien pour {sorted(missing_specs)} (actes non planifiables)")

    prods = set(data.produits_df["prod_id"].astype(str))
    for fld, cols in (("compatibilite_sang_df", ("prod_donneur", "prod_receveur")),
                      ("consommation_actes_df", ("prod_id",)),
                      ("consommation_services_df", ("prod_id",))):
        df = getattr(data, fld)
        if df is None or df.empty:
            continue
        for c in cols:
            unknown = set(df[c].astype(str)) - prods
            if unknown:
                errors.append(f"{FIELD_TO_FILE[fld]}.csv : produits inconnus dans « {c} » : {sorted(unknown)[:5]}")
    ca = data.consommation_actes_df
    if not ca.empty:
        key = "acte_id" if "acte_id" in ca.columns else "type_acte"
        known = set(interv[key].astype(str))
        unknown = set(ca[key].astype(str)) - known
        if unknown:
            warnings.append(f"consommation_actes.csv : {key} sans intervention correspondante : {sorted(unknown)[:5]}")
    cs = data.consommation_services_df
    if cs is not None and not cs.empty:
        unknown = set(cs["service_id"].astype(str)) - set(services["service_id"].astype(str))
        if unknown:
            errors.append(f"consommation_services.csv : services inconnus {sorted(unknown)}")

    if errors:
        raise DataValidationError(errors)
    return warnings


validate = validate_hospital_data


# ---------------------------------------------------------------------- export
def to_excel_bytes(data: HospitalData) -> bytes:
    """Classeur multi-onglets ré-importable (modèle pour l'utilisateur)."""
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        pd.DataFrame(
            [(k, json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v)
             for k, v in data.params.items()],
            columns=["cle", "valeur"],
        ).to_excel(w, sheet_name="parametres_globaux", index=False)
        for fld, stem in FIELD_TO_FILE.items():
            df = getattr(data, fld, None)
            if isinstance(df, pd.DataFrame):
                df.to_excel(w, sheet_name=stem[:31], index=False)
    return buf.getvalue()
