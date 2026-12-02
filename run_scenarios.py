"""run_scenarios.py - Reproduit les 5 scénarios officiels sans interface (pour le rapport).

Usage :
    python run_scenarios.py                 # solveurs réels, data/nominal, data/scenarios/*.json
    python run_scenarios.py --mock          # heuristiques rapides (sans Gurobi)
    python run_scenarios.py --data mon_hopital.xlsx --out resultats/

Produit dans --out (défaut : results/) :
    comparaison_kpis.csv          tableau KPIs x scénarios
    resultats_<S>.xlsx            classeur complet par scénario
    journal_<S>.txt               journal du pipeline (liens, statuts, temps)
    figures/<S>_*.html            graphiques interactifs (ouvrir dans un navigateur)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from core.data_loader import load_hospital_data  # noqa: E402
from core.pipeline import run_full_pipeline  # noqa: E402
from core.schemas import ScenarioConfig  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=str(ROOT / "data" / "nominal"), help="dossier CSV ou classeur Excel")
    ap.add_argument("--scenarios", default=str(ROOT / "data" / "scenarios"), help="dossier des presets JSON")
    ap.add_argument("--out", default=str(ROOT / "results"), help="dossier de sortie")
    ap.add_argument("--mock", action="store_true", help="mode simulation rapide (sans solveur)")
    ap.add_argument("--no-figures", action="store_true", help="ne pas exporter les graphiques")
    args = ap.parse_args()

    from ui.components import results_excel  # import tardif : nécessite streamlit
    from viz.charts_resources import plot_allocation_resources, plot_dual_prices, plot_equipment_hours
    from viz.charts_stocks import plot_costs_breakdown
    from viz.gantt_blocs import plot_gantt_blocs, plot_occupation_heatmap

    out = Path(args.out)
    (out / "figures").mkdir(parents=True, exist_ok=True)
    data = load_hospital_data(args.data)
    presets = sorted(Path(args.scenarios).glob("*.json"))
    if not presets:
        print(f"Aucun preset dans {args.scenarios}")
        return 1

    kpis = {}
    for path in presets:
        cfg = ScenarioConfig(**json.loads(path.read_text(encoding="utf-8")))
        code = cfg.nom_scenario.split(" - ")[0].replace(" ", "_")
        print(f"\n=== {cfg.nom_scenario} ===", flush=True)
        res = run_full_pipeline(data, cfg, use_mock=args.mock,
                                progress=lambda f, msg: print(f"  [{f:4.0%}] {msg}", flush=True))
        kpis[cfg.nom_scenario] = res.kpis
        (out / f"resultats_{code}.xlsx").write_bytes(results_excel(res))
        (out / f"journal_{code}.txt").write_text("\n".join(res.logs), encoding="utf-8")
        if not args.no_figures:
            horizon = int(data.params.get("horizon_semaines", 4))
            figs = {
                "gantt_blocs_S1": plot_gantt_blocs(res.m1.planning_blocs_df, [1]),
                "occupation": plot_occupation_heatmap(res.m1.planning_blocs_df, data.blocs_df, horizon),
                "patients": plot_allocation_resources(res.m3, data, cfg),
                "equipements": plot_equipment_hours(res.m3, data, cfg),
                "prix_duaux": plot_dual_prices(res.m3),
                "couts_m2": plot_costs_breakdown(res.m2),
            }
            for name, fig in figs.items():
                fig.write_html(out / "figures" / f"{code}_{name}.html", include_plotlyjs="cdn")

    table = pd.DataFrame(kpis)
    table.to_csv(out / "comparaison_kpis.csv", encoding="utf-8-sig")
    with pd.option_context("display.width", 200, "display.max_columns", 10, "display.float_format", "{:,.2f}".format):
        print("\n", table)
    print(f"\nRésultats écrits dans {out.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
