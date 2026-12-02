"""Contrôle du contrat de données (Membre 7 — QA).

Vérifie que le jeu de données nominal respecte EXACTEMENT la section 4 de
ARCHITECTURE_SYSTEME_HOPITAL_RO.md, avant qu'il ne soit donné aux solveurs.
Ce fichier ne dépend d'aucun code du projet : il tourne dès qu'il y a des données.

Chaque test liste TOUS les problèmes trouvés d'un coup (et pas seulement le
premier), pour que le Membre 6 puisse tout corriger en une seule passe.

Familles de tests
-----------------
1. Structure   : fichiers présents, colonnes exactes, clés primaires uniques.
2. Valeurs     : types numériques, pas de vide, pas de négatif, domaines
                 autorisés (MEDECIN/INFIRMIER, BLOC/GARDE, SANG/MEDICAMENT...).
3. Cohérence   : liens entre fichiers (clés étrangères, besoin_<ID>_h...).
4. Calibrage   : taille demandée au Membre 6 (section 7) et éléments dont les
                 scénarios S1 à S5 ont besoin (O-, postes de garde, IRM...).
5. Faisabilité : conditions nécessaires simples (budget, heures, chambre froide).

Exécution
---------
    pytest tests/test_contrat_donnees.py -v                 # data/nominal/
    RO_DATA_DIR=chemin/vers/dossier pytest tests/test_contrat_donnees.py -v
    (PowerShell : $env:RO_DATA_DIR="C:\\...\\dossier"; pytest ...)
    (Spyder     : import os; os.environ["RO_DATA_DIR"] = r"C:\\...\\dossier")
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("RO_DATA_DIR", ROOT / "data" / "nominal"))

if not DATA_DIR.is_dir() or not any(DATA_DIR.iterdir()):
    pytest.skip(f"Aucune donnée dans {DATA_DIR} (Membre 6)", allow_module_level=True)

# --------------------------------------------------------------------------- #
# Contrat de la section 4 : colonne -> type ("str", "int", "float")
# --------------------------------------------------------------------------- #
PARAMS_REQUIS = {
    "budget_total_mensuel": float,
    "capacite_chambre_froide": float,
    "horizon_semaines": int,
    "penalite_substitution_sang": float,
    "penalite_rupture_stock": float,
    "seuil_priorite_urgence": int,
    "gurobi_time_limit_sec": int,
    "gurobi_mip_gap": float,
}

CONTRAT: dict[str, dict[str, str]] = {
    "services.csv": {
        "service_id": "str", "nom": "str", "cout_patient": "float",
        "cout_pharma_patient": "float", "poids_priorite": "float",
        "demande_min": "float", "demande_max": "float",
        # + une colonne besoin_<equip_id>_h par équipement (testé plus bas)
    },
    "equipements.csv": {
        "equip_id": "str", "nom": "str", "heures_dispo_mois": "float",
        "cout_maintenance_h": "float",
    },
    "personnel.csv": {
        "staff_id": "str", "nom": "str", "role": "str", "specialite": "str",
        "heures_max_mois": "int", "cout_creneau": "float", "jours_indispo": "str",
    },
    "blocs_et_gardes.csv": {
        "salle_id": "str", "nom": "str", "type_salle": "str",
        "specialite_requise": "str", "min_medecins_garde": "int",
        "min_infirmiers_garde": "int",
    },
    "interventions.csv": {
        "acte_id": "str", "type_acte": "str", "specialite_requise": "str",
        "priorite": "int", "nb_infirmiers": "int", "creneau_min": "int",
        "creneau_max": "int",
    },
    "produits_critiques.csv": {
        "prod_id": "str", "nom": "str", "categorie": "str",
        "duree_vie_semaines": "int", "cout_fixe_livraison": "float",
        "cout_unitaire": "float", "cout_stockage": "float",
        "penalite_peremption": "float", "volume_unitaire": "float",
        "stock_securite": "float", "stock_initial_age1": "float",
    },
    "compatibilite_sang.csv": {
        "prod_donneur": "str", "prod_receveur": "str", "compatible": "int",
        "penalite_sub": "float",
    },
    "consommation_actes.csv": {
        "acte_id": "str", "prod_id": "str", "quantite_par_acte": "float",
    },
}
OPTIONNELS = {
    "consommation_services.csv": {
        "service_id": "str", "prod_id": "str", "quantite_par_patient": "float",
    },
}
CLES_PRIMAIRES = {
    "services.csv": ["service_id"], "equipements.csv": ["equip_id"],
    "personnel.csv": ["staff_id"], "blocs_et_gardes.csv": ["salle_id"],
    "interventions.csv": ["acte_id"], "produits_critiques.csv": ["prod_id"],
    "compatibilite_sang.csv": ["prod_donneur", "prod_receveur"],
    "consommation_actes.csv": ["acte_id", "prod_id"],
    "consommation_services.csv": ["service_id", "prod_id"],
}
# Colonnes qui peuvent être vides (jours_indispo vide = toujours disponible).
PEUT_ETRE_VIDE = {("personnel.csv", "jours_indispo")}

ROLES = {"MEDECIN", "INFIRMIER"}
SPECIALITES_INFIRMIERS = {"INF_BLOC", "INF_GARDE"}
TYPES_SALLE = {"BLOC", "GARDE"}
CATEGORIES = {"SANG", "MEDICAMENT"}
NB_CRENEAUX = 84
NB_JOURS = 28
DUREE = {0: 6.0, 1: 6.0, 2: 12.0}  # M, A, N

TOUS = {**CONTRAT, **OPTIONNELS}


# --------------------------------------------------------------------------- #
# Chargement
# --------------------------------------------------------------------------- #
def _lire_csv(nom: str) -> pd.DataFrame | None:
    chemin = DATA_DIR / nom
    if not chemin.is_file():
        return None
    return pd.read_csv(chemin, encoding="utf-8", dtype=str, keep_default_na=False)


@pytest.fixture(scope="module")
def tables() -> dict[str, pd.DataFrame]:
    return {nom: df for nom in TOUS if (df := _lire_csv(nom)) is not None}


@pytest.fixture(scope="module")
def params() -> dict[str, Any]:
    chemin = DATA_DIR / "parametres_globaux.json"
    if not chemin.is_file():
        pytest.fail("parametres_globaux.json absent")
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


def table(tables, nom: str) -> pd.DataFrame:
    """Table typée selon le contrat ; skip si fichier ou colonnes absents
    (ces problèmes sont déjà signalés par les tests de structure)."""
    if nom not in tables:
        pytest.skip(f"{nom} absent (voir test_fichiers_presents)")
    df = tables[nom]
    manquantes = set(TOUS[nom]) - set(df.columns)
    if manquantes:
        pytest.skip(f"{nom} : colonnes manquantes (voir test_colonnes_exactes)")
    df = df.copy()
    for col, typ in TOUS[nom].items():
        if typ in ("int", "float"):
            df[col] = pd.to_numeric(df[col].str.strip(), errors="coerce")
        else:
            df[col] = df[col].str.strip()
    return df


def jours(valeur: str) -> list[str]:
    return [x.strip() for x in str(valeur).split(";") if x.strip()]


def verifier(erreurs: list[str], titre: str) -> None:
    """Échoue en listant toutes les erreurs (au plus 40 lignes)."""
    if erreurs:
        extrait = erreurs[:40] + ([f"... et {len(erreurs) - 40} autres"]
                                  if len(erreurs) > 40 else [])
        pytest.fail(f"{titre} ({len(erreurs)} problème(s)) :\n  - "
                    + "\n  - ".join(extrait), pytrace=False)


# --------------------------------------------------------------------------- #
# 1. Structure
# --------------------------------------------------------------------------- #
def test_fichiers_presents():
    attendus = ["parametres_globaux.json", *CONTRAT]
    manquants = [f for f in attendus if not (DATA_DIR / f).is_file()]
    connus = set(attendus) | set(OPTIONNELS)
    inconnus = sorted(p.name for p in DATA_DIR.iterdir()
                      if p.is_file() and p.name not in connus)
    erreurs = [f"fichier manquant : {f}" for f in manquants]
    erreurs += [f"fichier non prévu par la spec (ignoré par l'IHM) : {f}" for f in inconnus]
    verifier(erreurs, f"Fichiers de {DATA_DIR}")


def test_parametres_globaux(params):
    erreurs = []
    for cle, typ in PARAMS_REQUIS.items():
        if cle not in params:
            erreurs.append(f"clé manquante : {cle}")
            continue
        val = params[cle]
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            erreurs.append(f"{cle} = {val!r} n'est pas un nombre")
        elif typ is int and not float(val).is_integer():
            erreurs.append(f"{cle} = {val} devrait être un entier")
        elif val <= 0:
            erreurs.append(f"{cle} = {val} doit être > 0")
    if params.get("horizon_semaines", 4) != 4:
        erreurs.append("horizon_semaines doit valoir 4 (convention 1.1)")
    gap = params.get("gurobi_mip_gap")
    if isinstance(gap, (int, float)) and not 0 < gap < 1:
        erreurs.append(f"gurobi_mip_gap = {gap} doit être entre 0 et 1")
    seuil = params.get("seuil_priorite_urgence")
    if isinstance(seuil, (int, float)) and not 1 <= seuil <= 10:
        erreurs.append(f"seuil_priorite_urgence = {seuil} doit être entre 1 et 10")
    verifier(erreurs, "parametres_globaux.json (section 4.1)")


@pytest.mark.parametrize("nom", list(TOUS))
def test_colonnes_exactes(tables, nom):
    if nom not in tables:
        if nom in OPTIONNELS:
            pytest.skip(f"{nom} est optionnel")
        pytest.skip(f"{nom} absent (voir test_fichiers_presents)")
    colonnes = list(tables[nom].columns)
    attendues = list(TOUS[nom])
    erreurs = [f"colonne manquante : {c}" for c in attendues if c not in colonnes]
    supplementaires = [c for c in colonnes if c not in attendues]
    if nom == "services.csv":
        supplementaires = [c for c in supplementaires
                           if not (c.startswith("besoin_") and c.endswith("_h"))]
    erreurs += [f"colonne non prévue : {c}" for c in supplementaires]
    if erreurs:
        erreurs.append(f"colonnes reçues : {colonnes}")
    verifier(erreurs, f"{nom} (section 4)")


@pytest.mark.parametrize("nom", list(CLES_PRIMAIRES))
def test_cles_primaires_uniques(tables, nom):
    df = table(tables, nom)
    cle = CLES_PRIMAIRES[nom]
    vides = df[(df[cle] == "").any(axis=1)]
    doublons = df[df.duplicated(cle, keep=False)]
    erreurs = [f"ligne {i + 2} : clé vide" for i in vides.index]
    erreurs += [f"doublon : {tuple(r)}" for r in doublons[cle].drop_duplicates().values]
    verifier(erreurs, f"{nom} : clé primaire {cle}")


# --------------------------------------------------------------------------- #
# 2. Valeurs
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("nom", list(TOUS))
def test_types_vides_et_negatifs(tables, nom):
    if nom in OPTIONNELS and nom not in tables:
        pytest.skip(f"{nom} est optionnel")
    brut = tables.get(nom)
    df = table(tables, nom)
    erreurs = []
    for col, typ in TOUS[nom].items():
        for i in df.index:
            texte = brut.at[i, col].strip()
            ligne = f"ligne {i + 2}, {col}"
            if texte == "":
                if (nom, col) not in PEUT_ETRE_VIDE:
                    erreurs.append(f"{ligne} : valeur vide")
                continue
            if typ == "str":
                continue
            val = df.at[i, col]
            if pd.isna(val):
                erreurs.append(f"{ligne} : {texte!r} n'est pas un nombre "
                               "(séparateur décimal = point)")
            elif typ == "int" and not float(val).is_integer():
                erreurs.append(f"{ligne} : {texte} devrait être un entier")
            elif val < 0:
                erreurs.append(f"{ligne} : {texte} est négatif")
    verifier(erreurs, f"{nom} : types et valeurs")


def test_domaines_des_valeurs(tables):
    erreurs = []
    pers = table(tables, "personnel.csv")
    for r in pers.itertuples():
        if r.role not in ROLES:
            erreurs.append(f"personnel {r.staff_id} : role {r.role!r} ∉ {sorted(ROLES)}")
        if r.role == "INFIRMIER" and r.specialite not in SPECIALITES_INFIRMIERS:
            erreurs.append(f"personnel {r.staff_id} : infirmier de spécialité "
                           f"{r.specialite!r} ∉ {sorted(SPECIALITES_INFIRMIERS)}")
        if not r.heures_max_mois > 0:
            erreurs.append(f"personnel {r.staff_id} : heures_max_mois doit être > 0")
        for j in jours(r.jours_indispo):
            if not j.isdigit() or not 1 <= int(j) <= NB_JOURS:
                erreurs.append(f"personnel {r.staff_id} : jour d'indisponibilité "
                               f"{j!r} hors de 1..{NB_JOURS} (séparateur « ; »)")
    salles = table(tables, "blocs_et_gardes.csv")
    for r in salles.itertuples():
        if r.type_salle not in TYPES_SALLE:
            erreurs.append(f"salle {r.salle_id} : type_salle {r.type_salle!r} ∉ "
                           f"{sorted(TYPES_SALLE)}")
        elif r.type_salle == "BLOC" and (r.min_medecins_garde or r.min_infirmiers_garde):
            erreurs.append(f"salle {r.salle_id} : un BLOC doit avoir min_*_garde = 0")
        elif r.type_salle == "GARDE" and r.min_medecins_garde + r.min_infirmiers_garde == 0:
            erreurs.append(f"salle {r.salle_id} : poste de GARDE sans effectif minimum")
    interv = table(tables, "interventions.csv")
    for r in interv.itertuples():
        if not 1 <= r.priorite <= 10:
            erreurs.append(f"intervention {r.acte_id} : priorite {r.priorite} ∉ [1, 10]")
        if not 0 <= r.creneau_min <= r.creneau_max <= NB_CRENEAUX - 1:
            erreurs.append(f"intervention {r.acte_id} : fenêtre [{r.creneau_min}, "
                           f"{r.creneau_max}] invalide (0 ≤ min ≤ max ≤ 83)")
        elif not any(t % 3 != 2 for t in range(int(r.creneau_min), int(r.creneau_max) + 1)):
            erreurs.append(f"intervention {r.acte_id} : fenêtre sans créneau de jour")
        if r.nb_infirmiers < 1:
            erreurs.append(f"intervention {r.acte_id} : nb_infirmiers doit être ≥ 1")
    prods = table(tables, "produits_critiques.csv")
    for r in prods.itertuples():
        if r.categorie not in CATEGORIES:
            erreurs.append(f"produit {r.prod_id} : categorie {r.categorie!r} ∉ "
                           f"{sorted(CATEGORIES)}")
        if r.duree_vie_semaines < 1:
            erreurs.append(f"produit {r.prod_id} : duree_vie_semaines doit être ≥ 1")
        if r.volume_unitaire <= 0:
            erreurs.append(f"produit {r.prod_id} : volume_unitaire doit être > 0")
    serv = table(tables, "services.csv")
    for r in serv.itertuples():
        if r.demande_min > r.demande_max:
            erreurs.append(f"service {r.service_id} : demande_min > demande_max")
        if r.cout_patient <= 0:
            erreurs.append(f"service {r.service_id} : cout_patient doit être > 0")
    compat = table(tables, "compatibilite_sang.csv")
    for r in compat.itertuples():
        if r.compatible not in (0, 1):
            erreurs.append(f"compatibilité {r.prod_donneur}->{r.prod_receveur} : "
                           f"compatible = {r.compatible} ∉ {{0, 1}}")
        if r.prod_donneur == r.prod_receveur and r.penalite_sub != 0:
            erreurs.append(f"compatibilité {r.prod_donneur}->{r.prod_receveur} : "
                           "penalite_sub doit être 0 pour un produit identique")
    verifier(erreurs, "Domaines des valeurs (section 4)")


# --------------------------------------------------------------------------- #
# 3. Cohérence entre fichiers
# --------------------------------------------------------------------------- #
def test_colonnes_besoin_equipements(tables):
    serv = tables.get("services.csv")
    equip = table(tables, "equipements.csv")
    if serv is None:
        pytest.skip("services.csv absent")
    ids = set(equip["equip_id"])
    colonnes = {c[len("besoin_"):-len("_h")] for c in serv.columns
                if c.startswith("besoin_") and c.endswith("_h")}
    erreurs = [f"services.csv : colonne besoin_{e}_h manquante pour l'équipement {e}"
               for e in sorted(ids - colonnes)]
    erreurs += [f"services.csv : besoin_{e}_h ne correspond à aucun equip_id"
                for e in sorted(colonnes - ids)]
    for e in sorted(ids & colonnes):
        vals = pd.to_numeric(serv[f"besoin_{e}_h"], errors="coerce")
        if vals.isna().any() or (vals < 0).any():
            erreurs.append(f"services.csv : besoin_{e}_h contient des valeurs invalides")
    verifier(erreurs, "Équipements ↔ colonnes besoin_<ID>_h (section 4.3)")


def test_cles_etrangeres(tables):
    erreurs = []
    pers = table(tables, "personnel.csv")
    interv = table(tables, "interventions.csv")
    salles = table(tables, "blocs_et_gardes.csv")
    prods = table(tables, "produits_critiques.csv")
    serv = table(tables, "services.csv")

    spe_med = set(pers.loc[pers["role"] == "MEDECIN", "specialite"])
    spe_tous = set(pers["specialite"])
    for r in interv.itertuples():
        if r.specialite_requise not in spe_med:
            erreurs.append(f"intervention {r.acte_id} : aucun MEDECIN de spécialité "
                           f"{r.specialite_requise!r}")
    for r in salles.itertuples():
        if r.specialite_requise != "ALL" and r.specialite_requise not in spe_tous:
            erreurs.append(f"salle {r.salle_id} : spécialité {r.specialite_requise!r} "
                           "absente du personnel (ou « ALL »)")
    spe_bloc = set(salles.loc[salles["type_salle"] == "BLOC", "specialite_requise"])
    for spe in sorted(set(interv["specialite_requise"])):
        if "ALL" not in spe_bloc and spe not in spe_bloc:
            erreurs.append(f"aucun BLOC n'accepte la spécialité {spe!r} "
                           "(interventions impossibles à placer)")

    ids_prod = set(prods["prod_id"])
    sang = set(prods.loc[prods["categorie"] == "SANG", "prod_id"])
    compat = table(tables, "compatibilite_sang.csv")
    for r in compat.itertuples():
        for p in (r.prod_donneur, r.prod_receveur):
            if p not in sang:
                erreurs.append(f"compatibilité : {p!r} n'est pas un produit SANG")
    paires = set(zip(compat["prod_donneur"], compat["prod_receveur"]))
    for p in sorted(sang):
        if (p, p) not in paires:
            erreurs.append(f"compatibilité : ligne {p} -> {p} (identique) manquante")

    conso = table(tables, "consommation_actes.csv")
    ids_actes = set(interv["acte_id"]) | set(interv["type_acte"])
    for r in conso.itertuples():
        if r.acte_id not in ids_actes:
            erreurs.append(f"consommation_actes : acte {r.acte_id!r} inconnu")
        if r.prod_id not in ids_prod:
            erreurs.append(f"consommation_actes : produit {r.prod_id!r} inconnu")
    if "consommation_services.csv" in tables:
        cs = table(tables, "consommation_services.csv")
        for r in cs.itertuples():
            if r.service_id not in set(serv["service_id"]):
                erreurs.append(f"consommation_services : service {r.service_id!r} inconnu")
            if r.prod_id not in ids_prod:
                erreurs.append(f"consommation_services : produit {r.prod_id!r} inconnu")
    verifier(erreurs, "Clés étrangères entre fichiers")


# --------------------------------------------------------------------------- #
# 4. Calibrage : ce que la spec demande au jeu nominal et aux scénarios
# --------------------------------------------------------------------------- #
def test_taille_du_jeu_nominal(tables):
    """Section 7, Membre 6, mission 1."""
    serv = table(tables, "services.csv")
    equip = table(tables, "equipements.csv")
    pers = table(tables, "personnel.csv")
    salles = table(tables, "blocs_et_gardes.csv")
    interv = table(tables, "interventions.csv")
    prods = table(tables, "produits_critiques.csv")
    n_bloc = int((salles["type_salle"] == "BLOC").sum())
    n_garde = int((salles["type_salle"] == "GARDE").sum())
    n_sang = int((prods["categorie"] == "SANG").sum())
    n_med = int((prods["categorie"] == "MEDICAMENT").sum())
    plaquettes = prods[(prods["categorie"] == "SANG") & (prods["duree_vie_semaines"] == 1)]
    erreurs = []
    if len(serv) != 4:
        erreurs.append(f"{len(serv)} services au lieu de 4")
    if len(equip) != 2:
        erreurs.append(f"{len(equip)} équipements au lieu de 2 (IRM, SCAN)")
    if not 18 <= len(pers) <= 25:
        erreurs.append(f"{len(pers)} soignants au lieu de 18 à 25")
    if n_bloc != 4 or n_garde != 2:
        erreurs.append(f"{n_bloc} BLOC et {n_garde} GARDE au lieu de 4 et 2")
    if not 45 <= len(interv) <= 60:
        erreurs.append(f"{len(interv)} interventions au lieu de 45 à 60")
    if len(prods) != 8:
        erreurs.append(f"{len(prods)} produits au lieu de 8")
    if n_sang < 5 or plaquettes.empty:
        erreurs.append(f"{n_sang} produits SANG : il en faut 5 (4 groupes sanguins "
                       "+ plaquettes, durée de vie 1 semaine)")
    if n_med != 3:
        erreurs.append(f"{n_med} MEDICAMENT au lieu de 3")
    verifier(erreurs, "Taille du jeu nominal (section 7, Membre 6)")


def test_elements_requis_par_les_scenarios(tables, params):
    """Sans ces éléments, un scénario de la section 8.2 ne peut rien montrer."""
    serv = set(table(tables, "services.csv")["service_id"])
    equip = set(table(tables, "equipements.csv")["equip_id"])
    salles = table(tables, "blocs_et_gardes.csv")
    interv = table(tables, "interventions.csv")
    prods = table(tables, "produits_critiques.csv")
    compat = table(tables, "compatibilite_sang.csv")
    erreurs = []
    for s in ("URG", "CHIR"):
        if s not in serv:
            erreurs.append(f"service {s} absent (lien 1 et scénario S2)")
    if "IRM" not in equip:
        erreurs.append("équipement IRM absent (scénario S3)")
    if not (salles["type_salle"] == "GARDE").any():
        erreurs.append("aucun poste de GARDE (permanence M1, scénario S5)")
    if "SANG_O_NEG" not in set(prods["prod_id"]):
        erreurs.append("produit SANG_O_NEG absent (substitution du scénario S2)")
    else:
        donne = compat[(compat["prod_donneur"] == "SANG_O_NEG")
                       & (compat["prod_receveur"] != "SANG_O_NEG")
                       & (compat["compatible"] == 1)]
        if donne.empty:
            erreurs.append("O- n'est donneur d'aucun autre groupe (substitution S2)")
    seuil = params.get("seuil_priorite_urgence", 8)
    if not (interv["priorite"] >= seuil).any():
        erreurs.append(f"aucune intervention urgente (priorite ≥ {seuil})")
    if not (interv["priorite"] < seuil).any():
        erreurs.append(f"aucune intervention élective (priorite < {seuil}) : "
                       "la boucle de rétroaction n'aurait rien à reporter")
    if not table(tables, "consommation_actes.csv")["prod_id"].isin(
            prods.loc[prods["categorie"] == "SANG", "prod_id"]).any():
        erreurs.append("aucun acte ne consomme de sang : M2 ne verra jamais l'effet de M1")
    verifier(erreurs, "Éléments nécessaires aux scénarios S1 à S5")


# --------------------------------------------------------------------------- #
# 5. Faisabilité : conditions nécessaires (une instance qui les viole sera
#    infaisable ou ne s'appuiera que sur les variables d'écart).
# --------------------------------------------------------------------------- #
def test_faisabilite_module3(tables, params):
    serv = table(tables, "services.csv")
    equip = table(tables, "equipements.csv")
    erreurs = []
    besoin_budget = float(((serv["cout_patient"] + serv["cout_pharma_patient"])
                           * serv["demande_min"]).sum())
    budget = float(params.get("budget_total_mensuel", 0))
    if besoin_budget > budget:
        erreurs.append(f"budget {budget:,.0f} DT < coût des demandes minimales "
                       f"{besoin_budget:,.0f} DT")
    for r in equip.itertuples():
        col = f"besoin_{r.equip_id}_h"
        if col in serv:
            heures = float((pd.to_numeric(serv[col], errors="coerce")
                            * serv["demande_min"]).sum())
            if heures > r.heures_dispo_mois:
                erreurs.append(f"{r.equip_id} : {heures:.0f} h nécessaires pour les "
                               f"demandes minimales > {r.heures_dispo_mois:.0f} h disponibles")
    verifier(erreurs, "Faisabilité de M3 au nominal")


def test_faisabilite_module1(tables):
    pers = table(tables, "personnel.csv")
    salles = table(tables, "blocs_et_gardes.csv")
    interv = table(tables, "interventions.csv")
    erreurs = []
    gardes = salles[salles["type_salle"] == "GARDE"]
    heures_dispo = {}
    for role in ROLES:
        sous = pers[pers["role"] == role]
        heures_dispo[role] = float(sum(
            min(r.heures_max_mois,
                (NB_JOURS - len(jours(r.jours_indispo))) * 24) for r in sous.itertuples()))
    heures_garde = {
        "MEDECIN": float(gardes["min_medecins_garde"].sum()) * 28 * 24,
        "INFIRMIER": float(gardes["min_infirmiers_garde"].sum()) * 28 * 24,
    }
    for role in ROLES:
        if heures_garde[role] > heures_dispo[role]:
            erreurs.append(f"{role} : {heures_garde[role]:.0f} h de garde à couvrir "
                           f"> {heures_dispo[role]:.0f} h disponibles (intérim permanent)")
    n_inf = int((pers["role"] == "INFIRMIER").sum())
    if len(interv) and interv["nb_infirmiers"].max() > n_inf:
        erreurs.append(f"une intervention demande {interv['nb_infirmiers'].max()} "
                       f"infirmiers, il n'y en a que {n_inf}")
    n_bloc = int((salles["type_salle"] == "BLOC").sum())
    if len(interv) > n_bloc * 56:
        erreurs.append(f"{len(interv)} interventions > {n_bloc * 56} créneaux de bloc")
    verifier(erreurs, "Faisabilité de M1 (conditions nécessaires)")


def test_faisabilite_module2(tables, params):
    prods = table(tables, "produits_critiques.csv")
    erreurs = []
    volume = float((prods["volume_unitaire"]
                    * (prods["stock_initial_age1"] + prods["stock_securite"])).sum())
    capacite = float(params.get("capacite_chambre_froide", math.inf))
    if volume > capacite:
        erreurs.append(f"stock initial + sécurité = {volume:.0f} U > chambre froide "
                       f"{capacite:.0f} U")
    for r in prods.itertuples():
        if r.duree_vie_semaines >= 2 and r.stock_securite > 0 and r.cout_unitaire <= 0:
            erreurs.append(f"produit {r.prod_id} : cout_unitaire nul")
    verifier(erreurs, "Faisabilité de M2 (chambre froide)")
