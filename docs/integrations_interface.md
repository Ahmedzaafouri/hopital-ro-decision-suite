**1. MEMBRE 1** (core/schemas.py, data\_loader.py, pipeline.py, models/mocks.py)



1.1  schemas.py doit exister dès que possible (même incomplet). L'IHM utilise :

&#x20;      HospitalData : params, services\_df, equipements\_df, personnel\_df,

&#x20;                     blocs\_df, interventions\_df, produits\_df,

&#x20;                     compatibilite\_sang\_df, consommation\_actes\_df,

&#x20;                     consommation\_services\_df

&#x20;      ScenarioConfig : nom\_scenario, facteur\_budget,

&#x20;                     facteur\_demande\_services, facteur\_dispo\_equipements,

&#x20;                     facteur\_cout\_livraison, taux\_absenteisme\_extra,

&#x20;                     activer\_boucle\_feedback, time\_limit\_sec, mip\_gap

&#x20;    L'IHM construit HospitalData(\*\*frames) avec ces noms exacts.

&#x20;    Un champ ScenarioConfig inconnu est ignoré, un champ manquant prend sa

&#x20;    valeur par défaut.

1.2  HospitalData doit accepter consommation\_services\_df VIDE (table optionnelle,

&#x20;    section 4.8). L'IHM envoie un DataFrame vide si elle est absente.

1.3  Colonnes lues directement par l'IHM pour générer les curseurs :

&#x20;      services\_df\["service\_id"]    et    equipements\_df\["equip\_id"]

&#x20;    Ces deux noms de colonnes ne doivent jamais changer.

1.4  Fonction de validation (data\_loader.py) : l'IHM cherche, dans cet ordre,

&#x20;    validate\_hospital\_data(data) puis validate(data). Elle prend un objet

&#x20;    HospitalData et doit LEVER UNE EXCEPTION avec un message lisible en

&#x20;    français si les données sont invalides. Si le nom est différent, M1

&#x20;    le communique au Membre 5 (une seule constante à changer : VALIDATOR\_NAMES

&#x20;    dans ui/components.py).

1.5  Pipeline : run\_full\_pipeline(data, config, use\_mock=False) doit

&#x20;    - accepter le paramètre use\_mock (la case « Mode Simulation Rapide »

&#x20;      de la barre latérale le transmet) ;

&#x20;    - renvoyer un PipelineResult COMPLET : aucun champ à None, DataFrames

&#x20;      vides (jamais None) si rien à afficher, même quand un module est

&#x20;      INFEASIBLE ;

&#x20;    - lever une exception claire en cas d'échec (l'IHM l'affiche sans planter).

1.6  IMPORTANT - imports de Gurobi : core/pipeline.py ne doit PAS importer

&#x20;    gurobipy (ni models.module\*) au niveau du fichier. Sinon, sur une machine

&#x20;    sans licence Gurobi, l'import de core.pipeline échoue et l'IHM affiche

&#x20;    « pipeline indisponible » même en mode mock. Importer les solveurs à

&#x20;    l'intérieur de la fonction, uniquement quand use\_mock=False.

1.7  mocks.py : le résultat simulé doit contenir au minimum

&#x20;      - au moins une alerte dans m2.alertes\_rupture ;

&#x20;      - feedback\_triggered=True dans un cas ;

&#x20;      - des kpis remplis ;

&#x20;      - au moins 2 produits distincts dans m2.stocks\_df ;

&#x20;      - des plannings avec debut\_dt / fin\_dt ;

&#x20;      - des prix duaux non vides.

&#x20;    Cela permet de tester tous les affichages.

1.8  Il n'existe pas de classe FeedbackAlert dans schemas.py : l'IHM affiche

&#x20;    m2.alertes\_rupture (liste de textes) et PipelineResult.feedback\_triggered.

1.9  Import Excel multi-onglets : l'IHM lit UN onglet par fichier, nommé comme

&#x20;    le CSV sans extension : services, equipements, personnel, blocs\_et\_gardes,

&#x20;    interventions, produits\_critiques, compatibilite\_sang, consommation\_actes,

&#x20;    consommation\_services (optionnel), parametres\_globaux.

&#x20;    L'onglet parametres\_globaux est lu soit sur 2 colonnes (clé, valeur), soit

&#x20;    sur une seule ligne dont les en-têtes sont les clés. M1 confirme le format.





**2. MEMBRES 2, 3 ET 4** (solveurs M3-PL, M1-PLNE, M2-PLM) : OBJETS RESULT



Règles communes :

&#x20; - Remplir TOUS les champs, même en cas d'INFEASIBLE (dict/list/DataFrame vides,

&#x20;   jamais None).

&#x20; - status vaut exactement "OPTIMAL", "SUBOPTIMAL" ou "INFEASIBLE".

&#x20; - solve\_time\_sec est un nombre (float).

&#x20; - Les clés de dictionnaires sont des chaînes (str).

&#x20; - Aucune date avec fuseau horaire : Excel ne les supporte pas (export).



2.1  Membre 2 - Module3Result (champs lus par l'IHM)

&#x20;      status, solve\_time\_sec, patients\_par\_service {service\_id: float},

&#x20;      prix\_duaux {nom\_contrainte: float}, slacks\_demande\_min {service\_id: float},

&#x20;      iis\_constraints \[str], heures\_equipements\_df

&#x20;      (colonnes : equip\_id, service\_id, heures\_allouees).

&#x20;    Une valeur > 0 dans slacks\_demande\_min déclenche un avertissement

&#x20;    « demande minimale vitale non satisfaite ».

2.2  Membre 3 - Module1Result (champs lus par l'IHM)

&#x20;      status, solve\_time\_sec, planning\_blocs\_df, planning\_staff\_df,

&#x20;      interventions\_non\_planifiees \[acte\_id], heures\_par\_staff {staff\_id: heures},

&#x20;      slacks\_gardes\_total (entier).

&#x20;    Colonnes de planning\_blocs\_df : acte\_id, type\_acte, bloc\_id, creneau\_t,

&#x20;      jour, semaine, debut\_dt, fin\_dt, chirurgien, priorite.

&#x20;    Colonnes de planning\_staff\_df : staff\_id, nom, role, salle\_id, creneau\_t,

&#x20;      jour, semaine, duree\_h.

&#x20;    debut\_dt et fin\_dt : datetime SANS fuseau (nécessaire au Gantt de M6 et à

&#x20;    l'export Excel).

2.3  Membre 4 - Module2Result (champs lus par l'IHM)

&#x20;      status, solve\_time\_sec, decomposition\_couts {poste: DT},

&#x20;      commandes\_df, stocks\_df, substitutions\_df, alertes\_rupture \[str].

&#x20;    stocks\_df DOIT contenir la colonne prod\_id : l'IHM construit la liste

&#x20;      déroulante de produits avec elle et filtre dessus.

&#x20;    Colonnes de stocks\_df : prod\_id, semaine, age, stock\_fin, perime, rupture,

&#x20;      demande.

&#x20;    Colonnes de commandes\_df : prod\_id, semaine, commande\_declenchee,

&#x20;      quantite\_commandee.

&#x20;    Colonnes de substitutions\_df : semaine, prod\_donneur, prod\_receveur,

&#x20;      quantite.

&#x20;    alertes\_rupture : phrases lisibles qui citent le produit, la semaine et la

&#x20;      quantité manquante (l'IHM les affiche telles quelles en rouge).





**3. MEMBRE 6** (data/nominal, core/kpi\_calculator.py, viz/)



3.1  Fonctions de graphiques appelées par l'IHM :

&#x20;      plot\_gantt\_blocs(planning\_blocs\_df)

&#x20;      plot\_gantt\_personnel(planning\_staff\_df)

&#x20;      plot\_allocation\_resources(m3, data)

&#x20;      plot\_stocks\_evolution(m2, prod\_id)

&#x20;    L'IHM cherche chacune dans viz.gantt\_blocs, viz.charts\_resources et

&#x20;    viz.charts\_stocks. M6 indique dans quel module se trouve

&#x20;    plot\_gantt\_personnel (non précisé dans le document).

3.2  Chaque fonction renvoie un plotly.graph\_objects.Figure et ne LÈVE JAMAIS

&#x20;    d'exception sur un DataFrame vide (figure vide avec le titre

&#x20;    « Aucune donnée »).

3.3  compute\_all\_kpis(data, m3, m1, m2) renvoie un dict {libellé: valeur}.

&#x20;    L'IHM affiche TOUTES les clés telles quelles, sans nom codé en dur :

&#x20;      - libellés lisibles avec unité, par exemple « Occupation des blocs (%) » ;

&#x20;      - valeurs en float Python, jamais NaN ni None ;

&#x20;      - exactement les mêmes clés pour tous les scénarios (le comparateur

&#x20;        construit un tableau avec une colonne par scénario).

3.4  Jeu nominal data/nominal/ : fichiers nommés exactement comme la section 4 :

&#x20;      parametres\_globaux.json, services.csv, equipements.csv, personnel.csv,

&#x20;      blocs\_et\_gardes.csv, interventions.csv, produits\_critiques.csv,

&#x20;      compatibilite\_sang.csv, consommation\_actes.csv

&#x20;      (+ consommation\_services.csv optionnel).

&#x20;    L'IHM ignore avec un avertissement tout fichier au nom différent.

&#x20;    Les identifiants d'équipements doivent correspondre aux colonnes

&#x20;    besoin\_<ID>\_h de services.csv.

&#x20;    À livrer le plus tôt possible : c'est ce que l'IHM charge avec le bouton

&#x20;    « Charger le jeu nominal ».





**4. MEMBRE 7** (data/scenarios, tests, rapport)



4.1  Presets dans data/scenarios/\*.json : un fichier par scénario, JSON PLAT dont

&#x20;    les clés sont exactement les champs de ScenarioConfig. Exemple (S2) :

&#x20;      {

&#x20;        "nom\_scenario": "S2 Afflux epidemique",

&#x20;        "facteur\_budget": 1.0,

&#x20;        "facteur\_demande\_services": {"URG": 1.4, "CHIR": 1.25},

&#x20;        "facteur\_dispo\_equipements": {},

&#x20;        "facteur\_cout\_livraison": 1.0,

&#x20;        "taux\_absenteisme\_extra": 0.0,

&#x20;        "activer\_boucle\_feedback": false,

&#x20;        "time\_limit\_sec": 30,

&#x20;        "mip\_gap": 0.01

&#x20;      }

&#x20;    Les identifiants (URG, CHIR, IRM...) sont ceux de services.csv et

&#x20;    equipements.csv. Un identifiant absent d'un dictionnaire = facteur 1.0.

&#x20;    Les noms de fichiers (ex. S1\_nominal.json) apparaissent dans la liste

&#x20;    déroulante « Point de départ ».

4.2  L'IHM conserve jusqu'à 5 scénarios calculés en même temps (S1 à S5) et les

&#x20;    compare dans l'onglet « Comparateur ». Un 6e nécessite d'en supprimer un.

4.3  Les captures d'écran du rapport sont faites par le Membre 5. M7 lui

&#x20;    fournit la liste des pages et des scénarios à capturer avant le jour 9.







