"""
================================================================================
POINT D'ENTREE DU SYSTEME MULTI-AGENTS — agents/run_agents.py
================================================================================

Lance toute la chaîne d'agents et écrit agents_report.json, le rapport que
consomment ensuite l'API (api.py), le dashboard web et l'app iOS.

Usage :
    python -m agents.run_agents                    # mode live (aujourd'hui), Gemini
    python -m agents.run_agents --mode backtest --date 2025-06-01
    python -m agents.run_agents --horizon 30 --lookback 180

Mode LIVE (défaut) : on analyse la situation d'aujourd'hui. Personne ne
connaît le futur, donc Gemini est utilisé pour tout — c'est le modèle le
plus capable disponible ici.

Mode BACKTEST : on rejoue une date passée. Les vues repassent
obligatoirement par Llama (coupure fin 2023), sinon le test serait faussé
par ce que Gemini sait déjà de cette période. Le système refuse de
contourner cette règle (voir ProviderPolicy dans agents/config.py).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

# Le contrôle d'environnement (preflight.exiger) tourne dans agents/__init__,
# donc AVANT ce module : ici, pandas est déjà garanti importable — ou le
# processus s'est arrêté avec le diagnostic complet.
import pandas as pd

from . import progress
from .config import (
    AGENTS_REPORT_FILE,
    MAX_CONCURRENT_AGENTS,
    MODE_BACKTEST,
    MODE_LIVE,
    N_SAMPLES_PER_ASSET,
    PROJECT_DIR,
    ProviderPolicy,
)
from .graph import build_agents_graph
from .llm import CALL_LOG, DailyQuotaExceeded, describe_providers

if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

from .. import black_litterman as bl  # noqa: E402

# Fenêtre d'historique donnée aux agents, et horizon de leurs prédictions.
# Mêmes valeurs que le backtest du pipeline principal, pour que les vues des
# agents soient directement comparables à celles déjà collectées.
DEFAULT_LOOKBACK_DAYS = bl.BACKTEST_LOOKBACK_DAYS       # 180
DEFAULT_HORIZON_DAYS = bl.BACKTEST_REBALANCE_FREQUENCY_DAYS  # 30

BACKTEST_RESULTS_FILE = os.path.join(PROJECT_DIR, "backtest_results.json")


def _load_backtest_results():
    """Charge les résultats du backtest s'ils existent (pour l'analyste de résultats)."""
    if not os.path.exists(BACKTEST_RESULTS_FILE):
        return None
    with open(BACKTEST_RESULTS_FILE) as f:
        return json.load(f)


def _distribution(tickers: list[str]) -> list[dict]:
    """Qui travaille, dans quel ordre, et sous quel rôle.

    L'ordre est celui du graphe, pas alphabétique : c'est lui qui donne à
    l'interface la mise en scène — on lit le pipeline de gauche à droite.
    """
    # ⚠️ `nom` et `role` sont des IDENTIFIANTS — le graphe, le journal et le
    # monde en pixel art s'y accrochent, et les traduire casserait le lien
    # entre un nœud et son personnage. Seul `libelle` est du TEXTE AFFICHÉ, et
    # il est en anglais depuis que le site l'est : c'est le seul endroit qui le
    # produit, donc traduire côté web imposerait un dictionnaire de chaînes
    # exactes pour un gain nul.
    return (
        [{"nom": "collecte", "role": "donnees", "libelle": "Data"},
         {"nom": "macro", "role": "macro", "libelle": "Macro"}]
        + [{"nom": t, "role": "specialiste", "libelle": t.replace("-USD", "")}
           for t in tickers]
        + [{"nom": "mere", "role": "arbitre", "libelle": "Arbiter"},
           {"nom": "optimiseur", "role": "maths", "libelle": "Black-Litterman"},
           {"nom": "auditeur_donnees", "role": "auditeur", "libelle": "Data audit"},
           {"nom": "auditeur_calculs", "role": "auditeur", "libelle": "Math audit"},
           {"nom": "analyste_resultats", "role": "auditeur", "libelle": "Backtest read"}]
    )


def run(
    *,
    mode: str = MODE_LIVE,
    as_of_date: str | None = None,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
    horizon_days: int = DEFAULT_HORIZON_DAYS,
    journal: bool = False,
    abandon_si_un_specialiste_echoue: bool = False,
    rapport_sur_disque: bool = True,
) -> dict:
    """Exécute la chaîne complète et renvoie le rapport (également écrit sur disque).

    `abandon_si_un_specialiste_echoue` est réservé à la COLLECTE de backtest,
    et il est désactivé par défaut pour que le mode live garde son
    comportement tolérant — un agent tombé y est une information à montrer,
    pas une raison d'arrêter. Voir `build_agents_graph`.

    `rapport_sur_disque=False` est lui aussi réservé à la collecte, et il
    protège les trois horloges. `agents_report.json` est VERSIONNÉ et c'est
    LE rapport que servent l'API, le web et l'app — l'horloge des « vues ».
    Une campagne de backtest qui l'écraserait 31 fois laisserait à la fin un
    rapport de backtest daté d'une période passée, servi au produit comme si
    c'étaient les vues courantes : une recommandation en euros calculée sur
    des opinions de 2026-06 présentées comme fraîches. La collecte consomme
    le dictionnaire RENVOYÉ ; elle n'a aucun besoin du fichier.
    """
    policy = ProviderPolicy(mode)

    # En live, la dernière bougie journalière complète est celle d'hier :
    # demander aujourd'hui renverrait une bougie encore en cours.
    as_of_date = as_of_date or (pd.Timestamp.today() - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    start_date = (pd.Timestamp(as_of_date) - pd.Timedelta(days=lookback_days)).strftime("%Y-%m-%d")

    if mode == MODE_BACKTEST and pd.Timestamp(as_of_date) < pd.Timestamp(bl.BACKTEST_VALID_START_DATE):
        raise ValueError(
            f"Date de backtest {as_of_date} antérieure à {bl.BACKTEST_VALID_START_DATE} : "
            "Llama a une coupure de connaissances fin 2023, une date plus ancienne "
            "risquerait une fuite du futur."
        )

    providers = describe_providers(policy)
    print("=" * 78)
    print(f"SYSTEME MULTI-AGENTS — mode {mode.upper()}")
    print("=" * 78)
    print(f"  Date d'analyse       : {as_of_date}")
    print(f"  Fenêtre observée     : {start_date} -> {as_of_date} ({lookback_days} jours)")
    print(f"  Horizon de prédiction: {horizon_days} jours")
    print(f"  Modèle des vues      : {providers['modele_vues']}")
    print(f"  Modèle des auditeurs : {providers['modele_audit']}")
    print(f"  Echantillons par actif: {N_SAMPLES_PER_ASSET} (la dispersion donne la confiance)")

    # Le parallélisme des cinq agents d'actif est borné par le fournisseur qui
    # produit les VUES — celui dont la limite de débit est réellement en jeu.
    # En backtest c'est Groq, qui plafonne à un agent à la fois : cinq prompts
    # de 180 jours de marché lancés ensemble font sauter sa limite de tokens
    # par minute, et une période perdue coûte plus cher que quelques minutes
    # de sérialisation. Voir MAX_CONCURRENT_AGENTS dans config.py.
    fournisseur_des_vues = policy.provider_for(produces_views=True)
    concurrence = MAX_CONCURRENT_AGENTS.get(fournisseur_des_vues, 1)
    print(f"  Agents simultanés    : {concurrence} ({fournisseur_des_vues})")
    print("=" * 78)

    if abandon_si_un_specialiste_echoue:
        print("  Abandon anticipé    : oui — une période sans les cinq "
              "spécialistes serait rejetée, autant ne pas la payer.")
    app = build_agents_graph(
        policy, abandon_si_un_specialiste_echoue=abandon_si_un_specialiste_echoue)
    started = time.monotonic()

    # Le journal de progression est déclaré AVANT l'exécution, avec toute la
    # distribution : l'interface peut alors dessiner les dix agents dès la
    # première image, en attente. Les faire apparaître au fur et à mesure
    # empêcherait de voir qui manque — or c'est exactement ce qu'on veut
    # savoir quand une chaîne se dégrade.
    if journal:
        progress.activer(mode=mode, agents=_distribution(bl.TICKERS))

    try:
        final_state = app.invoke(
            {
                "mode": mode,
                "as_of_date": as_of_date,
                "start_date": start_date,
                "horizon_days": horizon_days,
                "tickers": bl.TICKERS,
                "backtest_results": _load_backtest_results(),
                "asset_reports": [],
                "audits": [],
                "errors": [],
            },
            config={"max_concurrency": concurrence},
        )
    except Exception:
        # Le journal doit refléter l'arrêt, sinon l'interface laisse des
        # personnages éternellement au travail sur un état qui n'existe plus.
        progress.clore(reussi=False)
        raise
    progress.clore(reussi=not final_state.get("errors"))

    duration = time.monotonic() - started

    # ------------------------------------------------------------------
    # Assemblage du rapport
    # ------------------------------------------------------------------
    ordre = {t: i for i, t in enumerate(bl.TICKERS)}
    asset_reports = sorted(final_state.get("asset_reports", []), key=lambda r: ordre.get(r.ticker, 99))
    decision = final_state.get("chief_decision")

    report = {
        "genere_le": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S"),
        "mode": mode,
        "date_analyse": as_of_date,
        "fenetre_debut": start_date,
        "horizon_jours": horizon_days,
        "lookback_jours": lookback_days,
        "tickers": bl.TICKERS,
        "fournisseurs": providers,
        "duree_execution_s": round(duration, 1),

        "macro": final_state["macro"].model_dump() if final_state.get("macro") else None,
        "agents_actifs": [r.model_dump() for r in asset_reports],
        "agent_mere": decision.model_dump() if decision else None,
        "vues_consolidees": final_state.get("consolidated_views", {}),
        "allocation": final_state.get("weights", {}),
        # prior / vue / posterior par actif : le modèle Black-Litterman rendu
        # lisible, consommé par le graphique central du dashboard.
        "bl_diagnostics": final_state.get("bl_diagnostics"),
        "audits": final_state.get("audits", []),
        "erreurs": final_state.get("errors", []),

        # Journal complet : qui a appelé quel modèle, combien de fois,
        # avec quel résultat. C'est la traçabilité de la chaîne de décision.
        "journal_appels": CALL_LOG,
        "n_appels_llm": len(CALL_LOG),
    }

    # Ecriture atomique : l'API peut lire ce fichier à tout moment sans
    # jamais tomber sur une version à moitié écrite.
    if rapport_sur_disque:
        tmp = AGENTS_REPORT_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        os.replace(tmp, AGENTS_REPORT_FILE)

    # ------------------------------------------------------------------
    # Résumé console
    # ------------------------------------------------------------------
    print("\n" + "=" * 78)
    print("ALLOCATION RECOMMANDEE PAR LA CHAINE D'AGENTS")
    print("=" * 78)
    for ticker, weight in (final_state.get("weights") or {}).items():
        vue = final_state.get("consolidated_views", {}).get(ticker, {})
        print(f"  {ticker:10s} : {weight * 100:6.2f}%   "
              f"(vue retenue {vue.get('vue_pct', 0):+7.2f}%, confiance {vue.get('confiance', 0):.2f})")
    for audit in final_state.get("audits", []):
        verdict = audit["rapport"].get("verdict") or audit["rapport"].get("verdict_global", "")
        print(f"  [{audit['titre']}] {verdict}")
    if final_state.get("errors"):
        print(f"\n  Erreurs rencontrées : {final_state['errors']}")
    print("=" * 78)
    if rapport_sur_disque:
        print(f"Rapport écrit : {AGENTS_REPORT_FILE}")
    else:
        print("Rapport renvoyé à l'appelant, PAS écrit sur disque : "
              "agents_report.json reste le rapport live du produit.")
    print(f"{len(CALL_LOG)} appels de modèle, {duration:.0f}s au total.")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Chaîne multi-agents de gestion de portefeuille crypto.")
    parser.add_argument("--mode", choices=[MODE_LIVE, MODE_BACKTEST], default=MODE_LIVE,
                        help="live = analyse d'aujourd'hui (Gemini) ; backtest = date passée (Llama obligatoire).")
    parser.add_argument("--date", default=None, help="Date d'analyse YYYY-MM-DD (défaut : hier).")
    parser.add_argument("--lookback", type=int, default=DEFAULT_LOOKBACK_DAYS,
                        help=f"Jours d'historique donnés aux agents (défaut : {DEFAULT_LOOKBACK_DAYS}).")
    parser.add_argument("--horizon", type=int, default=DEFAULT_HORIZON_DAYS,
                        help=f"Horizon de prédiction en jours (défaut : {DEFAULT_HORIZON_DAYS}).")
    parser.add_argument("--journal", action="store_true",
                        help="Écrit agents_run_progress.json pendant l'exécution, "
                             "pour que l'interface montre les agents au travail.")
    args = parser.parse_args()

    try:
        run(mode=args.mode, as_of_date=args.date,
            lookback_days=args.lookback, horizon_days=args.horizon,
            journal=args.journal)
    except DailyQuotaExceeded as exc:
        print(f"\n[ARRET] {exc}")
        print("Le quota journalier du fournisseur est épuisé. Relance demain, ou bascule "
              "de fournisseur si le mode le permet (voir agents/config.py).")
        sys.exit(2)
    except KeyboardInterrupt:
        print("\n[ARRET] Interrompu au clavier. Le journal de progression, s'il "
              "était actif, a été clos proprement.")
        sys.exit(130)
    except Exception as exc:  # noqa: BLE001 — dernier recours du point d'entrée CLI
        # Une trace de vingt lignes pour « le réseau ne répond pas » fait
        # chercher un bug dans le code alors que la cause est ailleurs. Le
        # message compact nomme le type et la cause ; la trace complète reste
        # disponible sur demande, pour les vrais bugs.
        print(f"\n[ECHEC] {type(exc).__name__}: {exc}", file=sys.stderr)
        cause = str(exc).lower()
        if "binance" in cause or "kraken" in cause or "coingecko" in cause \
                or "connection" in cause or "timeout" in cause:
            print("La chaîne s'est arrêtée à la récupération des données de "
                  "marché : vérifier la connexion réseau (et un éventuel "
                  "pare-feu ou proxy). Aucun quota de modèle n'a été consommé "
                  "si l'échec précède le premier agent.", file=sys.stderr)
        print("Trace complète : relancer avec AGENTS_TRACE=1", file=sys.stderr)
        if os.environ.get("AGENTS_TRACE"):
            raise
        sys.exit(1)


if __name__ == "__main__":
    main()
