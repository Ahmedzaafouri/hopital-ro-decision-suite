<div align="center">

# 🏥 Hôpital RO · Suite d'aide à la décision pour un Centre de Santé Régional

**Trois modèles d'optimisation chaînés (PL → PLNE → PLM) et une interface web pour les piloter**

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Gurobi](https://img.shields.io/badge/Gurobi-gurobipy-EE3524)
![HiGHS](https://img.shields.io/badge/HiGHS-repli%20automatique-2E7D32)
![Streamlit](https://img.shields.io/badge/Streamlit-IHM-FF4B4B?logo=streamlit&logoColor=white)
![Plotly](https://img.shields.io/badge/Plotly-Gantt%20%26%20KPIs-3F4F75?logo=plotly&logoColor=white)
![Tests](https://img.shields.io/badge/tests-pytest%20%E2%9C%93-0A9EDC?logo=pytest&logoColor=white)

*Projet de Recherche Opérationnelle RT3, sujet « Gestion d'un Centre de Santé Régional »*

<img src="docs/images/demo.gif" alt="Démonstration : chargement des données, calcul des 5 scénarios, tableau de bord, Gantt des blocs et stocks" width="900">

</div>

---

## Sommaire

1. [Le problème](#1-le-problème)
2. [Architecture : trois modèles qui se parlent](#2-architecture--trois-modèles-qui-se-parlent)
3. [Les modèles mathématiques](#3-les-modèles-mathématiques)
4. [L'interface web, page par page](#4-linterface-web-page-par-page)
5. [Résultats des 5 scénarios](#5-résultats-des-5-scénarios)
6. [Installation](#6-installation)
7. [Utilisation](#7-utilisation)
8. [Solveur : Gurobi, et HiGHS en repli](#8-solveur--gurobi-et-highs-en-repli)
9. [Tests](#9-tests)
10. [Structure du dépôt](#10-structure-du-dépôt)
11. [Intégration des branches : ce qui a été corrigé et ajouté](#11-intégration-des-branches--ce-qui-a-été-corrigé-et-ajouté)
12. [Limites et pistes](#12-limites-et-pistes)

---

## 1. Le problème

Un centre de santé régional doit prendre, chaque mois, trois familles de décisions qui dépendent les unes des autres :

| Décision | Question posée | Classe | Module |
| :-- | :-- | :-- | :-- |
| **Ressources** | Comment répartir le budget de soins et les heures d'**IRM** et de **Scanner** entre Urgences, Cardiologie, Pédiatrie et Chirurgie pour **traiter le plus de patients** ? | **PL** (continu) | `models/module3_pl.py` |
| **Personnel** | Quel médecin, quel infirmier, dans quel **bloc opératoire** ou quelle **garde**, à quel créneau, en respectant **spécialités**, **heures maximales** et **repos après une nuit** ? | **PLNE** (binaire) | `models/module1_plne.py` |
| **Logistique** | Quand **commander** les poches de sang et les médicaments critiques sur 4 semaines, sachant qu'une livraison a un **coût fixe** et que les produits **périment** ? | **PLM** (mixte) | `models/module2_plm.py` |

Le tout est visualisé dans un tableau de bord : **diagramme de Gantt des blocs**, **taux d'occupation**, stocks par âge, prix duaux et comparaison de scénarios.

**Référentiel commun :** 1 mois = 4 semaines = 28 jours = **84 créneaux** (Matin 8h-14h, Après-midi 14h-20h, Nuit 20h-8h). Les montants sont en dinars tunisiens (DT).

---

## 2. Architecture : trois modèles qui se parlent

La sortie de chaque module devient l'entrée du suivant. C'est ce qui distingue ce projet de trois exercices séparés : une panne d'IRM en M3 se répercute jusqu'aux commandes de sang en M2.

```mermaid
flowchart LR
    D[("📂 Données<br/>CSV · Excel · JSON")] --> M3
    S[["⚙️ Scénario<br/>ScenarioConfig"]] --> M3
    M3["<b>M3 · PL</b><br/>Budgets & IRM/Scanner<br/>max patients pondérés"]
    M1["<b>M1 · PLNE</b><br/>Blocs opératoires & gardes<br/>médecins / infirmiers"]
    M2["<b>M2 · PLM</b><br/>Stocks sang & médicaments<br/>coûts fixes, péremption"]
    K["📊 <b>KPIs & tableau de bord</b><br/>Gantt · stocks · comparaison"]
    M3 -- "Lien 1 : N_chir = ⌊p*_CHIR⌋<br/>interventions prioritaires" --> M1
    M3 -- "Lien 2 : B*_pharma<br/>plafond budgétaire" --> M2
    M1 -- "Lien 3 : demande D(p,w)<br/>actes planifiés + patients" --> M2
    M2 -. "Lien 4 : rupture ⇒ reporter<br/>les électifs (rétroaction)" .-> M1
    M2 --> K
    M1 --> K
    M3 --> K
```

| Lien | Formule (implémentée dans `core/pipeline.py`) | Sens métier |
| :-- | :-- | :-- |
| **1** | $N_{chir} = \min(\lvert K\rvert, \lfloor p^*_{CHIR} \rfloor)$ : les $N_{chir}$ interventions de plus forte priorité sont transmises à M1 | Le nombre de patients chirurgicaux financés par M3 fixe la charge opératoire |
| **2** | $B^*_{pharma}$ (variable de M3) devient le plafond de dépenses de M2 | L'enveloppe pharmaceutique est arbitrée avec les soins |
| **3** | $D_{p,w} = \sum_k \beta_{p,k}\, y^*_{k,w} + \sum_s \delta_{p,s}\, p^*_s / 4$ | Les actes planifiés consomment du sang, les patients des médicaments |
| **4** | Si $R^*_{p,w} > 0$ pour un produit chirurgical, les électifs ($r_k < 8$) sont interdits en semaine $w$, puis M1 et M2 sont relancés | Boucle de rétroaction : on ne programme pas une chirurgie sans sang |

Le contrat complet (schémas CSV, signatures, KPIs, rôles de l'équipe) est dans **[ARCHITECTURE_SYSTEME_HOPITAL_RO.md](ARCHITECTURE_SYSTEME_HOPITAL_RO.md)**.

---

## 3. Les modèles mathématiques

Les formulations complètes, avec les mêmes noms de variables que le code, sont affichées dans la page **📘 Modèles mathématiques** de l'application et dans le rapport LaTeX (`docs/rapport_latex/`). Voici l'essentiel.

### Module 3 · Allocation des ressources (PL)

$$\max Z_3=\sum_{s} w_s\,p_s \;-\; P_{slack}\sum_{s}\sigma^{min}_s \;-\; \varepsilon\Big(\sum_s b_s + b_{pharma}\Big)$$

sous : budget global $\sum_s b_s + b_{pharma} \le B_{tot}\, f_{budget}$ · capacité équipement $\sum_s u_{e,s} \le H_e\, f_e$ · coût $c_s p_s \le b_s$ · besoin d'imagerie $a_{e,s} p_s \le u_{e,s}$ · enveloppe pharma $b_{pharma} \ge \sum_s \gamma_s p_s$ · demande vitale $p_s + \sigma^{min}_s \ge D^{min}_s f_s$ · plafond $p_s \le D^{max}_s f_s$.

- Les **écarts** $\sigma^{min}_s$ (pénalisés à $10^4$) rendent le modèle toujours réalisable : en cas de crise, le tableau de bord affiche *combien* de patients vitaux ne sont pas couverts au lieu d'un simple « infaisable ».
- Les **prix duaux** de `ct_budget_global` et `ct_cap_equip` disent ce que rapporterait 1 DT ou 1 heure d'IRM supplémentaire. Ils sont affichés et commentés automatiquement.
- Le terme $\varepsilon = 10^{-6}$ départage les optimums dégénérés. Sans lui, le budget inutilisé pouvait partir arbitrairement dans $b_{pharma}$ et fausser M2.

### Module 1 · Blocs opératoires et gardes (PLNE)

Binaires $x_{m,b,t}$ (soignant $m$ en salle $b$ au créneau $t$) et $y_{k,b,t}$ (intervention $k$ en bloc $b$), entiers $s^{garde}_{b,t}$ (intérim) :

$$\max Z_1=\sum_{k,b,t}100\,r_k\,y_{k,b,t}-\sum_{m,b,t}\alpha_m\,x_{m,b,t}-5000\sum_{b,t}s^{garde}_{b,t}$$

Contraintes : chaque intervention au plus une fois, une intervention par bloc et par créneau, **chirurgien de la bonne spécialité** et **infirmiers de bloc** présents, **permanence 24h/24** des gardes (sinon intérim), **disponibilités**, **heures maximales** proratisées par l'absentéisme, **pas de créneau juste après une garde de nuit**.

### Module 2 · Stocks périssables (PLM)

Binaires $z_{p,w}$ (livraison déclenchée), continues $q_{p,w}$ (quantité), $I_{p,a,w}$ (stock **par âge**), $L$ (périmé), $R$ (rupture), $u$ (consommation et **substitution sanguine**, ex. O- donneur universel) :

$$\min Z_2=\sum_{w,p}\big(F_p z_{p,w}+c_p q_{p,w}+h_p\textstyle\sum_a I_{p,a,w}+\pi^{per}_p L_{p,w}+\pi^{rup}_p R_{p,w}\big)+\pi^{sub}u+P_{bud}\,s^{bud}$$

Contraintes : vieillissement $I_{p,a,w}=I_{p,a-1,w-1}-\text{conso}$, péremption à l'âge $A_p$, satisfaction de la demande (ou rupture), **big-M resserré** $q_{p,w}\le M_p z_{p,w}$, **chambre froide**, **stock de sécurité**, plafond budgétaire $B^*_{pharma}$ venu de M3.

---

## 4. L'interface web, page par page

Lancement : `streamlit run app.py`, puis <http://localhost:8501>. Toute la navigation est dans la barre latérale.

### 🏠 Accueil
Présentation des trois modules, schéma de la chaîne et bouton **« 🚀 Lancer la démo »** : il charge le jeu nominal et calcule le scénario S1 en un clic.

<img src="docs/images/01_accueil.png" alt="Page d'accueil" width="900">

### 📂 Données
Chargement du **jeu nominal** ou **import** de vos propres CSV ou d'un classeur Excel. Les données sont **validées** (colonnes, types, clés dupliquées, valeurs négatives, références croisées), avec des messages en français. Chaque table est **modifiable dans la page**, et le tout s'exporte en un classeur Excel.

<img src="docs/images/02_donnees.png" alt="Page Données" width="900">

### ⚙️ Scénarios
Les **5 scénarios officiels** se calculent en un clic. Un **scénario personnalisé** se règle avec des curseurs (budget, demande par service, disponibilité IRM/Scanner, coût de livraison, absentéisme, rétroaction, limite de temps, gap MIP). Les curseurs sont générés depuis les données chargées.

<img src="docs/images/03_scenarios.png" alt="Page Scénarios" width="900">

### 📊 Tableau de bord, vue globale
Les KPIs officiels, avec leur **écart au scénario de référence**, les alertes (rupture, demande vitale non couverte, intérim), puis la **chaîne d'optimisation** : statut, temps, gap et solveur de chaque module, valeurs transmises par les liens 1, 2 et 3.

<img src="docs/images/04_vue_globale.png" alt="Vue globale du tableau de bord" width="900">

### 💰 M3 · Ressources (PL)
Patients pris en charge par service face aux seuils $D^{min}$ et $D^{max}$, heures IRM et Scanner empilées sous la capacité, répartition du budget, **prix duaux** commentés et analyse de sensibilité.

<img src="docs/images/05_m3_ressources.png" alt="Onglet Module 3" width="900">

### 🗓️ M1 · Blocs et gardes (PLNE) : Gantt et occupation
**Diagramme de Gantt** des blocs opératoires (couleur = spécialité, infobulle : chirurgien, priorité, horaires), **carte du taux d'occupation** par bloc et par jour, Gantt du personnel et charge horaire de chaque soignant face à son plafond légal.

<img src="docs/images/06_m1_gantt.png" alt="Gantt des blocs opératoires et taux d'occupation" width="900">

### 🩸 M2 · Stocks (PLM)
Évolution du stock **par âge** d'un produit, avec la demande, les livraisons, les périmés et les ruptures (sous l'axe). Décomposition des coûts, carte de la demande hebdomadaire $D_{p,w}$ (lien 3), commandes et substitutions sanguines. Ci-dessous, S4 : la rupture de plaquettes déclenche la boucle de rétroaction.

<img src="docs/images/08_m2_stocks.png" alt="Onglet Module 2 : stocks" width="900">

### ⚖️ Comparateur
Un panneau par KPI, une couleur par scénario. Chaque panneau a sa propre échelle, sans double axe. Les **phrases d'analyse** (amélioré / dégradé par rapport à S1) sont générées automatiquement. Le tableau complet s'exporte en CSV.

<img src="docs/images/07_comparateur.png" alt="Comparateur de scénarios" width="900">

### 📘 Modèles mathématiques
Les formulations des trois modules, les quatre liens et les formules des KPIs, en LaTeX.

<img src="docs/images/09_modeles.png" alt="Page Modèles mathématiques" width="900">

> **Mode simulation rapide (mock).** Un interrupteur de la barre latérale remplace les solveurs par des heuristiques gloutonnes (quelques secondes, sans licence). Il sert à présenter l'interface sur une machine sans solveur. Les résultats du rapport sont toujours calculés avec les vrais solveurs.

---

## 5. Résultats des 5 scénarios

Jeu nominal : 4 services, 25 soignants, 4 blocs et 2 postes de garde, 60 interventions candidates, 8 produits critiques, budget de 850 000 DT. Calcul avec les vrais solveurs (limite de 30 s par module), via `python run_scenarios.py`.

| Indicateur | S1 Nominal | S2 Afflux | S3 Panne IRM | S4 Tension budg. | S5 Grève |
| :-- | --: | --: | --: | --: | --: |
| **Patients pris en charge** (M3) | 1 402.5 | **1 486.5** | **862.0** | 1 225.6 | 1 402.5 |
| Demande vitale non couverte (patients) | 0 | 0 | **78** (CARD) | 0 | 0 |
| Budget consommé (%) | 95.0 | 100.0 | 57.5 | 100.0 | 95.0 |
| Utilisation IRM / Scanner (%) | 100 / 60.9 | 98.9 / 67.8 | 100 / 36.9 | 90.7 / 56.1 | 100 / 60.9 |
| Ressource saturée (prix dual M3) | IRM : 15 /h | budget : 0.0025 /DT | **IRM : 20 003 /h** | budget : 0.0025 /DT | IRM : 15 /h |
| Interventions transmises (lien 1) → planifiées | 40 → 40 | 50 → 50 | 40 → 40 | 40 → 40 | 40 → 40 |
| **Occupation des blocs** (%) | 17.9 | **22.3** | 17.9 | 17.9 | 17.9 |
| Satisfaction chirurgicale (%) | 100 | 100 | 100 | 100 | 100 |
| **Intérim de garde** (créneaux) | 0 | 0 | 0 | 0 | **38** |
| Équité de charge (écart-type, h) | 51.3 | 45.0 | 51.3 | 51.5 | 40.6 |
| Enveloppe pharma $B^*_{pharma}$ (lien 2, DT) | 30 329 | 34 130 | 19 296 | 27 972 | 30 329 |
| Dépenses pharma M2 (DT) | 29 133 | 33 383 | 19 051 | 27 878 | 29 133 |
| Livraisons déclenchées | 11 | 11 | 9 | 10 | 11 |
| **Unités en rupture** | 0 | 0 | 3.0 | 2.2 | 0 |
| Satisfaction logistique (%) | 100 | 100 | 99.6 | 99.8 | 100 |
| Perte par péremption (%) | 0 | 0 | 0 | 0 | 0 |
| Boucle de rétroaction (lien 4) | - | - | désactivée (alerte) | **déclenchée** (sem. 2) | - |

*Le taux d'occupation se rapporte à tous les créneaux de jour des 4 blocs sur 28 jours. Il reste modéré parce que M3 ne finance que 40 à 50 interventions par mois (lien 1), alors que les blocs pourraient en accueillir davantage. La capacité opératoire n'est donc pas le goulot d'étranglement.*

**Lecture :**

- **S1, Nominal.** Référence équilibrée : toutes les chirurgies transmises sont planifiées, aucune rupture, aucun intérim. L'IRM est la ressource **saturée** (utilisation 100 %, prix dual positif). Le budget n'est pas entièrement consommé (95 %), donc son prix dual est nul : une heure d'IRM de plus rapporterait davantage qu'un dinar de plus.
- **S2, Afflux épidémique.** M3 finance plus de patients et ouvre 10 chirurgies de plus (lien 1). L'occupation des blocs monte, le budget est consommé à 100 % et devient la contrainte liante. La demande en sang augmente (lien 3) et M2 reste à 100 % de satisfaction logistique.
- **S3, Panne d'IRM.** C'est l'effet cascade le plus fort : avec −50 % d'heures d'IRM, la Cardiologie ne peut plus couvrir sa **demande vitale** (78 patients non couverts, signalés en rouge). Le prix dual de l'IRM s'envole, ce qui chiffre la valeur d'une réparation rapide ou d'une IRM de location. Le budget n'est plus le facteur limitant (57 % consommé). Comme moins de patients sont traités, $B^*_{pharma}$ baisse (lien 2), M2 commande moins et une petite rupture apparaît (3 unités). Dans ce preset, la rétroaction est désactivée : seule l'alerte est levée.
- **S4, Tension budgétaire et logistique.** $B^*_{pharma}$ baisse (lien 2) et les livraisons coûtent 50 % plus cher : M2 **espace les commandes** et une petite **rupture de plaquettes** apparaît (durée de vie d'une semaine). La rupture **déclenche la boucle de rétroaction** (lien 4) : les électifs de la semaine concernée sont reportés et M1 puis M2 sont relancés. La rupture résiduelle vient du plafond budgétaire, pas de la chirurgie, et le modèle le montre de façon transparente.
- **S5, Grève (25 % d'absentéisme).** Les gardes ne peuvent plus être tenues uniquement par le personnel titulaire : M1 recourt à l'**intérim** (environ 38 créneaux), mais toutes les chirurgies restent planifiées. Les écarts pénalisés évitent l'infaisabilité et chiffrent le besoin de renfort.

---

## 6. Installation

Prérequis : **Python 3.10 ou plus récent** (testé avec 3.14).

```bash
git clone <url-du-dépôt> hopital-ro-decision-suite
cd hopital-ro-decision-suite
python -m venv .venv

# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

**Licence Gurobi.** `pip install gurobipy` fournit une licence *restreinte* (2 000 variables et 2 000 contraintes). C'est suffisant pour M3 et M2, mais pas toujours pour M1. **Le projet fonctionne quand même** : le modèle est alors résolu automatiquement par **HiGHS** (open source, installé par `requirements.txt`). Avec une [licence académique Gurobi](https://www.gurobi.com/academia/academic-program-and-licenses/), tout est résolu par Gurobi, plus vite. Voir la [section 8](#8-solveur--gurobi-et-highs-en-repli).

---

## 7. Utilisation

### Interface web

```bash
streamlit run app.py
```

Parcours conseillé : **📂 Données** → *Charger le jeu nominal* → **⚙️ Scénarios** → *Calculer les 5 scénarios* → **⚖️ Comparateur** et **📊 Tableau de bord**. On peut aussi cliquer sur **🚀 Lancer la démo** depuis l'accueil.

### En ligne de commande (pour le rapport)

```bash
python run_scenarios.py                 # 5 scénarios, vrais solveurs
python run_scenarios.py --mock          # heuristiques rapides, sans solveur
python run_scenarios.py --data mon_hopital.xlsx --out resultats/
```

Sorties dans `results/` (ignoré par git) :

| Fichier | Contenu |
| :-- | :-- |
| `comparaison_kpis.csv` | tableau KPIs × scénarios |
| `resultats_<S>.xlsx` | classeur complet : KPIs, plannings, commandes, stocks, prix duaux, journal |
| `journal_<S>.txt` | journal du pipeline (liens, statuts, temps de résolution) |
| `figures/<S>_*.html` | graphiques interactifs (Gantt, occupation, ressources, coûts) |

### Utiliser vos propres données

Fournissez les 10 fichiers de `data/nominal/` (CSV en UTF-8, séparateur `,`, décimale `.`) ou un **classeur Excel** avec une feuille par fichier (la feuille `parametres_globaux` a deux colonnes, `cle` et `valeur`). Le plus simple : chargez le jeu nominal, cliquez sur *Télécharger en Excel*, modifiez le classeur, puis ré-importez-le.

| Fichier | Colonnes |
| :-- | :-- |
| `services.csv` | `service_id, nom, cout_patient, cout_pharma_patient, poids_priorite, demande_min, demande_max, besoin_IRM_h, besoin_SCAN_h` |
| `equipements.csv` | `equip_id, nom, heures_dispo_mois, cout_maintenance_h` |
| `personnel.csv` | `staff_id, nom, role, specialite, heures_max_mois, cout_creneau, jours_indispo` |
| `blocs_et_gardes.csv` | `salle_id, nom, type_salle, specialite_requise, min_medecins_garde, min_infirmiers_garde` |
| `interventions.csv` | `acte_id, type_acte, specialite_requise, priorite, nb_infirmiers, creneau_min, creneau_max` |
| `produits_critiques.csv` | `prod_id, nom, categorie, duree_vie_semaines, cout_fixe_livraison, cout_unitaire, cout_stockage, penalite_peremption, volume_unitaire, stock_securite, stock_initial_age1` |
| `compatibilite_sang.csv` | `prod_donneur, prod_receveur, compatible, penalite_sub` |
| `consommation_actes.csv` | `type_acte, prod_id, quantite_par_acte` |
| `consommation_services.csv` | `service_id, prod_id, quantite_par_patient` |
| `parametres_globaux.json` | budget mensuel, capacité de la chambre froide, horizon, pénalités, limites solveur, date de référence |

Les scénarios sont des fichiers JSON dans `data/scenarios/` (structure `ScenarioConfig`). Ajoutez-en un et il apparaît dans l'interface et dans `run_scenarios.py`.

---

## 8. Solveur : Gurobi, et HiGHS en repli

Tous les modèles sont écrits en **gurobipy**. Ils sont résolus par `core/solver.py::optimize()` :

1. Le modèle est d'abord résolu par **Gurobi**.
2. Si Gurobi refuse le modèle parce qu'il dépasse la licence restreinte (erreur 10010), la matrice est extraite (`model.getA()`) et le **même modèle** est résolu par **HiGHS**. Les valeurs, les duaux (même convention de signe que Gurobi, vérifiée par les tests) et le gap sont lus de la même façon.
3. Le solveur réellement utilisé est affiché dans le tableau de bord (colonne *Solveur*) et dans le journal.

| Variable d'environnement | Effet |
| :-- | :-- |
| `RO_SOLVER=auto` (défaut) | Gurobi, puis HiGHS si la licence est trop petite |
| `RO_SOLVER=gurobi` | Gurobi uniquement |
| `RO_SOLVER=highs` | HiGHS uniquement (machine sans licence) |

Deux techniques rendent M1 rapide même sans licence complète :

- **Décomposition exacte.** Les salles qui ne partagent ni soignant ni intervention forment des sous-problèmes indépendants. Sur le jeu nominal, les blocs (chirurgiens et IBODE) et les gardes (urgentistes, cardiologues, IDE de garde) sont résolus séparément, sans perte d'optimalité, avec un temps alloué proportionnel à leur taille.
- **Démarrage à chaud (MIP start).** Une heuristique gloutonne construit un planning faisable (créneaux de jour d'abord, repos vérifié dans les deux sens) qui sert de solution initiale au solveur.

---

## 9. Tests

```bash
pytest                                   # rapide : pipeline en mode mock (~45 s)
RO_USE_MOCK=0 pytest                     # complet : vrais solveurs (~5 min)
# PowerShell :  $env:RO_USE_MOCK="0"; pytest
```

| Fichier | Couverture |
| :-- | :-- |
| `tests/test_m3.py`, `test_m1.py`, `test_m2.py` | chaque module isolé : faisabilité, contraintes métier, cas limites |
| `tests/test_core.py` | chargement et validation des données, aller-retour Excel, liens 1 et 3, contrat des mocks, solveur (duaux Gurobi = HiGHS, repli au-delà de la licence), décomposition de M1 |
| `tests/test_m6_integration.py` | KPIs officiels et graphiques (y compris figures vides) |
| `tests/test_scenarios_e2e.py` | les 5 scénarios de bout en bout : presets conformes au tableau 8.2, statuts, contrats des tables, plannings revérifiés indépendamment (spécialités, heures max, repos), KPIs recalculés, liens 1 et 2, rétroaction, déterminisme de S5, et l'effet attendu de chaque scénario |

Derniers résultats sur la machine de développement (Gurobi en licence restreinte et repli HiGHS) :

- `RO_USE_MOCK=0 pytest tests/test_scenarios_e2e.py tests/test_core.py` : **118 réussis**
- tests unitaires des modules : **27 réussis**
- `pytest` (mode mock) : **106 réussis**, 45 ignorés (ceux qui exigent les vrais solveurs)

L'interface a aussi été testée de bout en bout avec un navigateur piloté (Playwright) : toutes les pages et tous les onglets ont été parcourus après calcul des 5 scénarios, sans exception ni message d'erreur inattendu. Les captures et le GIF de ce README viennent de ce test.

---

## 10. Structure du dépôt

```
hopital-ro-decision-suite/
├── app.py                         # point d'entrée Streamlit (navigation, barre latérale)
├── run_scenarios.py               # reproduction des 5 scénarios sans interface (CSV, Excel, HTML)
├── requirements.txt
├── ARCHITECTURE_SYSTEME_HOPITAL_RO.md   # contrat technique de l'équipe (schémas, API, KPIs, rôles)
├── core/
│   ├── schemas.py                 # dataclasses : ScenarioConfig, HospitalData, Module*Result, PipelineResult
│   ├── data_loader.py             # lecture CSV / Excel / upload + validation lisible
│   ├── pipeline.py                # chaîne M3 → M1 → M2 et liens 1 à 4
│   ├── solver.py                  # optimize() : Gurobi, puis HiGHS si licence restreinte
│   └── kpi_calculator.py          # KPIs officiels (§8.1) + indicateurs complémentaires
├── models/
│   ├── module3_pl.py              # PL : budgets & équipements, duaux, sensibilité
│   ├── module1_plne.py            # PLNE : blocs & gardes, décomposition, MIP start
│   ├── module2_plm.py             # PLM : stocks par âge, livraisons, substitution
│   └── mocks.py                   # heuristiques rapides (mode simulation)
├── viz/                           # graphiques Plotly (thème commun, Gantt, stocks, ressources, comparaison)
├── ui/                            # pages Streamlit (accueil, données, scénarios, tableau de bord, comparateur, modèles)
├── data/
│   ├── nominal/                   # jeu de données fictif et calibré (10 fichiers)
│   └── scenarios/                 # S1 à S5 en JSON
├── tests/                         # pytest : modules, socle, KPIs, scénarios de bout en bout
└── docs/
    ├── images/                    # captures et GIF de ce README
    ├── rapport_latex/             # rapport du projet
    └── integration_*.md           # notes d'intégration des modules
```

---

## 11. Intégration des branches : ce qui a été corrigé et ajouté

Toutes les branches du dépôt (`feat/membre4-mod2-plm`, `feature/module1_plne`, `feature/module3-pl`, `feat/ui-streamlit`, `membre6-dataviz-kpis`, `m6`, `feat/scenarios-qa`) ont été fusionnées dans `dev`. Elles avaient été développées en parallèle contre un socle (`core/`) qui n'existait pas encore.

**Corrigé**

- **Socle manquant.** `core/schemas.py`, `core/data_loader.py` et `core/pipeline.py` sont écrits selon le contrat. Les modules, l'interface et les tests importaient ces fichiers sans qu'ils existent.
- **Fichiers mal placés.** La branche `m6` avait tout mis à la racine : les fichiers sont déplacés dans `core/`, `viz/`, `tests/` et `data/nominal/`.
- **Licence Gurobi restreinte.** M1 (plus de 2 000 variables) ne pouvait pas être résolu : ajout du repli HiGHS transparent, de la décomposition exacte et du MIP start.
- **M3 dégénéré.** Le budget inutilisé partait arbitrairement dans $b_{pharma}$ (jusqu'à 381 k DT en S3) : ajout de la régularisation $\varepsilon$.
- **KPIs.** Les formules sont réalignées sur le §8.1 du cahier des charges. Les valeurs sont toujours finies et positives.
- **Absentéisme (S5).** Les heures maximales sont proratisées par les jours d'absence.
- **Lien 4.** Seules les semaines en rupture de produits chirurgicaux bloquent les électifs, et l'effet est journalisé (rupture avant → après).
- **Jeu nominal.** Il est recalibré pour que chaque scénario produise l'effet attendu par le cahier des charges : S1 équilibré, S3 en tension sur la cardiologie, S4 avec rupture et rétroaction, S5 avec intérim.
- **Graphiques.** Palette accessible commune, figure vide explicite, plus de double axe, séparateurs de milliers à la française.

**Ajouté**

- Interface web complète en 6 pages : import et édition des données, scénarios personnalisés, tableau de bord à 5 onglets, comparateur, formulations LaTeX, export Excel et CSV.
- `run_scenarios.py` pour reproduire tous les résultats du rapport sans interface.
- Mode simulation rapide (mock) pour présenter l'interface sans solveur.
- Tests du socle et du solveur (`tests/test_core.py`) et test de l'interface dans un navigateur.

---

## 12. Limites et pistes

- **Données fictives.** Le jeu nominal est réaliste mais inventé. Les résultats illustrent le comportement des modèles, pas un hôpital réel.
- **M1 sans licence complète.** Avec HiGHS, la composante « blocs » s'arrête parfois à la limite de temps avec un gap de quelques pourcents (statut `SUBOPTIMAL`, affiché). Une licence académique Gurobi ou une limite de temps plus longue le résout.
- **Demande déterministe.** Une extension naturelle de M2 serait un modèle **stochastique** ou **robuste** (scénarios de demande en sang, délais de livraison aléatoires).
- **Rétroaction en une passe.** Le lien 4 relance M1 et M2 une seule fois. Une boucle itérative, ou un modèle intégré M1 + M2, pourrait trouver de meilleurs compromis.
- **Horizon glissant.** L'outil planifie un mois. En exploitation, on le relancerait chaque semaine avec les stocks réels (*rolling horizon*).
