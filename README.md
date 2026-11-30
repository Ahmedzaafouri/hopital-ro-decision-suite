# Spécification d'Architecture & Guide de Conception
## Projet RO-RT3 : Suite Intégrée d'Aide à la Décision pour la Gestion d'un Centre de Santé Régional

* **Date limite de soumission :** 12 décembre 2026 à 23h59
* **Équipe :** 7 étudiants (strictement)
* **Moteur d'optimisation :** Python 3.10+ & Gurobi (`gurobipy`)
* **Classes couvertes :** PL (Module 3), PLNE (Module 1), PLM (Module 2)

---

## 1. Objectif du Document & Conventions Globales

Ce document constitue le **contrat technique unique** entre les 7 membres du groupe. Toute modification d'un nom de colonne CSV, d'une unité de mesure ou d'une signature de fonction Python doit être validée par le Membre 1 (Architecte) et répercutée ici avant d'être codée.

### 1.1 Horizon Temporel et Unités Standardisées (Zéro Ambiguïté)

Pour garantir la cohérence entre le niveau tactique (mois), opérationnel (créneau horaire) et logistique (semaine), **tous les modules partagent exactement le même référentiel** :

| Dimension | Convention officielle | Détails mathématiques & Indexation |
| :--- | :--- | :--- |
| **Horizon global** | $1$ mois $= 4$ semaines $= 28$ jours | Semaines $w \in \{1, 2, 3, 4\}$, Jours $j \in \{1, \dots, 28\}$ |
| **Créneaux (M1)** | $3$ créneaux par jour ($84$ créneaux) | $t \in \{0, \dots, 83\}$ : `M` (Matin 08h-14h, $6\text{ h}$), `A` (Après-midi 14h-20h, $6\text{ h}$), `N` (Nuit 20h-08h, $12\text{ h}$) |
| **Correspondance $t \rightarrow (j, w)$** | Formule déterministe unique | Jour : $j(t) = \lfloor t / 3 \rfloor + 1$ ; Semaine : $w(t) = \lfloor t / 21 \rfloor + 1$ ; Type : `["M", "A", "N"][t % 3]` |
| **Devise financière** | Dinar Tunisien (`DT`) | Tous les budgets et coûts sont exprimés en `DT` (flottants) |
| **Temps** | Heures (`h`) | Durées d'équipement (M3), plafonds horaires du personnel et durées de créneaux (M1) |
| **Volume de stockage** | Litres (`L`) ou Unités d'espace (`U`) | Utilisé dans M2 pour la capacité des chambres froides ($C_{\text{froid}}$) |
| **Quantités consommables** | Unités standards (poches / doses) | Poches de sang ($450\text{ mL}$), flacons d'anesthésiques, boîtes d'antibiotiques |
| **Encodage & Format** | UTF-8, séparateur virgule `,`, décimale `.` | Tous les fichiers CSV doivent utiliser le point `.` comme séparateur décimal |

---

## 2. Stack Technique & Arborescence du Dépôt

### 2.1 Outils et Bibliothèques Imposés

* **Langage :** Python `3.10` ou `3.11` (version identique recommandée pour les 7 membres via `venv`).
* **Solveur :** `gurobipy` (licence académique Gurobi requise ; un mode *mock* est prévu pour développer l'IHM sans bloquer).
* **Manipulation & Validation de données :** `pandas`, `numpy`, `openpyxl` (import/export Excel), `pydantic` (ou `dataclasses` pour valider les contrats d'API).
* **Interface Graphique (IHM) :** `streamlit` (multi-pages, rapide à intégrer, upload dynamique natif).
* **Visualisation :** `plotly` (diagramme de Gantt interactif `px.timeline`, courbes d'empilement des stocks, jauges KPI).
* **Qualité & Versioning :** Git / GitHub, `pytest` (tests unitaires), `ruff` ou `black` (formatage uniforme).
* **Rapport PDF :** Overleaf (LaTeX) pour un rendu académique rigoureux des équations mathématiques.

### 2.2 Arborescence Officielle du Projet (Propriété des Fichiers)

Cette structure cloisonne le travail pour **éliminer les conflits Git (`merge conflicts`)** :

```text
hopital-ro-decision-suite/
├── README.md                      # Instructions d'installation & d'exécution (Membre 1)
├── requirements.txt               # Dépendances figées (Membre 1)
├── ARCHITECTURE_SYSTEME_HOPITAL_RO.md # Ce document (Référence équipe)
├── app.py                         # Point d'entrée Streamlit (Membre 5)
├── data/
│   ├── nominal/                   # Jeu de données par défaut - Hôpital Régional (Membre 6)
│   │   ├── parametres_globaux.json
│   │   ├── services.csv
│   │   ├── equipements.csv
│   │   ├── personnel.csv
│   │   ├── blocs_et_gardes.csv
│   │   ├── interventions.csv
│   │   ├── produits_critiques.csv
│   │   ├── compatibilite_sang.csv
│   │   └── consommation_actes.csv
│   └── scenarios/                 # Presets JSON de crises pour comparaisons (Membre 7)
├── core/
│   ├── __init__.py
│   ├── schemas.py                 # Dataclasses d'entrées/sorties partagées (Membre 1)
│   ├── data_loader.py             # Chargement & validation CSV/Excel/JSON (Membre 1)
│   ├── pipeline.py                # Orchestrateur M3 -> M1 -> M2 + boucle alerte (Membre 1)
│   └── kpi_calculator.py          # Calcul unifié des KPIs (Membre 6)
├── models/
│   ├── __init__.py
│   ├── module3_pl.py              # Solveur PL Allocation Ressources (Membre 2)
│   ├── module1_plne.py            # Solveur PLNE Blocs & Gardes (Membre 3)
│   ├── module2_plm.py             # Solveur PLM Stocks Sang & Médicaments (Membre 4)
│   └── mocks.py                   # Résultats simulés pour tester l'IHM hors-ligne (Membre 1)
├── ui/
│   ├── __init__.py
│   ├── page_import.py             # Upload dynamique CSV/Excel & aperçu (Membre 5)
│   ├── page_scenarios.py          # Paramétrage & comparaison multi-scénarios (Membre 5)
│   ├── page_dashboard.py          # Restitution globale & export Excel/PDF (Membre 5)
│   └── components.py              # Widgets réutilisables, alertes IIS (Membre 5)
├── viz/
│   ├── __init__.py
│   ├── gantt_blocs.py             # Diagramme de Gantt interactif blocs & gardes (Membre 6)
│   ├── charts_resources.py        # Allocation budgets, équipements & prix duaux (Membre 6)
│   └── charts_stocks.py           # Évolution stocks, âges, péremptions, ruptures (Membre 6)
├── tests/
│   ├── test_data_loader.py        # Validation schémas (Membre 1)
│   ├── test_models.py             # Tests unitaires M1, M2, M3 (Membres 2, 3, 4)
│   └── test_scenarios_e2e.py      # Tests de bout en bout des 5 scénarios (Membre 7)
└── docs/
    └── rapport_latex/             # Sources Overleaf + photos d'identité (Membre 7)
```

---

## 3. Architecture Globale & Chaîne de Dépendances

### 3.1 Schéma d'Architecture en Cascade (`M3 -> M1 -> M2`)

L'architecture suit le cycle décisionnel réel d'un hôpital : **Tactique (M3) $\rightarrow$ Opérationnel (M1) $\rightarrow$ Logistique (M2)**.

```text
+-------------------------------------------------------------------------+
|                   COUCHE DONNEES (CSV / Excel / JSON)                   |
|   Import dynamique via Streamlit (st.file_uploader) ou jeu par défaut   |
|               Validation stricte par core/data_loader.py                |
+------------------------------------+------------------------------------+
                                     | HospitalData + ScenarioConfig
                                     v
+-------------------------------------------------------------------------+
|                    ORCHESTRATEUR (core/pipeline.py)                     |
|                                                                         |
|  [1] MODULE 3 (PL - Allocation Continue)                                |
|      Entrées : Budgets, Heures IRM/Scanner, Coûts & Demandes services   |
|      Sorties : p*_s (patients), b*_pharma (budget pharma), Prix Duaux   |
|             |                                      |                    |
|             | (Lien 1 : Sélection de floor(p*_chir)| (Lien 2 : Plafond  |
|             |  interventions prioritaires K)       |  B*_pharma)        |
|             v                                      |                    |
|  [2] MODULE 1 (PLNE - Affectation Blocs & Gardes)  |                    |
|      Entrées : Liste K, Personnel, Blocs, Repos    |                    |
|      Sorties : Planning y*_{k,b,t}, x*_{m,b,t}     |                    |
|             |                                      |                    |
|             | (Lien 3 : Calcul demande hebdomadaire|                    |
|             |  exacte D_{p,w} = actes M1 + routine M3)                  |
|             v                                      v                    |
|  [3] MODULE 2 (PLM - Stocks Périssables Sang & Médicaments)             |
|      Entrées : D_{p,w}, B*_pharma, Durées de vie, Compatibilité sang    |
|      Sorties : Commandes q*_{p,w}, Livraisons z*_{p,w}, Pertes L*, R*   |
|             |                                                           |
|             +--- (Lien 4 : Boucle de rétroaction si R*_{p,w} > 0) --->  |
|                  Alerte critique + Option de ré-exécution M1 en         |
|                  reportant les chirurgies non urgentes de la semaine w  |
+------------------------------------+------------------------------------+
                                     | PipelineResult
                                     v
+-------------------------------------------------------------------------+
|          COUCHE VISUALISATION (viz/) & INTERFACE (Streamlit)            |
|  Gantt Interactif | KPIs | Prix Duaux | Comparateur de Scénarios | Export|
+-------------------------------------------------------------------------+
```

### 3.2 Formules Exactes de Couplage (Implémentées dans `core/pipeline.py`)

Pour qu'aucun modélisateur ne réinvente les règles de passage entre modules, le Membre 1 implémente les 4 connecteurs suivants :

1. **Lien 1 (M3 $\rightarrow$ M1) — Génération de la liste des chirurgies $K$ :**
   Le Module 3 retourne le flux continu optimal $p^*_{\text{CHIR}}$ pour le service de chirurgie. L'orchestrateur calcule le nombre entier cible :
   $$N_{\text{chir}} = \min\left( |K_{\text{disponibles}}|, \; \lfloor p^*_{\text{CHIR}} \rfloor \right)$$
   Il sélectionne les $N_{\text{chir}}$ interventions les plus prioritaires (tri décroissant par priorité clinique $r_k$, puis par ordre d'arrivée) dans `interventions.csv` pour former l'ensemble $K$ transmis au Module 1.
2. **Lien 2 (M3 $\rightarrow$ M2) — Transmission de l'enveloppe pharmaceutique :**
   Le budget alloué $B^*_{\text{pharma}}$ issu de M3 devient directement le membre de droite de la contrainte budgétaire de M2.
3. **Lien 3 (M1 + M3 $\rightarrow$ M2) — Calcul de la demande hebdomadaire $D_{p,w}$ :**
   Pour chaque produit $p \in P$ et chaque semaine $w \in \{1, 2, 3, 4\}$ (correspondant à l'ensemble de créneaux $T_w = \{21(w-1), \dots, 21w - 1\}$) :
   $$D_{p,w} = \sum_{k \in K} \sum_{b \in B_{\text{bloc}}} \sum_{t \in T_w} \beta_{p,k} \, y^*_{k,b,t} + \sum_{s \in S} \delta_{p,s} \, \frac{p^*_s}{4}$$
   où $\beta_{p,k}$ est la consommation du produit $p$ pour l'acte chirurgical $k$, et $\delta_{p,s}$ la consommation moyenne hors bloc par patient du service $s$.
4. **Lien 4 (M2 $\rightarrow$ M1 / IHM) — Boucle de rétroaction en cas de rupture :**
   Si $\sum_{p,w} R^*_{p,w} > 0$, le pipeline remonte un objet `FeedbackAlert` listant les semaines et produits en pénurie. Si l'utilisateur active l'option « Ré-optimisation automatique sous contrainte de stock », `pipeline.py` relance M1 en interdisant les chirurgies électives ($r_k < r_{\text{urgent}}$) sur la semaine en rupture, puis relance M2.

---

## 4. Contrats de Données (Schémas des Fichiers d'Entrée)

**Règle absolue du cahier des charges :** aucune donnée métier ne doit être codée en dur dans les fichiers `.py`. Toutes les données proviennent de ces 9 fichiers (uploadables en CSV individuel ou dans un classeur Excel multi-onglets).

### 4.1 `parametres_globaux.json`
```json
{
  "budget_total_mensuel": 850000.0,
  "capacite_chambre_froide": 500.0,
  "horizon_semaines": 4,
  "penalite_substitution_sang": 25.0,
  "penalite_rupture_stock": 5000.0,
  "seuil_priorite_urgence": 8,
  "gurobi_time_limit_sec": 30,
  "gurobi_mip_gap": 0.01
}
```

### 4.2 `services.csv` (Utilisé par M3 et M2)
| Colonne | Type | Description | Exemple |
| :--- | :--- | :--- | :--- |
| `service_id` | `str` (PK) | Identifiant unique | `URG`, `CARD`, `PED`, `CHIR` |
| `nom` | `str` | Nom affiché | `Chirurgie Générale` |
| `cout_patient` | `float` | Coût moyen $c_s$ hors pharma (DT/patient) | `1200.0` |
| `cout_pharma_patient` | `float` | Coût moyen $\gamma_s$ en sang/médicaments (DT/patient) | `250.0` |
| `poids_priorite` | `float` | Poids clinique $w_s$ dans la fonction objectif M3 | `1.5` |
| `demande_min` | `float` | Seuil vital mensuel $D^{\min}_s$ | `40.0` |
| `demande_max` | `float` | Demande mensuelle estimée $D^{\max}_s$ | `120.0` |
| `besoin_IRM_h` | `float` | Heures d'IRM moyennes par patient $a_{\text{IRM}, s}$ | `0.8` |
| `besoin_SCAN_h` | `float` | Heures de Scanner moyennes par patient $a_{\text{SCAN}, s}$ | `1.2` |

### 4.3 `equipements.csv` (Utilisé par M3)
| Colonne | Type | Description | Exemple |
| :--- | :--- | :--- | :--- |
| `equip_id` | `str` (PK) | Doit correspondre aux colonnes `besoin_<ID>_h` | `IRM`, `SCAN` |
| `nom` | `str` | Désignation | `IRM 3 Tesla` |
| `heures_dispo_mois` | `float` | Capacité mensuelle $H_e$ (h) | `320.0` |
| `cout_maintenance_h` | `float` | Coût horaire indicatif (KPI) | `150.0` |

### 4.4 `personnel.csv` (Utilisé par M1)
| Colonne | Type | Description | Exemple |
| :--- | :--- | :--- | :--- |
| `staff_id` | `str` (PK) | Identifiant unique | `MED_01`, `INF_05` |
| `nom` | `str` | Nom affiché sur le Gantt | `Dr. Ben Salem` |
| `role` | `str` | `MEDECIN` ou `INFIRMIER` | `MEDECIN` |
| `specialite` | `str` | `CHIR_GEN`, `CHIR_CARD`, `URG`, `INF_BLOC`, `INF_GARDE` | `CHIR_CARD` |
| `heures_max_mois` | `int` | Plafond légal $H^{\max}_m$ (h) | `160` |
| `cout_creneau` | `float` | Pénibilité / coût unitaire $\alpha_m$ | `120.0` |
| `jours_indispo` | `str` | Liste des jours d'absence séparés par `;` (vide si dispo) | `5;6;19` |

### 4.5 `blocs_et_gardes.csv` (Utilisé par M1)
| Colonne | Type | Description | Exemple |
| :--- | :--- | :--- | :--- |
| `salle_id` | `str` (PK) | Identifiant unique | `BLOC_1`, `GARDE_URG` |
| `nom` | `str` | Libellé Gantt | `Bloc Opératoire 1 (Cardio)` |
| `type_salle` | `str` | `BLOC` ou `GARDE` | `BLOC` |
| `specialite_requise` | `str` | Spécialité compatible (`ALL` ou code exact) | `CHIR_CARD` |
| `min_medecins_garde` | `int` | $G^{\min}_{b}$ (si `GARDE`, sinon `0`) | `1` |
| `min_infirmiers_garde` | `int` | Infirmiers requis de garde (si `GARDE`, sinon `0`) | `2` |

### 4.6 `interventions.csv` (Utilisé par M1 et Lien 1)
| Colonne | Type | Description | Exemple |
| :--- | :--- | :--- | :--- |
| `acte_id` | `str` (PK) | Identifiant unique d'intervention | `ACT_001` |
| `type_acte` | `str` | Libellé clinique | `Pontage coronarien` |
| `specialite_requise` | `str` | Spécialité chirurgicale requise | `CHIR_CARD` |
| `priorite` | `int` | Score $r_k \in [1, 10]$ ($10 =$ urgence vitale) | `9` |
| `nb_infirmiers` | `int` | Nombre d'infirmiers requis $n^{\text{inf}}_k$ | `2` |
| `creneau_min` | `int` | Fenêtre temporelle début (indice $t \in [0, 83]$) | `0` |
| `creneau_max` | `int` | Date limite clinique (indice $t \in [0, 83]$) | `41` |

### 4.7 `produits_critiques.csv` (Utilisé par M2)
| Colonne | Type | Description | Exemple |
| :--- | :--- | :--- | :--- |
| `prod_id` | `str` (PK) | Identifiant unique | `SANG_O_NEG`, `SANG_A_POS`, `ANESTH_PROP` |
| `nom` | `str` | Nom complet | `Poches Sang O-` |
| `categorie` | `str` | `SANG` ou `MEDICAMENT` | `SANG` |
| `duree_vie_semaines` | `int` | $A_p$ (ex. $5$ pour globules rouges, $1$ pour plaquettes, $8$ pour médicaments) | `5` |
| `cout_fixe_livraison` | `float` | $F_p$ (DT par livraison réfrigérée) | `350.0` |
| `cout_unitaire` | `float` | $c^{\text{ach}}_p$ (DT par unité) | `85.0` |
| `cout_stockage` | `float` | $h_p$ (DT/unité/semaine) | `4.0` |
| `penalite_peremption` | `float` | $\pi^{\text{per}}_p$ (DT/unité jetée) | `150.0` |
| `volume_unitaire` | `float` | $v_p$ (unités d'espace chambre froide) | `0.5` |
| `stock_securite` | `float` | $S^{\text{sec}}_p$ (seuil minimum fin de semaine) | `15.0` |
| `stock_initial_age1` | `float` | Stock neuf disponible en début de mois ($w=0$) | `20.0` |

### 4.8 `compatibilite_sang.csv` et `consommation_actes.csv`
* **`compatibilite_sang.csv` :** colonnes `prod_donneur`, `prod_receveur`, `compatible` (`1` si transfusable), `penalite_sub` (`0` si identique, `> 0` si substitution ex. `O-` vers `A+`).
* **`consommation_actes.csv` :** colonnes `acte_id` (ou `type_acte`), `prod_id`, `quantite_par_acte` ($\beta_{p,k}$). Une table similaire optionnelle `consommation_services.csv` (`service_id`, `prod_id`, `quantite_par_patient`) fournit $\delta_{p,s}$.

---

## 5. Référentiel Mathématique & Mappage des Variables

Ce tableau garantit que les noms utilisés dans le code `gurobipy` et dans le rapport LaTeX sont **100 % alignés**.

### 5.1 Module 3 — Allocation des Budgets et Équipements (`PL` pur)

* **Variables (`GRB.CONTINUOUS`, `lb=0.0`) :**
  * $p_s$ $\leftrightarrow$ `p[s]` : patients pris en charge dans le service $s \in S$.
  * $b_s$ $\leftrightarrow$ `b[s]` : budget mensuel alloué au service $s$.
  * $u_{e,s}$ $\leftrightarrow$ `u[e, s]` : heures d'équipement $e \in E$ allouées au service $s$.
  * $b_{\text{pharma}}$ $\leftrightarrow$ `b_pharma` : enveloppe réservée aux consommables critiques (Module 2).
  * $\sigma_s^{\min}$ $\leftrightarrow$ `slack_min[s]` : variable d'écart (slack) de demande minimale vitale, fortement pénalisée ($P_{\text{slack}} = 10^4$) pour éviter un crash `INFEASIBLE` lors d'une panne majeure.
* **Objectif :**
  $$\max Z_3 = \sum_{s \in S} w_s \, p_s - \sum_{s \in S} P_{\text{slack}} \, \sigma_s^{\min}$$
* **Contraintes nommées (obligatoire pour extraire les prix duaux `c.Pi`) :**
  * `ct_budget_global` : $\sum_{s \in S} b_s + b_{\text{pharma}} \le B_{\text{tot}}$
  * `ct_cap_equip[e]` : $\sum_{s \in S} u_{e,s} \le H_e \quad \forall e \in E$
  * `ct_cout_service[s]` : $c_s \, p_s \le b_s \quad \forall s \in S$
  * `ct_equip_service[e,s]` : $a_{e,s} \, p_s \le u_{e,s} \quad \forall e \in E, \forall s \in S$
  * `ct_pharma_min` : $b_{\text{pharma}} \ge \sum_{s \in S} \gamma_s \, p_s$
  * `ct_demande_min[s]` : $p_s + \sigma_s^{\min} \ge D^{\min}_s$ et $p_s \le D^{\max}_s \quad \forall s \in S$

### 5.2 Module 1 — Affectation des Blocs et Gardes (`PLNE` pur)

* **Variables (`GRB.BINARY`) :**
  * $x_{m,b,t}$ $\leftrightarrow$ `x[m, b, t]` : $1$ si le soignant $m \in M$ est affecté à la salle/garde $b \in B$ au créneau $t \in T$.
  * $y_{k,b,t}$ $\leftrightarrow$ `y[k, b, t]` : $1$ si l'intervention $k \in K$ a lieu dans le bloc $b \in B_{\text{bloc}}$ au créneau $t \in T_{\text{jour}}$ (les chirurgies programmées n'ont lieu qu'en créneaux `M` ou `A`).
  * $s^{\text{garde}}_{b,t} \in \mathbb{Z}_+$ (`GRB.INTEGER`) $\leftrightarrow$ `slack_garde[b, t]` : déficit d'effectif de garde (recours à l'intérim d'urgence, fortement pénalisé) pour assurer la faisabilité en scénario de grève.
* **Objectif :**
  $$\max Z_1 = \sum_{k,b,t} 100 \, r_k \, y_{k,b,t} - \sum_{m,b,t} \alpha_{m,t} \, x_{m,b,t} - \sum_{b,t} 5000 \, s^{\text{garde}}_{b,t}$$
* **Contraintes clés :**
  * Unité d'acte et exclusivité de bloc : $\sum_{b,t} y_{k,b,t} \le 1$ et $\sum_k y_{k,b,t} \le 1$.
  * Ubiquité & disponibilité : $\sum_{b \in B} x_{m,b,t} \le q_{m,t}$.
  * Qualification bloc : $\sum_{m \in M_{sp(k)}} x_{m,b,t} \ge y_{k,b,t}$ et $\sum_{m \in M_{\text{inf}}} x_{m,b,t} \ge \sum_k n^{\text{inf}}_k \, y_{k,b,t}$.
  * Permanence des gardes : $\sum_{m \in M_{sp(b)}} x_{m,b,t} + s^{\text{garde}}_{b,t} \ge G^{\min}_{b,t}$.
  * Plafond légal : $\sum_{b,t} d_t \, x_{m,b,t} \le H^{\max}_m$.
  * Repos post-garde de nuit : $\sum_{b \in B_{\text{garde}}} x_{m,b,t} + \sum_{b \in B} x_{m,b,t+1} \le 1 \quad \forall t \in T_{\text{nuit}}$ (si $t+1 \le 83$).

### 5.3 Module 2 — Gestion des Stocks Périssables (`PLM`)

* **Variables mixtes :**
  * $z_{p,w} \in \{0,1\}$ (`GRB.BINARY`) $\leftrightarrow$ `z[p, w]` : déclenchement d'une livraison du produit $p$ en semaine $w$.
  * $q_{p,w} \ge 0$ (`GRB.CONTINUOUS`) $\leftrightarrow$ `q[p, w]` : quantité commandée.
  * $I_{p,a,w} \ge 0$ (`GRB.CONTINUOUS`) $\leftrightarrow$ `I[p, a, w]` : stock d'âge $a \in \{1, \dots, A_p\}$ en fin de semaine $w$.
  * $u_{p, p', a, w} \ge 0$ (`GRB.CONTINUOUS`) $\leftrightarrow$ `u[p, p_dest, a, w]` : quantité du produit $p$ d'âge $a$ consommée pour satisfaire la demande du produit $p'$ (si $p = p'$, consommation directe ; si $p \ne p'$ et compatible sang, substitution pénalisée).
  * $L_{p,w} \ge 0$ (`GRB.CONTINUOUS`) $\leftrightarrow$ `L[p, w]` : quantité périmée en fin de semaine $w$.
  * $R_{p,w} \ge 0$ (`GRB.CONTINUOUS`) $\leftrightarrow$ `R[p, w]` : rupture de stock (approvisionnement externe d'urgence).
  * $s^{\text{bud}} \ge 0$ (`GRB.CONTINUOUS`) $\leftrightarrow$ `slack_budget` : dépassement budgétaire exceptionnel (pénalisé) pour éviter un crash en cas de crise sévère.
* **Objectif :**
  $$\min Z_2 = \sum_{w,p} \left( F_p z_{p,w} + c^{\text{ach}}_p q_{p,w} + h_p \sum_{a=1}^{A_p} I_{p,a,w} + \pi^{\text{per}}_p L_{p,w} + \pi^{\text{rup}}_p R_{p,w} \right) + \sum_{w,p,p',a} \pi^{\text{sub}}_{p,p'} u_{p,p',a,w} + P_{\text{bud}} s^{\text{bud}}$$
* **Contraintes clés :**
  * Flux neuf ($a=1$) : $I_{p,1,w} = q_{p,w} - \sum_{p'} u_{p,p',1,w}$
  * Vieillissement ($a \ge 2$) : $I_{p,a,w} = I_{p,a-1,w-1} - \sum_{p'} u_{p,p',a,w}$
  * Péremption : $L_{p,w} = I_{p,A_p,w}$
  * Satisfaction demande : $\sum_{p \text{ compat. } p'} \sum_{a=1}^{A_p} u_{p,p',a,w} + R_{p',w} = D_{p',w}$
  * Couplage Big-$M$ : $q_{p,w} \le M_p \, z_{p,w}$ avec $M_p = \sum_{w'} D_{p,w'} + S^{\text{sec}}_p$ (borne serrée)
  * Chambre froide : $\sum_{p,a} v_p \, I_{p,a,w} \le C_{\text{froid}}$
  * Stock de sécurité : $\sum_{a=1}^{A_p - 1} I_{p,a,w} \ge S^{\text{sec}}_p$ (si $A_p \ge 2$)
  * Plafond budgétaire (M3) : $\sum_{w,p} (F_p z_{p,w} + c^{\text{ach}}_p q_{p,w}) \le B^*_{\text{pharma}} + s^{\text{bud}}$

---

## 6. Contrats d'API Internes (`core/schemas.py`)

Toutes les fonctions des membres doivent respecter **strictement** ces signatures et structures de données. Le Membre 1 crée `core/schemas.py` dès le **Jour 1**.

### 6.1 Structures de Données Partagées

```python
from dataclasses import dataclass, field
from typing import Dict, List, Optional
import pandas as pd

@dataclass
class ScenarioConfig:
    """Paramètres modifiables depuis l'IHM pour l'analyse de scénarios."""
    nom_scenario: str = "Nominal"
    facteur_budget: float = 1.0              # Ex: 0.85 pour -15% de budget
    facteur_demande_services: Dict[str, float] = field(default_factory=dict)  # Ex: {"URG": 1.4}
    facteur_dispo_equipements: Dict[str, float] = field(default_factory=dict) # Ex: {"IRM": 0.5}
    facteur_cout_livraison: float = 1.0      # Ex: 1.5 pour +50% coûts fixes
    taux_absenteisme_extra: float = 0.0      # Ex: 0.2 pour 20% de personnel absent
    activer_boucle_feedback: bool = False    # Si True, reporte les chirurgies si rupture M2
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
    consommation_services_df: pd.DataFrame

@dataclass
class Module3Result:
    status: str                              # "OPTIMAL", "SUBOPTIMAL", "INFEASIBLE"
    solve_time_sec: float
    objective_value: float
    patients_par_service: Dict[str, float]   # p*_s
    budget_par_service: Dict[str, float]     # b*_s
    budget_pharma: float                     # B*_pharma (transmis à M2)
    heures_equipements_df: pd.DataFrame      # Colonnes: [equip_id, service_id, heures_allouees]
    prix_duaux: Dict[str, float]             # Ex: {"budget_global": 0.0012, "IRM": 1.85}
    slacks_demande_min: Dict[str, float]
    iis_constraints: List[str] = field(default_factory=list)

@dataclass
class Module1Result:
    status: str
    solve_time_sec: float
    mip_gap: float
    objective_value: float
    planning_blocs_df: pd.DataFrame          # Colonnes: [acte_id, type_acte, bloc_id, creneau_t, jour, semaine, debut_dt, fin_dt, chirurgien, priorite]
    planning_staff_df: pd.DataFrame          # Colonnes: [staff_id, nom, role, salle_id, creneau_t, jour, semaine, duree_h]
    interventions_non_planifiees: List[str]
    heures_par_staff: Dict[str, float]
    slacks_gardes_total: int

@dataclass
class Module2Result:
    status: str
    solve_time_sec: float
    mip_gap: float
    cout_total: float
    decomposition_couts: Dict[str, float]    # {"fixes": ..., "achats": ..., "stockage": ..., "peremption": ..., "rupture": ..., "substitution": ...}
    commandes_df: pd.DataFrame               # Colonnes: [prod_id, semaine, commande_declenchee, quantite_commandee]
    stocks_df: pd.DataFrame                  # Colonnes: [prod_id, semaine, age, stock_fin, perime, rupture, demande]
    substitutions_df: pd.DataFrame           # Colonnes: [semaine, prod_donneur, prod_receveur, quantite]
    alertes_rupture: List[str]               # Liste lisible des ruptures critiques détectées

@dataclass
class PipelineResult:
    scenario: ScenarioConfig
    m3: Module3Result
    m1: Module1Result
    m2: Module2Result
    kpis: Dict[str, float]                   # Calculés par core/kpi_calculator.py
    feedback_triggered: bool = False
    logs: List[str] = field(default_factory=list)
```

### 6.2 Signatures Exactes des Fonctions de Chaque Module

* **Membre 2 (`models/module3_pl.py`) :**
  ```python
  def solve_module3_pl(data: HospitalData, config: ScenarioConfig) -> Module3Result: ...
  ```
* **Membre 3 (`models/module1_plne.py`) :**
  ```python
  def solve_module1_plne(
      data: HospitalData,
      config: ScenarioConfig,
      interventions_cibles_df: pd.DataFrame,
      semaines_bloquees_electif: Optional[List[int]] = None
  ) -> Module1Result: ...
  ```
* **Membre 4 (`models/module2_plm.py`) :**
  ```python
  def solve_module2_plm(
      data: HospitalData,
      config: ScenarioConfig,
      demande_hebdo_df: pd.DataFrame,  # Colonnes: [prod_id, semaine, demande]
      budget_pharma_max: float
  ) -> Module2Result: ...
  ```
* **Membre 1 (`core/pipeline.py`) :**
  ```python
  def run_full_pipeline(data: HospitalData, config: ScenarioConfig, use_mock: bool = False) -> PipelineResult: ...
  ```
* **Membre 6 (`viz/` & `core/kpi_calculator.py`) :**
  ```python
  def compute_all_kpis(data: HospitalData, m3: Module3Result, m1: Module1Result, m2: Module2Result) -> Dict[str, float]: ...
  def plot_gantt_blocs(planning_blocs_df: pd.DataFrame) -> go.Figure: ...
  def plot_gantt_personnel(planning_staff_df: pd.DataFrame) -> go.Figure: ...
  def plot_allocation_resources(m3: Module3Result, data: HospitalData) -> go.Figure: ...
  def plot_stocks_evolution(m2: Module2Result, prod_id: str) -> go.Figure: ...
  ```

---

## 7. Répartition Détaillée des Rôles (7 Étudiants)

Chaque membre est **propriétaire exclusif** de ses fichiers afin de travailler en parallèle dès le Jour 1.

### Membre 1 — Chef de Projet, Architecte & Intégrateur Pipeline
* **Fichiers exclusifs :** `core/schemas.py`, `core/data_loader.py`, `core/pipeline.py`, `models/mocks.py`, `requirements.txt`, `README.md`.
* **Missions détaillées :**
  1. Initialiser le dépôt Git, la structure des dossiers, l'environnement virtuel et les règles de protection de branche.
  2. Coder `core/schemas.py` et `models/mocks.py` dès le Jour 1 pour débloquer immédiatement les Membres 5 (IHM) et 6 (DataViz).
  3. Implémenter `core/data_loader.py` avec validation stricte (vérification des colonnes manquantes, valeurs négatives, cohérence des clés étrangères entre CSV, support de l'import Excel multi-onglets).
  4. Implémenter les 4 liens d'interconnexion dans `core/pipeline.py` (conversion `p*_chir` $\rightarrow$ liste `K`, calcul de $D_{p,w}$, boucle de rétroaction M2 $\rightarrow$ M1).
  5. Effectuer les revues de code (*Pull Requests*) et garantir qu'une commande unique `streamlit run app.py` fonctionne sur machine vierge.
* **Critère de validation :** Le pipeline complet tourne de bout en bout sans erreur en mode `mock` au Jour 3, et avec les 3 vrais solveurs Gurobi au Jour 7.

### Membre 2 — Modélisateur & Développeur Module 3 (PL Continu)
* **Fichiers exclusifs :** `models/module3_pl.py`, `tests/test_m3.py`, section « Modèle M3 (PL) » du rapport.
* **Missions détaillées :**
  1. Implémenter le modèle PL pur sous `gurobipy` (strictement aucune variable entière ou binaire).
  2. Appliquer les modificateurs du `ScenarioConfig` (`facteur_budget`, `facteur_demande_services`, `facteur_dispo_equipements`).
  3. Extraire automatiquement les **prix duaux (`constraint.Pi`)** pour le budget global et chaque équipement lourd (IRM, Scanner) ainsi que l'analyse de sensibilité (`SARHSLow`, `SARHSUp`) pour enrichir le rapport.
  4. Gérer proprement les cas limites (variables d'écart sur $D^{\min}_s$ + `computeIIS()` si infaisable).
  5. Rédiger la formulation mathématique complète de M3 en LaTeX.
* **Critère de validation :** Temps de résolution $< 0.5\text{ s}$, statut `OPTIMAL`, prix duaux cohérents vérifiés manuellement sur un cas test de 2 services.

### Membre 3 — Modélisateur & Développeur Module 1 (PLNE Pur)
* **Fichiers exclusifs :** `models/module1_plne.py`, `tests/test_m1.py`, section « Modèle M1 (PLNE) » du rapport.
* **Missions détaillées :**
  1. Implémenter le modèle PLNE sous `gurobipy` (affectation blocs opératoires + permanence des gardes + repos post-garde de nuit).
  2. Gérer les disponibilités individuelles (`jours_indispo` + `taux_absenteisme_extra` reproductible via `seed=42`).
  3. Implémenter le paramètre `semaines_bloquees_electif` pour supporter la boucle de rétroaction venant du Module 2.
  4. Configurer les paramètres Gurobi (`TimeLimit`, `MIPGap`) et convertir les créneaux $t \in [0, 83]$ en timestamps réels (`debut_dt`, `fin_dt` à partir d'une date de référence, ex. `2026-12-01 08:00`) prêts pour le Gantt Plotly du Membre 6.
  5. Rédiger la formulation mathématique complète de M1 en LaTeX.
* **Critère de validation :** Aucun chevauchement de médecin, aucune garde suivie d'un shift le lendemain matin, résolution $< 15\text{ s}$ à moins de $1\%$ de gap sur le jeu nominal.

### Membre 4 — Modélisateur & Développeur Module 2 (PLM)
* **Fichiers exclusifs :** `models/module2_plm.py`, `tests/test_m2.py`, section « Modèle M2 (PLM) » du rapport.
* **Missions détaillées :**
  1. Implémenter le modèle PLM multi-périodes avec vieillissement des stocks par tranches d'âge ($a = 1 \dots A_p$), coûts fixes de livraison ($z_{p,w} \in \{0,1\}$) et contrainte Big-$M$ serrée.
  2. Intégrer la **matrice de compatibilité des groupes sanguins** (`compatibilite_sang.csv`) pour autoriser la substitution pénalisée (`O-` donneur universel).
  3. Appliquer `facteur_cout_livraison` et la contrainte budgétaire `budget_pharma_max` venant de M3.
  4. Générer les alertes textuelles précises (`alertes_rupture`) indiquant le produit, la semaine et la quantité manquante pour déclencher le Lien 4.
  5. Rédiger la formulation mathématique complète de M2 en LaTeX.
* **Critère de validation :** Conservation exacte de la masse entre semaines ($I_{t} = I_{t-1} + q - u - L$), détection vérifiée de la péremption et de la substitution sanguine.

### Membre 5 — Développeur Interface Graphique (IHM Streamlit) & UX
* **Fichiers exclusifs :** `app.py`, `ui/page_import.py`, `ui/page_scenarios.py`, `ui/page_dashboard.py`, `ui/components.py`.
* **Missions détaillées :**
  1. Concevoir une interface multipages moderne et épurée (sidebar de navigation, en-tête avec métriques clés, thème hospitalier bleu/blanc).
  2. Page **Import & Données** : chargement dynamique de fichiers CSV ou d'un fichier Excel multi-onglets (`st.file_uploader`), prévisualisation éditable (`st.data_editor`), affichage clair des erreurs de validation.
  3. Page **Optimisation & Tableau de Bord** : exécution du pipeline avec barre de progression (`st.spinner`), onglets Vue Globale / M3 Ressources / M1 Blocs & Gardes / M2 Stocks, affichage des alertes de rétroaction.
  4. Page **Comparateur de Scénarios** : sliders intuitifs (budget, afflux urgences, panne IRM, coûts livraison), sauvegarde en `st.session_state` pour comparer 2 à 4 scénarios côte à côte.
  5. **Export des résultats** : bouton de téléchargement d'un classeur Excel complet (planning blocs, planning personnel, commandes, KPIs) via `st.download_button`.
* **Critère de validation :** L'application ne crashe jamais (tous les appels encapsulés dans `try/except`), zéro donnée en dur, utilisable par un non-informaticien en 3 clics.

### Membre 6 — Responsable DataViz, KPIs & Jeux de Données Réalistes
* **Fichiers exclusifs :** `data/nominal/*`, `core/kpi_calculator.py`, `viz/gantt_blocs.py`, `viz/charts_resources.py`, `viz/charts_stocks.py`.
* **Missions détaillées :**
  1. Créer dès les Jours 1–2 un **jeu de données réaliste d'un hôpital régional tunisien** (4 services, 2 équipements lourds, 18–25 soignants, 4 blocs + 2 postes de garde, 45–60 interventions chirurgicales, 8 produits critiques dont 4 groupes sanguins + plaquettes + 3 médicaments). Vérifier que l'instance nominale est faisable et équilibrée.
  2. Implémenter `core/kpi_calculator.py` avec les formules officielles de la section 8.
  3. Développer le **Diagramme de Gantt interactif** (`px.timeline`) avec filtres par semaine/bloc, code couleur par spécialité et info-bulles riches (acte, chirurgien, priorité).
  4. Développer les graphiques M3 (barres groupées budget/heures + graphique en barres horizontales des **prix duaux**) et M2 (aires empilées par âge du stock, marqueurs de livraison, barres de péremption/rupture).
* **Critère de validation :** Tous les graphiques sont lisibles, exportables en haute résolution pour le rapport PDF, et n'affichent aucune erreur si un DataFrame est vide.

### Membre 7 — Responsable Scénarios, Assurance Qualité (QA) & Coordinateur Rapport PDF
* **Fichiers exclusifs :** `data/scenarios/*`, `tests/test_scenarios_e2e.py`, `docs/rapport_latex/*`.
* **Missions détaillées :**
  1. Définir et calibrer les **5 scénarios officiels** (JSON) et rédiger les tests de bout en bout (`pytest`) vérifiant la cohérence de la chaîne sur chaque scénario.
  2. Centraliser les résultats numériques de tous les scénarios et mener l'analyse critique managériale (compromis coût/qualité, impact en cascade d'une panne IRM, pertinence de la boucle de rétroaction).
  3. Piloter le rapport PDF (Overleaf/LaTeX) conforme aux 6 rubriques imposées par le cahier des charges, **incluant la page de présentation avec les photos d'identité et noms complets des 7 membres**.
  4. Rédiger la section « Limites et perspectives » (ex. incertitude stochastique des urgences, modélisation par programmation stochastique à deux étages).
  5. Préparer l'archive finale `.zip` (ou le dépôt Git tagué `v1.0-final`) et tester la reproductibilité complète sur un ordinateur tiers avant le 12 décembre.
* **Critère de validation :** Rapport PDF relu, sans faute, toutes équations compilées proprement, reproductibilité 100 % confirmée.

---

## 8. KPIs Officiels & Scénarios de Simulation

### 8.1 Formules Officielles des KPIs (`core/kpi_calculator.py`)

Utiliser ces formules exactes dans le code et le rapport :

1. **Taux d'occupation des blocs opératoires (%) :**
   $$\text{KPI}_{\text{blocs}} = 100 \times \frac{\sum_{k,b,t} y^*_{k,b,t}}{|B_{\text{bloc}}| \times |T_{\text{jour}}|}$$
2. **Taux de satisfaction de la demande chirurgicale (%) :**
   $$\text{KPI}_{\text{chir}} = 100 \times \frac{\sum_{k,b,t} y^*_{k,b,t}}{|K|}$$
3. **Taux d'utilisation de l'équipement lourd $e$ (%) :**
   $$\text{KPI}_{\text{equip}, e} = 100 \times \frac{\sum_{s \in S} u^*_{e,s}}{H_e}$$
4. **Taux de perte par péremption (%) :**
   $$\text{KPI}_{\text{peremp}} = 100 \times \frac{\sum_{p,w} L^*_{p,w}}{\sum_{p,w} q^*_{p,w} + \sum_p I^{\text{init}}_p}$$
5. **Taux de satisfaction logistique (sans rupture) (%) :**
   $$\text{KPI}_{\text{stock}} = 100 \times \left(1 - \frac{\sum_{p,w} R^*_{p,w}}{\sum_{p,w} D_{p,w}}\right)$$
6. **Indice d'équité de charge du personnel (Écart-type en heures) :**
   $$\text{KPI}_{\text{equite}} = \sigma\left( \left\{ \sum_{b,t} d_t \, x^*_{m,b,t} \right\}_{m \in M} \right)$$

### 8.2 Les 5 Scénarios de Référence à Comparer

| # | Nom du scénario | Modifications appliquées (`ScenarioConfig`) | Effet en cascade attendu à analyser |
| :--- | :--- | :--- | :--- |
| **S1** | **Nominal** | Tous facteurs à `1.0` | Point de référence équilibré (0 rupture, fort taux d'occupation). |
| **S2** | **Afflux Épidémique / Accident Majeur** | `URG: +40%`, `CHIR: +25%` | Saturation IRM/Scanner en M3, arbitrage des priorités $r_k$ en M1, activation de la substitution sanguine `O-` en M2. |
| **S3** | **Panne d'IRM (2 semaines)** | `IRM: 0.5` ($-50\%$ de capacité) | Baisse du flux Cardiologie/Chirurgie en M3 $\rightarrow$ baisse du taux d'occupation des blocs M1 $\rightarrow$ risque de péremption accru en M2 (sur-stock initial). |
| **S4** | **Tension Budgétaire & Logistique** | `facteur_budget: 0.85`, `facteur_cout_livraison: 1.5` | Baisse de $B^*_{\text{pharma}}$ $\rightarrow$ M2 espace les livraisons (moins de coûts fixes) mais augmente le risque de péremption et de saturation chambre froide. |
| **S5** | **Grève / Absentéisme Personnel** | `taux_absenteisme_extra: 0.25` | Tensions sévères sur les gardes en M1 (recours aux variables d'écart/intérim), report des chirurgies électives non prioritaires. |

---

## 9. Règles d'Ingénierie pour Zéro Incohérence

### 9.1 Workflow Git Strict
* `main` : toujours stable et démontrable (seul le Membre 1 fusionne dedans après test).
* `dev` : branche d'intégration continue.
* Branches personnelles : `feat/m3-pl`, `feat/m1-plne`, `feat/m2-plm`, `feat/ui-streamlit`, `feat/viz-data`, `feat/scenarios-qa`.
* **Règle d'or :** Avant tout `git push`, exécuter `pytest` en local. Ne jamais committer de fichiers temporaires (`__pycache__/`, `.DS_Store`, `gurobi.log`, `.venv/` $\rightarrow$ à mettre dans `.gitignore`).

### 9.2 Garde-fous Anti-Incohérences
1. **Gel des contrats au Jour 2 :** Passé le 30 novembre à 20h, les noms de colonnes CSV et les champs de `core/schemas.py` sont gelés. Toute évolution requiert un accord explicite sur le groupe de discussion.
2. **Mode Mock activable :** L'IHM possède une case « Mode Simulation Rapide (Mock) » en développement pour que les Membres 5 et 6 puissent tester le design sans attendre les solveurs Gurobi.
3. **Déterminisme :** Tout tirage aléatoire (ex. absentéisme du scénario S5) doit utiliser un générateur fixé (`np.random.default_rng(42)`) pour que les chiffres des captures d'écran et du rapport soient 100 % reproductibles.
4. **Synchronisation courte quotidienne (10 min à 21h) :** Chaque membre répond à 3 questions : *Qu'ai-je terminé ? Qu'est-ce qui me bloque ? Ai-je besoin de modifier une interface ?*

---

## 10. Planning d'Exécution (29 Nov. $\rightarrow$ 12 Déc. 2026)

| Période | Jalons critiques (*Milestones*) | Responsables prioritaires |
| :--- | :--- | :--- |
| **Jours 1–2** (29–30 Nov.) | Création dépôt Git, gel de `schemas.py` & `mocks.py`, génération du jeu de données `data/nominal/`, validation papier des équations. | M1, M6 + Validation collective |
| **Jours 3–5** (1–3 Déc.) | Codage autonome & tests unitaires des 3 solveurs Gurobi (M3, M1, M2) ; maquette fonctionnelle Streamlit (sur mocks) ; premiers graphiques Plotly. | M2, M3, M4, M5, M6 |
| **Jour 6** (4 Déc.) | **Point d'intégration #1 :** Branchement des 3 vrais solveurs dans `core/pipeline.py` sur le jeu nominal. | M1 + M2, M3, M4 |
| **Jours 7–8** (5–6 Déc.) | Branchement complet Pipeline $\leftrightarrow$ Streamlit $\leftrightarrow$ Plotly ; implémentation import Excel/CSV dynamique et boucle de rétroaction M2 $\rightarrow$ M1. | M1, M5, M6 |
| **Jours 9–10** (7–8 Déc.) | Exécution et calibration des 5 scénarios (S1 à S5), export des tableaux et graphiques haute définition, début de rédaction intensive du rapport LaTeX. | M7 + tous pour leurs sections |
| **Jour 11** (9–10 Déc.) | Finalisation du rapport PDF (vérification photos d'identité des 7 membres, équations, captures IHM, limites/perspectives). | M7 + relecture collective |
| **Jour 12** (11 Déc.) | **Gel du code (`v1.0-rc`) :** Test complet d'installation et d'exécution sur une machine vierge depuis `README.md`. Correction des derniers bugs mineurs. | M1, M7 |
| **Jour 13** (12 Déc.) | Génération de l'archive finale (code + data + README + rapport PDF) et **envoi unique par le groupe avant 20h00** (marge de sécurité avant 23h59). | M1, M7 |

---

## 11. Checklist Finale de Conformité (Avant Soumission)

- [ ] Les trois classes (**PL**, **PLNE**, **PLM**) sont strictement présentes et exactes mathématiquement.
- [ ] Les modules sont réellement interconnectés (`M3 -> M1 -> M2` + boucle d'alerte).
- [ ] Zéro donnée codée en dur : l'import dynamique CSV/Excel fonctionne dans l'IHM.
- [ ] Le Diagramme de Gantt interactif et tous les KPIs s'affichent sans erreur.
- [ ] L'analyse comparative des 5 scénarios fonctionne dans l'IHM et est commentée dans le rapport.
- [ ] Le rapport PDF contient les **prénoms, noms et photos d'identité des 7 étudiants**.
- [ ] Le `README.md` permet de reproduire tous les résultats en moins de 5 minutes.