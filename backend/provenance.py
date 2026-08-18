"""D'un poids final jusqu'à la donnée qui l'a produit — priorité n°1 de la revue.

    python3 -m backend.provenance --date 2024-01-01 --actif BTC-USD
    python3 -m backend.provenance --couverture     # les 155 couples d'un coup

**La question de la revue** : *« remonter d'un poids final jusqu'à la donnée
horodatée qui l'a produit »*. Ce module répond en construisant la chaîne de
possession complète, maillon par maillon, et — c'est le point — **en nommant
précisément où elle casse**.

La réponse courte, que la mesure établit et que ce module rend rejouable :

    poids ← optimiseur ← posterior ← prior + vue + confiance
          ← arbitrage de l'agent mère ← échantillons du spécialiste
          ← ✗ ENTRÉES DE L'AGENT — non stockées
          ← ✗ prix — non stockés

**Tout l'aval est reproductible au bit près ; tout l'amont est perdu.** Ce
n'est pas une opinion : `verifier_la_chaine` rejoue l'aval et rend l'écart au
poids stocké (0,00e+00 sur les 31 périodes), et `citations_non_reproductibles`
extrait les nombres que l'agent cite DANS SON PROPRE RAISONNEMENT pour montrer
que le dossier ne les contient pas.

⚠️ **Ce module n'affirme jamais qu'un nombre cité est FAUX.** Un écart entre ce
que l'agent dit et ce que le dossier garde peut venir de deux estimateurs
différents — c'est le cas documenté de la volatilité, brute ×√365 chez l'agent
contre Ledoit-Wolf chez le modèle. Il dit seulement : *cette valeur n'est pas
reproductible depuis le dossier*, ce qui est exactement le trou de provenance.
"""

from __future__ import annotations

import argparse
import re
from typing import Dict, List, Optional

import numpy as np

from . import ablation_agents as ablation
from .hyperparam_sensitivity import allocation
from .noyau.config import CRYPTO_DAYS_PER_YEAR

# Un maillon de la chaîne : ce qu'il porte, et s'il est conservé.
STOCKE = "stocké"
DEDUIT = "déduit du dossier"
PERDU = "PERDU — non stocké"


def _periode(periodes: List[Dict], date: str) -> Optional[Dict]:
    return next((p for p in periodes if p["rebalance_date"] == date), None)


# =============================================================================
# L'aval : du poids jusqu'aux échantillons du modèle
# =============================================================================

def verifier_la_chaine(periode: Dict, tickers: List[str]) -> Dict:
    """Rejoue l'aval et rend l'écart au poids STOCKÉ.

    C'est la preuve que la trace décrit le vrai calcul, et pas une
    reconstruction plausible. Sans elle, tout ce qui suit serait une
    illustration.
    """
    caps, cov, delta = ablation.entrees_du_modele(periode, tickers)
    rejoue = allocation(
        caps, cov,
        {t: float(periode["ai_views"][t]) for t in tickers},
        {t: float(periode["ai_confidences"][t]) for t in tickers},
        delta,
    )
    stocke = periode["weights"]
    return {
        "poids_rejoues": {t: rejoue.get(t, 0.0) for t in tickers},
        "ecart_max": max(abs(rejoue.get(t, 0.0) - stocke.get(t, 0.0)) for t in tickers),
    }


def chaine_de_possession(periode: Dict, ticker: str, tickers: List[str]) -> List[Dict]:
    """Les maillons, du poids final vers l'amont — chacun avec son état."""
    diag = periode["bl_diagnostics"]
    pa = diag["per_asset"][ticker]
    spec = (periode.get("vues_par_specialiste") or {}).get(ticker) or {}
    arb = (periode.get("arbitrage_agent_mere") or {}).get(ticker) or {}
    fournisseurs = periode.get("fournisseurs") or {}

    return [
        {
            "maillon": "1. Poids final",
            "etat": STOCKE,
            "valeur": f"{periode['weights'].get(ticker, 0.0):.6f}",
            "produit_par": "max_sharpe long-only, bornes (0,1) — USDT plafonné",
        },
        {
            "maillon": "2. Rendement posterior",
            "etat": STOCKE,
            "valeur": f"{pa['posterior']:+.6f}",
            "produit_par": "Black-Litterman, Ω d'Idzorek",
        },
        {
            "maillon": "3. Prior d'équilibre",
            "etat": STOCKE,
            "valeur": f"{pa['prior']:+.6f}",
            "produit_par": (
                f"π = δ·Σ·w_marché, δ = {diag['risk_aversion_delta']}, "
                f"capitalisation {pa['market_cap']:.4g}"
            ),
        },
        {
            "maillon": "4. Covariance (diagonale)",
            "etat": STOCKE,
            "valeur": f"σ = {pa['volatility']:.6f} à l'horizon {diag['horizon_days']} j",
            "produit_par": "Ledoit-Wolf sur la fenêtre de lookback",
        },
        {
            "maillon": "5. Vue retenue",
            "etat": STOCKE,
            "valeur": f"{pa['view']:+.6f} · confiance {pa['confidence']:.4f}",
            "produit_par": arb.get("source") or "arbitrage de l'agent mère",
        },
        {
            "maillon": "6. Vue du spécialiste (avant arbitrage)",
            "etat": STOCKE if spec else PERDU,
            "valeur": (
                f"{spec.get('vue_pct')} pts · dispersion {spec.get('dispersion_pct')} "
                f"· atténuation {arb.get('attenuation')}"
                if spec else "—"
            ),
            "produit_par": spec.get("modele") or "—",
        },
        {
            "maillon": "7. Échantillons bruts du modèle",
            "etat": STOCKE if spec.get("echantillons_pct") else PERDU,
            "valeur": str(spec.get("echantillons_pct") or "—"),
            "produit_par": (
                f"{spec.get('n_echantillons_reussis')} appels réussis, "
                f"mode {fournisseurs.get('mode')}"
            ),
        },
        {
            "maillon": "8. ENTRÉES de l'agent (indicateurs, note macro)",
            "etat": PERDU,
            "valeur": "—",
            "produit_par": (
                "indicators.py sur les prix — RECALCULABLE en théorie, "
                "mais les prix de la période ne sont pas stockés"
            ),
        },
        {
            "maillon": "9. Prix horodatés",
            "etat": PERDU,
            "valeur": "—",
            "produit_par": (
                "Binance/Kraken à la date de collecte — le dossier ne garde "
                "que la covariance qui en dérive"
            ),
        },
    ]


# =============================================================================
# L'amont : ce que l'agent CITE, et que le dossier ne contient pas
# =============================================================================

_POURCENTS = re.compile(r"([-+]?\d+(?:[.,]\d+)?)\s*%")


def citations_non_reproductibles(
    periode: Dict, ticker: str
) -> Dict:
    """Les nombres cités par l'agent, confrontés à ce que le dossier garde.

    ⚠️ **Aucune de ces lignes ne dit qu'un nombre est FAUX.** Elle dit qu'il
    n'est pas reproductible depuis le dossier — ce qui est précisément le trou
    de provenance que la revue demande de chiffrer. Le cas connu : l'agent
    calcule une volatilité brute ×√365 sur sa propre fenêtre, le modèle garde
    une Ledoit-Wolf à l'horizon. Deux estimateurs, un seul conservé.
    """
    spec = (periode.get("vues_par_specialiste") or {}).get(ticker) or {}
    texte = spec.get("raisonnement") or ""
    cites = [float(x.replace(",", ".")) for x in _POURCENTS.findall(texte)]

    diag = periode["bl_diagnostics"]
    pa = diag["per_asset"][ticker]
    horizon = diag["horizon_days"] or CRYPTO_DAYS_PER_YEAR
    # La seule grandeur du dossier qui soit de même NATURE qu'une volatilité
    # annualisée citée par l'agent — ramenée à la même échelle pour être
    # comparable. Sous hypothèse de rendements indépendants, σ_an = σ_h·√(365/h).
    vol_annualisee = float(pa["volatility"]) * float(np.sqrt(CRYPTO_DAYS_PER_YEAR / horizon))

    # ⚠️ Ce qui est rattachable au dossier, c'est la SORTIE de l'agent : sa vue
    # agrégée ET ses échantillons bruts. Ne compter que la vue sur-affirmerait
    # — sur le couple (2024-01-01, BTC) l'agent écrit « 2 % », qui n'est pas
    # sa vue (1,667) mais l'un de ses trois échantillons [1, 2, 2], donc bel et
    # bien présent au dossier. Un traceur qui le classerait « non
    # reproductible » gonflerait le trou qu'il est censé mesurer.
    vue_pts = spec.get("vue_pct")
    reproductibles = set()
    if vue_pts is not None:
        reproductibles.add(round(float(vue_pts), 2))
    for e in spec.get("echantillons_pct") or []:
        reproductibles.add(round(float(e), 2))

    return {
        "citees": cites,
        "vue_du_specialiste_pts": vue_pts,
        "volatilite_du_dossier_annualisee_pct": round(vol_annualisee * 100, 2),
        "non_reproductibles": [c for c in cites if round(c, 2) not in reproductibles],
        "raisonnement": texte,
    }


# =============================================================================
# Couverture — les 155 couples d'un coup
# =============================================================================

def couverture(periodes: List[Dict], tickers: List[str]) -> Dict:
    """Combien de couples (période, actif) ont une trace COMPLÈTE jusqu'où ?"""
    total = 0
    avec_echantillons = 0
    avec_raisonnement = 0
    citations = 0
    citations_non_repro = 0
    ecart_max = 0.0

    for periode in periodes:
        ecart_max = max(ecart_max, verifier_la_chaine(periode, tickers)["ecart_max"])
        for t in tickers:
            total += 1
            spec = (periode.get("vues_par_specialiste") or {}).get(t) or {}
            if spec.get("echantillons_pct"):
                avec_echantillons += 1
            if spec.get("raisonnement"):
                avec_raisonnement += 1
                c = citations_non_reproductibles(periode, t)
                citations += len(c["citees"])
                citations_non_repro += len(c["non_reproductibles"])

    return {
        "couples": total,
        "aval_rejoue_ecart_max": ecart_max,
        "avec_echantillons_bruts": avec_echantillons,
        "avec_raisonnement": avec_raisonnement,
        "nombres_cites_par_les_agents": citations,
        "dont_non_reproductibles_depuis_le_dossier": citations_non_repro,
        # Les deux maillons amont sont perdus pour TOUS les couples : ce n'est
        # pas une lacune partielle, c'est une propriété du format de collecte.
        "avec_entrees_dagent": 0,
        "avec_prix_horodates": 0,
    }


# =============================================================================
# Affichage
# =============================================================================

def afficher_trace(periode: Dict, ticker: str, tickers: List[str]) -> None:
    print(f"\nTRACE — {ticker} au {periode['rebalance_date']}")
    print("=" * 72)
    ctrl = verifier_la_chaine(periode, tickers)
    print(f"Contrôle : l'aval rejoué s'écarte du poids stocké de "
          f"{ctrl['ecart_max']:.2e}")
    if ctrl["ecart_max"] >= 1e-9:
        print("  ⚠ l'aval ne se reproduit PAS : la trace ci-dessous serait "
              "une reconstruction, pas une preuve.")
    print()

    for m in chaine_de_possession(periode, ticker, tickers):
        marque = "✗" if m["etat"] == PERDU else "✓"
        print(f"  {marque} {m['maillon']}")
        print(f"      état    : {m['etat']}")
        if m["valeur"] != "—":
            print(f"      valeur  : {m['valeur']}")
        print(f"      produit : {m['produit_par']}")

    c = citations_non_reproductibles(periode, ticker)
    if c["raisonnement"]:
        print("\n  CE QUE L'AGENT A ÉCRIT, ET CE QUE LE DOSSIER PEUT VÉRIFIER")
        print(f"      nombres cités              : {c['citees']}")
        print(f"      sa vue (sortie, vérifiable): {c['vue_du_specialiste_pts']} pts")
        print(f"      volatilité du dossier      : "
              f"{c['volatilite_du_dossier_annualisee_pct']} % annualisée")
        print(f"      NON reproductibles         : {c['non_reproductibles']}")
        print("      → ce sont des ENTRÉES de l'agent. Le dossier garde ce que le")
        print("        MODÈLE a utilisé, jamais ce que l'AGENT a lu.")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--date", help="date de rebalancement, ex. 2024-01-01")
    ap.add_argument("--actif", default="BTC-USD")
    ap.add_argument("--couverture", action="store_true",
                    help="l'état de la provenance sur tous les couples")
    a = ap.parse_args(argv)

    periodes = ablation.charger_bras_c()
    if not periodes:
        print("La campagne du bras C est absente : rien à tracer.")
        return 1
    resultats = ablation._charger(ablation.RESULTS_FILE, "Les résultats publiés")
    tickers = list(resultats["tickers"])

    if a.couverture or not a.date:
        cov = couverture(periodes, tickers)
        print("PROVENANCE — état sur la campagne complète")
        print("=" * 72)
        print(f"  couples (période × actif)            : {cov['couples']}")
        print(f"  aval rejoué, écart max aux poids     : "
              f"{cov['aval_rejoue_ecart_max']:.2e}")
        print(f"  avec échantillons bruts du modèle    : "
              f"{cov['avec_echantillons_bruts']}/{cov['couples']}")
        print(f"  avec le raisonnement de l'agent      : "
              f"{cov['avec_raisonnement']}/{cov['couples']}")
        print(f"  avec les ENTRÉES de l'agent          : "
              f"{cov['avec_entrees_dagent']}/{cov['couples']}  ← le trou")
        print(f"  avec les prix horodatés              : "
              f"{cov['avec_prix_horodates']}/{cov['couples']}  ← le trou")
        print()
        print(f"  nombres cités dans les raisonnements : "
              f"{cov['nombres_cites_par_les_agents']}")
        print(f"  dont NON reproductibles du dossier   : "
              f"{cov['dont_non_reproductibles_depuis_le_dossier']}")
        return 0

    periode = _periode(periodes, a.date)
    if periode is None:
        print(f"Aucune période au {a.date}. Dates disponibles : "
              f"{periodes[0]['rebalance_date']} → {periodes[-1]['rebalance_date']}")
        return 1
    if a.actif not in tickers:
        print(f"Actif inconnu : {a.actif}. Univers : {tickers}")
        return 1
    afficher_trace(periode, a.actif, tickers)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
