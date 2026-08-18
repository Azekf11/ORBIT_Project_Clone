"""« Montre-moi les données dont l'agent disposait à CET instant » — priorité n°6.

    python3 -m backend.audit_des_sources --carte                    # hors ligne
    python3 -m backend.audit_des_sources --date 2024-01-01          # exige le réseau
    python3 -m backend.audit_des_sources --date 2024-01-01 --actif ETH-USD

**Le résultat inattendu de cet audit** : les entrées des agents ne sont pas
STOCKÉES (voir [`provenance.py`](provenance.py)), mais elles sont
**RECONSTRUCTIBLES** — et la reconstruction se PROUVE, ce qui la distingue
d'une plausible.

Deux preuves indépendantes, et il faut les deux :

1. **la covariance.** On refait la collecte de prix sur la fenêtre exacte
   (`rebalance_date − lookback_days` → `rebalance_date`), on recalcule
   Ledoit-Wolf, et on compare à la covariance STOCKÉE dans la campagne. Si
   elle coïncide, les prix reconstruits sont bien ceux qui ont servi ;
2. **les nombres que l'agent a CITÉS.** Les indicateurs recalculés doivent
   retrouver les valeurs qui apparaissent dans son raisonnement.

⚠️ **Pourquoi ce n'est PAS une fuite du futur.** Les prix historiques sont
immuables : la bougie du 2023-12-31 vaut aujourd'hui ce qu'elle valait à la
collecte. La fenêtre reconstruite s'arrête à `rebalance_date`, jamais après —
c'est le contrôle par la covariance qui le garantit, puisqu'une fenêtre
décalée d'un seul jour ne la reproduirait pas.

⚠️ **Ce module exige le réseau**, comme `download_usdt_archive`. Il n'a pas sa
place dans la suite de tests, qui est hors ligne par principe ; ses tests
couvrent la dérivation de fenêtre et la carte des sources, jamais les appels.
"""

from __future__ import annotations

import argparse
import re
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from . import ablation_agents as ablation
from . import black_litterman as bl
from .agents.indicators import compute_asset_indicators

# La carte des sources : ce qui se reconstruit, ce qui est perdu, et pourquoi.
# Écrite ici parce qu'elle est le résultat principal de l'audit — pas un
# commentaire, un tableau qu'on peut afficher et vérifier.
CARTE_DES_SOURCES: List[Dict[str, str]] = [
    {
        "source": "Prix Binance (BTC, ETH, SOL, XRP)",
        "etat": "RECONSTRUCTIBLE",
        "preuve": "la covariance recalculée reproduit celle stockée",
        "note": "les bougies passées sont immuables",
    },
    {
        "source": "Prix USDT (Kraken + archive Coinbase)",
        "etat": "RECONSTRUCTIBLE",
        "preuve": "idem — via l'archive locale au-delà de ~700 jours",
        "note": "l'archive est cross-validée contre Kraken avant écriture",
    },
    {
        "source": "Indicateurs par actif",
        "etat": "RECONSTRUCTIBLE",
        "preuve": "dérivés des prix par indicators.py, formule déterministe",
        "note": "retrouvent les nombres cités par les agents",
    },
    {
        "source": "Taux directeur FRED (FEDFUNDS)",
        "etat": "RECONSTRUCTIBLE",
        "preuve": "série historique, moyenne recalculée sur la fenêtre",
        "note": "clé FRED requise",
    },
    {
        "source": "Fear & Greed Index",
        "etat": "RECONSTRUCTIBLE",
        "preuve": "l'API rend l'historique complet (limit=0)",
        "note": "sans clé",
    },
    {
        "source": "Capitalisations boursières",
        "etat": "APPROXIMÉ",
        "preuve": "supply ACTUELLE × prix historique",
        "note": "déjà une approximation à la collecte — expérience 06",
    },
    {
        "source": "Titres RSS (Cointelegraph, BBC)",
        "etat": "PERDU",
        "preuve": "aucune archive, flux glissant",
        "note": "⚠ SANS EFFET sur le backtest : les RSS y sont DÉSACTIVÉS",
    },
]

# ⚠️ **Le seuil est CALIBRÉ par la mesure, pas choisi au goût.** Ce qu'il doit
# discriminer, c'est « la bonne fenêtre » de « une fenêtre décalée ». Mesuré
# sur la période 2024-10-27 :
#
#     décalage 0 j : 1,45e-05   ← la bonne fenêtre
#     décalage 1 j : 2,01e-02   ← 1 383 fois plus
#     décalage 2 j : 1,60e-02
#     décalage 5 j : 9,04e-03
#
# Trois ordres de grandeur séparent les deux régimes : 1e-3 tombe au milieu du
# fossé. Un seuil plus strict (1e-6, la première version) rejetait des
# reconstructions PARFAITES — les indicateurs y coïncidaient à la deuxième
# décimale — au motif que l'archive USDT, cross-validée à 30 bp, diffère d'une
# fraction de ce que la collecte avait lu.
SEUIL_PREUVE = 1e-3

_POURCENTS = re.compile(r"([-+]?\d+(?:[.,]\d+)?)\s*%")

# Les indicateurs qu'un agent peut citer, et leur clé dans `indicators.py`.
INDICATEURS_CITABLES = (
    "perf_7j_pct",
    "perf_30j_pct",
    "perf_90j_pct",
    "perf_fenetre_pct",
    "volatilite_annualisee_pct",
    "drawdown_actuel_pct",
    "max_drawdown_fenetre_pct",
    "position_dans_fenetre_pct",
    "ecart_moyenne_30j_pct",
)


def fenetre_de_la_periode(periode: Dict) -> Tuple[str, str]:
    """La fenêtre EXACTE que la collecte a utilisée.

    `run_agents` pose `start_date = as_of_date − lookback_days`. La redériver
    ici est le seul endroit où une erreur serait invisible : une fenêtre
    décalée produirait des indicateurs plausibles et faux. C'est le contrôle
    par la covariance qui l'attrape.
    """
    fin = periode["rebalance_date"]
    debut = (
        pd.Timestamp(fin) - pd.Timedelta(days=int(periode["lookback_days"]))
    ).strftime("%Y-%m-%d")
    return debut, fin


def reconstruire(periode: Dict, tickers: List[str]) -> Dict:
    """Refait la collecte de la fenêtre, et PROUVE qu'elle est la bonne."""
    from .noyau.optimiseur import prior_de_marche

    debut, fin = fenetre_de_la_periode(periode)
    prix = bl.fetch_all_prices(tickers, debut, fin, strict=True)

    # La preuve. `prior_de_marche` est le point UNIQUE de la convention
    # d'horizon du projet ; recalculer Ledoit-Wolf à la main ici produirait
    # une seconde implémentation, donc une divergence garantie un jour.
    cov, _ = prior_de_marche(
        prix, {t: 1.0 for t in tickers}, horizon_days=int(periode["horizon_days"])
    )
    stockee = pd.DataFrame(periode["bl_diagnostics"]["covariance"]).loc[tickers, tickers]
    ecart = float(np.max(np.abs(cov.loc[tickers, tickers].values - stockee.values)))
    echelle = float(np.max(np.abs(stockee.values)))
    return {
        "fenetre": (debut, fin),
        "prix": prix,
        "cotations": int(prix.shape[0]),
        "ecart_covariance_absolu": ecart,
        "ecart_covariance_relatif": ecart / echelle if echelle else float("inf"),
        "prouvee": (ecart / echelle if echelle else 1.0) < SEUIL_PREUVE,
    }


def verifier_les_citations(
    periode: Dict, ticker: str, indicateurs: Dict, force_relative: Optional[Dict] = None
) -> Dict:
    """Les nombres cités par l'agent, confrontés aux indicateurs RECALCULÉS.

    C'est ce que `provenance.py` ne pouvait pas faire : il constatait qu'un
    nombre est absent du dossier, sans pouvoir dire s'il était juste. Ici on
    peut — et la réponse compte, parce qu'un agent qui citerait des entrées
    fausses invaliderait sa vue sans que rien ne le signale.
    """
    spec = (periode.get("vues_par_specialiste") or {}).get(ticker) or {}
    texte = spec.get("raisonnement") or ""
    cites = [float(x.replace(",", ".")) for x in _POURCENTS.findall(texte)]

    # Ce que l'agent pouvait légitimement citer : ses entrées recalculées, et
    # ses propres sorties (vue agrégée, échantillons).
    candidats = {k: indicateurs[k] for k in INDICATEURS_CITABLES if k in indicateurs}
    # La force relative à BTC entre AUSSI dans l'invite de l'agent : l'omettre
    # classerait « orpheline » une valeur qu'il avait bel et bien sous les yeux.
    candidats.update(force_relative or {})
    sorties = {round(float(e), 2) for e in (spec.get("echantillons_pct") or [])}
    if spec.get("vue_pct") is not None:
        sorties.add(round(float(spec["vue_pct"]), 2))

    retrouves, orphelins = [], []
    for c in cites:
        # 0,05 point de tolérance : les agents citent à deux décimales.
        correspond = next(
            (nom for nom, v in candidats.items() if abs(v - c) < 0.05), None
        )
        if correspond:
            retrouves.append({"valeur": c, "indicateur": correspond})
        elif round(c, 2) in sorties:
            retrouves.append({"valeur": c, "indicateur": "sa propre vue / échantillon"})
        else:
            orphelins.append(c)

    return {
        "citees": cites,
        "retrouvees": retrouves,
        "orphelines": orphelins,
        "raisonnement": texte,
    }


def auditer_la_campagne(periodes: List[Dict], tickers: List[str]) -> Dict:
    """L'audit sur TOUTES les périodes — le chiffre qui répond à la revue.

    ⚠️ Aucune borne silencieuse : on parcourt les 31 périodes, et chaque échec
    de reconstruction est COMPTÉ. Un audit qui s'arrêterait aux premières
    réussites rendrait un taux flatteur et faux.
    """
    from .agents.indicators import compute_relative_strength

    prouvees, echouees = 0, []
    citees = retrouvees = orphelines = 0
    ecart_pire = 0.0
    for periode in periodes:
        try:
            r = reconstruire(periode, tickers)
        except Exception as exc:  # noqa: BLE001 — on COMPTE l'échec, on ne le masque pas
            echouees.append((periode["rebalance_date"], f"{type(exc).__name__}"))
            continue
        ecart_pire = max(ecart_pire, r["ecart_covariance_relatif"])
        if not r["prouvee"]:
            echouees.append((periode["rebalance_date"], f"{r['ecart_covariance_relatif']:.2e}"))
            continue
        prouvees += 1
        for t in tickers:
            ind = compute_asset_indicators(r["prix"][t])
            v = verifier_les_citations(
                periode, t, ind, compute_relative_strength(r["prix"], t)
            )
            citees += len(v["citees"])
            retrouvees += len(v["retrouvees"])
            orphelines += len(v["orphelines"])
    return {
        "periodes": len(periodes),
        "reconstructions_prouvees": prouvees,
        "echecs": echouees,
        "ecart_covariance_pire": ecart_pire,
        "nombres_cites": citees,
        "retrouves_dans_les_entrees": retrouvees,
        "orphelins": orphelines,
    }


def afficher_carte() -> None:
    print("CARTE DES SOURCES — ce qui se reconstruit après coup, et ce qui est perdu")
    print("=" * 78)
    for s in CARTE_DES_SOURCES:
        marque = {"RECONSTRUCTIBLE": "✓", "APPROXIMÉ": "~", "PERDU": "✗"}[s["etat"]]
        print(f"  {marque} {s['source']}")
        print(f"      état   : {s['etat']}")
        print(f"      preuve : {s['preuve']}")
        print(f"      note   : {s['note']}")
    perdus = [s for s in CARTE_DES_SOURCES if s["etat"] == "PERDU"]
    print(f"\n  {len(CARTE_DES_SOURCES) - len(perdus)} sources sur "
          f"{len(CARTE_DES_SOURCES)} se reconstruisent.")
    print("  ⚠ La seule PERDUE — les titres RSS — est DÉSACTIVÉE en backtest :")
    print("    pour les 31 périodes publiées, rien de ce que l'agent a vu n'est perdu.")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--date", help="date de rebalancement, ex. 2024-01-01")
    ap.add_argument("--actif", default="BTC-USD")
    ap.add_argument("--campagne", action="store_true",
                    help="auditer les 31 périodes — long, exige le réseau")
    ap.add_argument("--carte", action="store_true",
                    help="la carte des sources, sans aucun appel réseau")
    a = ap.parse_args(argv)

    if a.campagne:
        periodes = ablation.charger_bras_c()
        if not periodes:
            print("La campagne du bras C est absente.")
            return 1
        tickers = list(periodes[0]["bl_diagnostics"]["per_asset"].keys())
        c = auditer_la_campagne(periodes, tickers)
        print("AUDIT DES SOURCES — campagne complète")
        print("=" * 78)
        print(f"  reconstructions PROUVÉES : "
              f"{c['reconstructions_prouvees']}/{c['periodes']} périodes")
        print(f"  pire écart de covariance : {c['ecart_covariance_pire']:.2e} "
              f"(seuil {SEUIL_PREUVE:.0e})")
        for d, e in c["echecs"]:
            print(f"    ✗ {d} : {e}")
        print(f"\n  nombres cités par les agents : {c['nombres_cites']}")
        print(f"  retrouvés dans leurs ENTRÉES : {c['retrouves_dans_les_entrees']}")
        print(f"  orphelins                    : {c['orphelins']}")
        return 0

    if a.carte or not a.date:
        afficher_carte()
        if not a.date:
            print("\n  (--date <AAAA-MM-JJ> pour reconstruire une période — exige le réseau)")
        return 0

    periodes = ablation.charger_bras_c()
    if not periodes:
        print("La campagne du bras C est absente : rien à auditer.")
        return 1
    periode = next((p for p in periodes if p["rebalance_date"] == a.date), None)
    if periode is None:
        print(f"Aucune période au {a.date}. Disponibles : "
              f"{periodes[0]['rebalance_date']} → {periodes[-1]['rebalance_date']}")
        return 1
    tickers = list(periode["bl_diagnostics"]["per_asset"].keys())
    if a.actif not in tickers:
        print(f"Actif inconnu : {a.actif}. Univers : {tickers}")
        return 1

    print(f"AUDIT DES SOURCES — {a.date}")
    print("=" * 78)
    r = reconstruire(periode, tickers)
    debut, fin = r["fenetre"]
    print(f"  Fenêtre reconstruite : {debut} → {fin}  ({r['cotations']} cotations)")
    print(f"  Écart à la covariance STOCKÉE : {r['ecart_covariance_absolu']:.3e} "
          f"absolu · {r['ecart_covariance_relatif']:.3e} relatif")
    if not r["prouvee"]:
        print("  ✗ NON PROUVÉE — les prix reconstruits ne sont pas ceux de la "
              "collecte. Aucun indicateur ne sera affiché : ils seraient "
              "plausibles et faux.")
        return 1
    print("  ✓ PROUVÉE — ces prix SONT ceux qui ont servi.\n")

    ind = compute_asset_indicators(r["prix"][a.actif])
    print(f"  CE QUE L'AGENT {a.actif} AVAIT SOUS LES YEUX")
    for k in INDICATEURS_CITABLES:
        if k in ind:
            print(f"      {k:30} {ind[k]:+9.2f}")
    print(f"      {'prix_actuel':30} {ind['prix_actuel']:+9.2f}")

    ctx = bl.fetch_news_context(strict=False, start_date=debut, end_date=fin)
    print("\n  LE CONTEXTE MACRO qu'il a reçu (RSS désactivés en backtest)")
    for ligne in (ctx or "(vide)").strip().splitlines():
        if ligne.strip():
            print(f"      {ligne.strip()}")

    from .agents.indicators import compute_relative_strength

    v = verifier_les_citations(
        periode, a.actif, ind, compute_relative_strength(r["prix"], a.actif)
    )
    print("\n  SES CITATIONS, CONFRONTÉES AUX ENTRÉES RECALCULÉES")
    for x in v["retrouvees"]:
        print(f"      ✓ {x['valeur']:>8.2f} %  ←  {x['indicateur']}")
    for x in v["orphelines"]:
        print(f"      ? {x:>8.2f} %  ←  aucune entrée ni sortie connue")
    if not v["orphelines"] and v["citees"]:
        print("      → toutes les valeurs citées sont retrouvées : l'agent a "
              "rapporté ses entrées fidèlement.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
