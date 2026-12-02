"""ui/page_models.py - Formulations mathématiques des 3 modules (identiques au code gurobipy)."""
import streamlit as st


def render() -> None:
    st.header("📘 Modèles mathématiques")
    st.caption("Les noms de variables et de contraintes sont ceux du code (models/*.py) et du rapport LaTeX.")
    t3, t1, t2, tl = st.tabs(["M3 · PL", "M1 · PLNE", "M2 · PLM", "Liens & KPIs"])

    with t3:
        st.markdown("**Allocation des budgets et des équipements lourds** - variables continues uniquement.")
        st.markdown("Variables : $p_s$ patients, $b_s$ budget du service, $u_{e,s}$ heures d'équipement, "
                    "$b_{pharma}$ enveloppe pharmaceutique, $\\sigma_s^{min}$ écart à la demande vitale.")
        st.latex(r"\max Z_3=\sum_{s\in S} w_s\,p_s-P_{slack}\sum_{s\in S}\sigma^{min}_s"
                 r"-\varepsilon\Big(\sum_{s} b_s+b_{pharma}\Big)\quad (P_{slack}=10^4,\ \varepsilon=10^{-6})")
        st.latex(r"\sum_{s} b_s+b_{pharma}\le B_{tot}\cdot f_{budget}\quad\text{(ct\_budget\_global)}")
        st.latex(r"\sum_{s} u_{e,s}\le H_e\cdot f_e\ \ \forall e\quad\text{(ct\_cap\_equip)}")
        st.latex(r"c_s\,p_s\le b_s,\qquad a_{e,s}\,p_s\le u_{e,s},\qquad b_{pharma}\ge\sum_s\gamma_s\,p_s")
        st.latex(r"p_s+\sigma^{min}_s\ge D^{min}_s f_s,\qquad p_s\le D^{max}_s f_s,\qquad \text{tout}\ge 0")
        st.caption("ε départage les optimums dégénérés : sans lui, le budget non utilisé pourrait être placé "
                   "arbitrairement dans b_pharma et transmis à M2.")

    with t1:
        st.markdown("**Affectation des blocs opératoires et des gardes** - 84 créneaux "
                    "(M 8h-14h, A 14h-20h, N 20h-8h) sur 4 semaines.")
        st.markdown("Variables binaires $x_{m,b,t}$ (soignant $m$ en salle $b$ au créneau $t$), "
                    "$y_{k,b,t}$ (intervention $k$ en bloc $b$ au créneau de jour $t$) ; "
                    "entiers $s^{garde}_{b,t}$ (intérim).")
        st.latex(r"\max Z_1=\sum_{k,b,t}100\,r_k\,y_{k,b,t}-\sum_{m,b,t}\alpha_m\,x_{m,b,t}-5000\sum_{b,t}s^{garde}_{b,t}")
        st.latex(r"\sum_{b,t}y_{k,b,t}\le1,\qquad\sum_k y_{k,b,t}\le1\qquad\text{(unicité, exclusivité)}")
        st.latex(r"\sum_{m\in M_{sp(k)}}x_{m,b,t}\ge y_{k,b,t},\qquad\sum_{m\in M_{inf}}x_{m,b,t}=\sum_k n^{inf}_k\,y_{k,b,t}")
        st.latex(r"\sum_{m\in M_{sp(b)}}x_{m,b,t}+s^{garde}_{b,t}\ge G^{min}_b\qquad\text{(permanence 24h/24)}")
        st.latex(r"\sum_b x_{m,b,t}\le q_{m,t},\qquad\sum_{b,t}d_t\,x_{m,b,t}\le H^{max}_m\,(1-\tau_m)")
        st.latex(r"\sum_{b\in B_{garde}}x_{m,b,t}+\sum_b x_{m,b,t+1}\le1\ \ \forall t\in T_{nuit}\quad\text{(repos)}")
        st.markdown("- $\\tau_m$ : part des jours perdus par absentéisme extra (S5, seed 42).\n"
                    "- **Démarrage à chaud** : un plan glouton faisable est fourni au solveur (MIP start).\n"
                    "- **Décomposition exacte** : les salles ne partageant ni soignant ni intervention forment "
                    "des sous-problèmes indépendants résolus séparément (même optimum).")

    with t2:
        st.markdown("**Stocks périssables multi-périodes** avec vieillissement par âge $a\\in\\{1..A_p\\}$.")
        st.markdown("Binaires $z_{p,w}$ (livraison), continues $q_{p,w}$, $I_{p,a,w}$, $u_{p,p',a,w}$ "
                    "(consommation / substitution), $L_{p,w}$ (périmé), $R_{p,w}$ (rupture), $s^{bud}$.")
        st.latex(r"\min Z_2=\sum_{w,p}\big(F_p z_{p,w}+c_p q_{p,w}+h_p\sum_a I_{p,a,w}+\pi^{per}_p L_{p,w}"
                 r"+\pi^{rup}_p R_{p,w}\big)+\sum\pi^{sub}_{p,p'}u_{p,p',a,w}+P_{bud}\,s^{bud}")
        st.latex(r"I_{p,1,w}=q_{p,w}-\sum_{p'}u_{p,p',1,w},\qquad I_{p,a,w}=I_{p,a-1,w-1}-\sum_{p'}u_{p,p',a,w}")
        st.latex(r"L_{p,w}=I_{p,A_p,w},\qquad\sum_{p\to p'}\sum_a u_{p,p',a,w}+R_{p',w}=D_{p',w}")
        st.latex(r"q_{p,w}\le M_p\,z_{p,w},\quad M_p=\sum_{p'\in rec(p)}\sum_{w}D_{p',w}+S^{sec}_p")
        st.latex(r"\sum_{p,a}v_p I_{p,a,w}\le C_{froid},\qquad\sum_{a<A_p}I_{p,a,w}\ge S^{sec}_p,\qquad"
                 r"\sum_{w,p}(F_p z_{p,w}+c_p q_{p,w})\le B^*_{pharma}+s^{bud}")

    with tl:
        st.markdown("**Liens entre modules (core/pipeline.py)**")
        st.latex(r"\text{Lien 1 : } N_{chir}=\min\big(|K_{dispo}|,\lfloor p^*_{CHIR}\rfloor\big)"
                 r"\ \text{actes les plus prioritaires}")
        st.latex(r"\text{Lien 2 : } B^*_{pharma}\ (M3)\ \rightarrow\ \text{plafond budgétaire de } M2")
        st.latex(r"\text{Lien 3 : } D_{p,w}=\sum_{k}\beta_{p,k}\,y^*_{k,w}+\sum_s\delta_{p,s}\,\frac{p^*_s}{4}")
        st.latex(r"\text{Lien 4 : } R^*_{p,w}>0\ \Rightarrow\ \text{électifs }(r_k<8)\text{ interdits en semaine } w,"
                 r"\ M1\text{ puis }M2\text{ relancés}")
        st.markdown("**KPIs officiels**")
        st.latex(r"KPI_{blocs}=100\frac{\sum y^*}{|B_{bloc}|\,|T_{jour}|},\quad KPI_{chir}=100\frac{\sum y^*}{|K|},"
                 r"\quad KPI_{equip,e}=100\frac{\sum_s u^*_{e,s}}{H_e}")
        st.latex(r"KPI_{peremp}=100\frac{\sum L^*}{\sum q^*+\sum I^{init}},\quad KPI_{stock}=100\Big(1-\frac{\sum R^*}"
                 r"{\sum D}\Big),\quad KPI_{equite}=\sigma\Big(\big\{\textstyle\sum d_t x^*_{m,b,t}\big\}_m\Big)")
