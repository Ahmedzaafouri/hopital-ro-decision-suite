"""ui/page_home.py - Accueil : présentation, architecture et démarrage en un clic."""
import streamlit as st

from ui.components import build_config, list_presets, load_nominal, run_scenario

ARCHI = """
digraph G {
  rankdir=LR; bgcolor="transparent"; nodesep=0.35; ranksep=0.55;
  node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=13, color="#90a4ae", penwidth=1.2];
  edge [fontname="Helvetica", fontsize=11, color="#546e7a", fontcolor="#37474f"];
  data [label="Données\\nCSV · Excel · JSON", fillcolor="#eceff1"];
  m3 [label="M3 · PL\\nBudgets & IRM/Scanner\\nmax patients pondérés", fillcolor="#e3f2fd"];
  m1 [label="M1 · PLNE\\nBlocs opératoires & gardes\\nmédecins / infirmiers", fillcolor="#fff3e0"];
  m2 [label="M2 · PLM\\nStocks sang & médicaments\\ncoûts fixes, péremption", fillcolor="#e0f2f1"];
  ihm [label="Tableau de bord\\nGantt · KPIs · Export", fillcolor="#ede7f6"];
  data -> m3;
  m3 -> m1 [label="Lien 1 : floor(p*CHIR) → K"];
  m3 -> m2 [label="Lien 2 : B*pharma"];
  m1 -> m2 [label="Lien 3 : D(p,w)"];
  m2 -> m1 [label="Lien 4 : rupture → report", style=dashed, color="#d32f2f", fontcolor="#d32f2f"];
  m2 -> ihm;
}
"""


def render() -> None:
    st.markdown(
        '<div class="hero"><h1>🏥 Suite d\'aide à la décision - Centre de Santé Régional</h1>'
        "<p>Trois modèles d'optimisation interconnectés (Gurobi) : allocation des ressources, planning des "
        "blocs & gardes, et gestion des stocks de sang et médicaments critiques.</p></div>",
        unsafe_allow_html=True,
    )

    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown('<div class="card"><span class="pill">PL</span><h4>Module 3 · Ressources</h4>'
                    '<p class="muted">Répartit le budget mensuel et les heures d\'IRM / Scanner entre Urgences, '
                    'Cardiologie, Pédiatrie et Chirurgie pour maximiser les patients traités. Prix duaux = '
                    'valeur d\'une ressource supplémentaire.</p></div>', unsafe_allow_html=True)
    with c2:
        st.markdown('<div class="card"><span class="pill plne">PLNE</span><h4>Module 1 · Blocs & gardes</h4>'
                    '<p class="muted">Affecte médecins et infirmiers aux blocs et aux gardes 24h/24 sur 84 créneaux, '
                    'en respectant spécialités, heures max légales, indisponibilités et repos après une nuit.</p>'
                    '</div>', unsafe_allow_html=True)
    with c3:
        st.markdown('<div class="card"><span class="pill plm">PLM</span><h4>Module 2 · Stocks</h4>'
                    '<p class="muted">Planifie commandes et stocks par âge sur 4 semaines : coûts fixes de livraison, '
                    'péremption, chambre froide, compatibilité sanguine (O- donneur universel).</p></div>',
                    unsafe_allow_html=True)

    st.subheader("Architecture : la sortie d'un module est l'entrée du suivant")
    try:
        st.graphviz_chart(ARCHI, use_container_width=True)
    except Exception:  # noqa: BLE001
        st.code("Données → M3 (PL) → [Lien 1] → M1 (PLNE) → [Lien 3] → M2 (PLM) ↺ [Lien 4] M1\n"
                "              └──────── [Lien 2 : B*pharma] ────────────┘")

    st.subheader("Démarrer en 3 clics")
    a, b, c = st.columns(3)
    a.markdown("**1. Données** - chargez le jeu nominal ou importez vos CSV / Excel.")
    b.markdown("**2. Scénarios** - choisissez un preset (épidémie, panne IRM, grève...) ou réglez les curseurs.")
    c.markdown("**3. Tableau de bord** - Gantt, KPIs, stocks, prix duaux, comparaison et export Excel.")

    st.divider()
    left, right = st.columns([2, 1])
    left.markdown("**Démo express :** charge le jeu nominal et calcule le scénario **S1 - Nominal** "
                  "avec le mode de calcul choisi dans la barre latérale.")
    if right.button("🚀 Lancer la démo", type="primary", use_container_width=True):
        data = load_nominal()
        if data is not None:
            presets = list_presets()
            cfg = next((v for k, v in presets.items() if k.startswith("S1")), {"nom_scenario": "S1 - Nominal"})
            if run_scenario(data, build_config(cfg), st.session_state["use_mock"]) is not None:
                st.session_state["nav_target"] = "📊 Tableau de bord"
                st.rerun()
