"""
Recalcule le diagnostic Black-Litterman (prior / vue / posterior par actif)
à partir d'un rapport d'agents DEJA produit, et le réinjecte dedans.

Pourquoi ce script existe : le diagnostic est une sortie purement
mathématique de l'optimiseur. Les vues et les confiances étant déjà
stockées dans agents_report.json, on peut le régénérer sans refaire
travailler le moindre modèle de langage — donc sans consommer un seul
appel du quota journalier. Utile après une modification de l'optimiseur,
ou pour enrichir un rapport produit avant l'ajout du diagnostic.

Usage : python3 -m backend.refresh_bl_diagnostics
"""

import json
import os
import sys

# La racine du DÉPÔT, jamais le dossier de ce fichier : les données
# vivent à la racine et le code dans backend/. Voir backend/chemins.py.
from .chemins import RACINE_PROJET as PROJECT_DIR

sys.path.insert(0, PROJECT_DIR)

import pandas as pd

from . import black_litterman as bl

REPORT = os.path.join(PROJECT_DIR, "agents_report.json")


def main() -> None:
    # ⚠️ Au niveau du module, ce `chdir` déplaçait le répertoire courant du
    # PROCESSUS pour quiconque importait ce fichier. Il reste utile ici — le
    # moteur porte encore des chemins relatifs — mais il n'est plus subi.
    os.chdir(PROJECT_DIR)
    if not os.path.exists(REPORT):
        raise SystemExit(f"{REPORT} absent : lance d'abord `python3 -m backend.agents.run_agents`.")

    with open(REPORT) as f:
        report = json.load(f)

    views = report.get("vues_consolidees") or {}
    if not views:
        raise SystemExit("Le rapport ne contient aucune vue consolidée : rien à recalculer.")

    tickers = report["tickers"]
    as_of = report["date_analyse"]
    start = report["fenetre_debut"]

    print(f"[Diagnostic] Prix réels {start} -> {as_of} (aucun appel de modèle)...")
    prices = bl.fetch_all_prices(tickers, start, as_of, strict=True)

    # Même choix qu'à la collecte : capitalisation estimée à la date testée
    # en backtest, capitalisation du jour en mode live.
    if report["mode"] == "backtest":
        market_caps = bl.fetch_market_caps_coingecko_historical(tickers, prices.iloc[0].to_dict())
    else:
        market_caps = bl.fetch_market_caps_coingecko(tickers)

    # Conversion d'unité : les agents raisonnent en POINTS de pourcentage,
    # l'optimiseur attend des décimaux.
    state = {
        "price_history": prices,
        "market_caps": market_caps,
        "ai_views": {t: v["vue_pct"] / 100.0 for t, v in views.items()},
        "ai_confidences": {t: v["confiance"] for t, v in views.items()},
        # Horizon transmis : c'est lui qui cale TOUT le modèle (covariance,
        # prior, posterior) sur la même échelle que les vues.
        "prediction_horizon_days": report["horizon_jours"],
    }
    result = bl.optimizer_node(state)
    if result.get("error"):
        raise SystemExit(f"Optimiseur en échec : {result['error']}")

    # SECOND scénario, à titre de COMPARAISON HISTORIQUE : le même calcul
    # sans horizon, c'est-à-dire avec le prior annualisé de l'ancien modèle.
    # Il n'est plus la référence — le modèle vit désormais à l'horizon des
    # vues — mais le garder permet de montrer, chiffres à l'appui, ce que le
    # défaut d'échelle faisait à l'allocation. C'est plus convaincant qu'un
    # paragraphe d'explication.
    state_legacy = {k: v for k, v in state.items() if k != "prediction_horizon_days"}
    result_legacy = bl.optimizer_node(state_legacy)

    report["bl_diagnostics"] = result["bl_diagnostics"]
    report["allocation"] = result["final_weights"]
    if not result_legacy.get("error"):
        report["bl_diagnostics_legacy_annualized"] = result_legacy["bl_diagnostics"]
        report["allocation_legacy_annualized"] = result_legacy["final_weights"]
    report["diagnostics_recalcules_le"] = pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S")

    tmp = REPORT + ".tmp"
    with open(tmp, "w") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    os.replace(tmp, REPORT)

    print(f"[Diagnostic] Ecrit dans {REPORT}\n")
    print(f"{'Actif':<10} {'Prior':>9} {'Vue IA':>9} {'Posterior':>10} {'Ecart':>9} {'Confiance':>10}")
    print("-" * 60)
    for t, d in result["bl_diagnostics"]["per_asset"].items():
        print(f"{t:<10} {d['prior']*100:>8.2f}% {d['view']*100:>8.2f}% "
              f"{d['posterior']*100:>9.2f}% {d['shift']*100:>+8.2f}% {d['confidence']:>10.2f}")


if __name__ == "__main__":
    main()
