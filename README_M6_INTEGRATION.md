# Livrables Membre 6 — DataViz, KPIs et données nominales

Ce dossier contient les fichiers prêts à intégrer dans le dépôt GitHub du projet.

## Arborescence à copier à la racine du dépôt

```text
core/
  kpi_calculator.py
viz/
  __init__.py
  gantt_blocs.py
  charts_resources.py
  charts_stocks.py
data/
  nominal/
    parametres_globaux.json
    services.csv
    equipements.csv
    personnel.csv
    blocs_et_gardes.csv
    interventions.csv
    produits_critiques.csv
    compatibilite_sang.csv
    consommation_actes.csv
    consommation_services.csv
```

## Fonctions attendues par l'interface M5

- `viz.gantt_blocs.plot_gantt_blocs(planning_blocs_df)`
- `viz.gantt_blocs.plot_gantt_personnel(planning_staff_df)`
- `viz.charts_resources.plot_allocation_resources(m3, data)`
- `viz.charts_stocks.plot_stocks_evolution(m2, prod_id)`
- `core.kpi_calculator.compute_all_kpis(data, m3, m1, m2)`

Toutes les fonctions de graphique renvoient un `plotly.graph_objects.Figure`.
Si les données sont absentes ou vides, le titre de la figure est exactement `Aucune donnée`.

## Jeu de données choisi

Centre hospitalier régional fictif, horizon de 4 semaines, 6 services,
5 équipements, 4 salles de bloc, 16 membres du personnel et 8 produits.
Budget mensuel de démonstration : 850 000 TND.

Les chiffres sont synthétiques et servent à tester l'intégration. Ils ne représentent
pas un établissement réel et doivent être ajustés aux contraintes exactes des modèles.

## Dépendances

```bash
pip install pandas numpy plotly
```

Streamlit et les autres dépendances du projet restent gérées par le dépôt principal.

## Intégration

1. Copier les dossiers `core/`, `viz/` et `data/nominal/` à la racine du dépôt.
2. Vérifier que `core/` contient bien un `__init__.py` dans le projet (à ajouter si absent).
3. Lancer l'application depuis la racine du dépôt.
4. Dans l'interface M5, sélectionner le jeu nominal.
5. Vérifier les 4 graphiques et les KPIs.
6. Exécuter les tests de non-régression ci-dessous.

## Points de contrat importants

- Les colonnes d'équipements des services suivent exactement `besoin_<equip_id>_h`.
- `consommation_services.csv` est facultatif, mais fourni ici.
- Les noms des feuilles Excel attendues sont les noms des fichiers sans `.csv`,
  et `parametres_globaux` pour le JSON.
- Les graphes ne doivent jamais faire planter le dashboard sur un résultat vide.
- Le calcul des KPIs retourne toujours les mêmes 12 libellés, dans tous les scénarios.
- Les résultats M1/M2/M3 doivent respecter les noms de champs définis dans le guide
  d'intégration global du projet.

## Vérifications manuelles recommandées

- Import du jeu nominal sans erreur.
- `compute_all_kpis(data, m3, m1, m2)` retourne un dictionnaire de 12 valeurs finies.
- Les quatre fonctions de visualisation renvoient une Figure Plotly.
- Avec un DataFrame vide, chaque graphique affiche `Aucune donnée`.
- Tester aussi les scénarios où M1, M2 ou M3 ne fournissent aucune solution.


## Tests automatisés ajoutés

Le dossier `tests/` contient `test_m6_integration.py`. Il vérifie :
- présence et lecture des fichiers du jeu nominal ;
- correspondance `equip_id` / `besoin_<ID>_h` ;
- contrat de `compute_all_kpis` (valeurs finies et clés stables) ;
- compatibilité des fonctions de visualisation avec des résultats synthétiques ayant
  la structure attendue des modules M1, M2 et M3 ;
- import des modules avec les chemins exacts recherchés par l'interface M5 ;
- comportement des quatre graphiques lorsque les données sont vides.

Installation et exécution :

```bash
pip install pandas numpy plotly pytest
python -m pytest tests/test_m6_integration.py -v
```

**Limite importante :** les tests utilisent des objets synthétiques conformes aux
contrats d'intégration transmis. Ils ne lancent pas les solveurs Gurobi ni le pipeline
réel. Le test de bout en bout Streamlit doit être exécuté après réception/intégration
de `core/schemas.py`, `core/data_loader.py`, `core/pipeline.py` et `models/mocks.py`
(Membre 1), puis avec les dépendances et la licence solver disponibles.
