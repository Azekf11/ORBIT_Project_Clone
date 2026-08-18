#!/usr/bin/env python3
"""Moteur de risque — ce qu'un portefeuille peut perdre, et dans quels cas.

Le projet mesurait jusqu'ici la **performance** (rendement, Sharpe, drawdown
réalisé) mais jamais le **risque a priori** d'une allocation proposée. C'est
une lacune de fond pour un outil qui recommande un portefeuille : on annonçait
ce qu'une stratégie avait rapporté, jamais ce qu'elle pouvait coûter.

Trois familles de mesures, toutes déterministes — **aucun appel de modèle** :

1. **Pertes de queue** : VaR et CVaR. La VaR dit « dans 5 % des cas, je perds
   au moins X » ; la CVaR dit « et quand ça arrive, je perds X en moyenne ».
   La seconde est la mesure honnête — c'est aussi la seule des deux qui soit
   *cohérente* au sens de Artzner : la VaR peut punir la diversification.

2. **Structure** : corrélations, concentration, bêta au marché. En crypto,
   c'est souvent là qu'est le vrai risque — un portefeuille de cinq actifs
   dont quatre bougent ensemble n'est pas diversifié, quels que soient ses
   poids.

3. **Scénarios** : stress tests. Pas des probabilités, des « et si ».

Le module ne va JAMAIS chercher de données lui-même : il reçoit une matrice
de prix. C'est ce qui le rend testable hors ligne et réutilisable identique
en backtest et en direct.

Usage :
    import backend.risk as risk
    rapport = risk.risk_report(prices, weights, horizon_days=30)
"""

from __future__ import annotations

from typing import Dict, List, Optional

import numpy as np
import pandas as pd

# Les cryptos cotent 7j/7 : même convention que le reste du projet.
CRYPTO_DAYS_PER_YEAR = 365

# Niveaux de confiance rapportés. 95 % est la lecture courante, 99 % montre
# à quel point la queue est épaisse — l'écart entre les deux est en soi une
# information sur la nature du risque crypto.
NIVEAUX_VAR = (0.95, 0.99)

# En dessous de ce nombre d'observations, un quantile empirique à 95 % repose
# sur une poignée de points et ne veut plus rien dire. On refuse plutôt que
# de renvoyer un chiffre qui aurait l'air d'une mesure.
MIN_OBSERVATIONS = 60

STABLECOINS = frozenset({"USDT-USD"})


class DonneesInsuffisantes(RuntimeError):
    """Pas assez d'historique pour que la mesure ait un sens."""


# =============================================================================
# Rendements de portefeuille
# =============================================================================

def portfolio_returns(prices: pd.DataFrame, weights: Dict[str, float],
                      rebalance: str = "constant",
                      horizon_days: int = 30) -> pd.Series:
    """Série des rendements quotidiens du portefeuille.

    Deux conventions, et le choix n'est pas neutre :

    - `constant` (défaut) : poids maintenus constants, donc rebalancement
      implicite chaque jour. C'est la convention standard pour mesurer le
      risque d'une ALLOCATION — la question posée est « quel est le risque de
      détenir ce mélange », pas « quel est le risque de cette trajectoire ».

    - `periodic` : poids remis à leur cible tous les `horizon_days`, et
      laissés dériver entre deux. C'est **exactement** ce que fait le produit.

    Attention au piège écarté ici : mesurer la dérive depuis le PREMIER jour
    de la fenêtre, sans jamais remettre les poids à leur cible, ne décrit pas
    le produit mais un achat-conservation. Sur une fenêtre d'un an, un tel
    portefeuille finit dominé par ce qui a le plus monté — ou réfugié dans le
    stablecoin après une baisse — et la volatilité mesurée parle alors de la
    dérive, plus du tout de l'allocation recommandée.
    """
    actifs = [t for t in weights if t in prices.columns]
    if not actifs:
        raise DonneesInsuffisantes("Aucun actif du portefeuille n'est présent dans les prix.")

    rendements = prices[actifs].pct_change().dropna()
    if len(rendements) < MIN_OBSERVATIONS:
        raise DonneesInsuffisantes(
            f"{len(rendements)} jours de rendements : il en faut au moins "
            f"{MIN_OBSERVATIONS} pour un quantile de queue crédible."
        )

    w = np.array([weights[t] for t in actifs], dtype=float)
    total = w.sum()
    if total <= 0:
        raise DonneesInsuffisantes("Les poids somment à zéro ou moins.")
    w = w / total

    if rebalance == "constant":
        return pd.Series(rendements.values @ w, index=rendements.index, name="portefeuille")

    if rebalance == "periodic":
        if horizon_days < 1:
            raise ValueError("horizon_days doit valoir au moins 1.")
        matrice = rendements.values
        parts = w.copy()          # valeur détenue par actif, base 1 au dernier rebalancement
        serie = np.empty(len(matrice))
        for j in range(len(matrice)):
            avant = parts.sum()
            parts = parts * (1.0 + matrice[j])
            apres = parts.sum()
            serie[j] = apres / avant - 1.0
            # Remise à la cible : on repart des poids voulus, en conservant
            # la richesse accumulée.
            if (j + 1) % horizon_days == 0:
                parts = w * apres
        return pd.Series(serie, index=rendements.index, name="portefeuille")

    raise ValueError(f"Convention de rebalancement inconnue : {rebalance!r}")


# =============================================================================
# Pertes de queue
# =============================================================================

def historical_var(returns: pd.Series, level: float = 0.95) -> float:
    """VaR historique à un jour, exprimée en perte POSITIVE.

    Quantile empirique, sans hypothèse de forme. C'est le bon choix ici :
    les rendements crypto sont trop leptokurtiques pour qu'une gaussienne
    décrive leur queue — c'est justement ce que montre `parametric_var`.
    """
    if len(returns) < MIN_OBSERVATIONS:
        raise DonneesInsuffisantes(f"{len(returns)} observations, minimum {MIN_OBSERVATIONS}.")
    return float(-np.quantile(returns.values, 1.0 - level))


def historical_cvar(returns: pd.Series, level: float = 0.95) -> float:
    """CVaR (Expected Shortfall) à un jour, en perte positive.

    Moyenne des pertes qui DÉPASSENT la VaR. Deux raisons de la préférer :
    elle regarde toute la queue au lieu de son seul bord, et elle est
    sous-additive — diversifier ne peut pas l'augmenter, ce qui n'est pas
    garanti pour la VaR.
    """
    seuil = -historical_var(returns, level)
    queue = returns[returns <= seuil]
    if queue.empty:
        return historical_var(returns, level)
    return float(-queue.mean())


def parametric_var(returns: pd.Series, level: float = 0.95) -> float:
    """VaR gaussienne, fournie UNIQUEMENT comme point de comparaison.

    Elle n'est pas là pour être utilisée mais pour être prise en défaut : si
    elle annonce nettement moins que la VaR historique, c'est la signature
    d'une queue épaisse, et donc la démonstration chiffrée qu'un modèle
    gaussien sous-estime le risque de ce portefeuille.
    """
    from scipy import stats  # import local : seule fonction du module qui en dépend

    mu, sigma = float(returns.mean()), float(returns.std(ddof=1))
    return float(-(mu + sigma * stats.norm.ppf(1.0 - level)))


def scale_to_horizon(valeur_1j: float, horizon_days: int) -> float:
    """Met une mesure quotidienne à l'échelle d'un horizon, en √h.

    **Approximation, et elle est optimiste.** La racine du temps suppose des
    rendements indépendants et de variance constante. Le crypto viole les
    deux : la volatilité s'agglutine (les grosses journées arrivent en
    grappes), ce qui rend la perte à 30 jours plus lourde que √30 fois la
    perte quotidienne. À citer comme une borne basse, jamais comme une
    prévision.
    """
    return float(valeur_1j * np.sqrt(horizon_days))


def empirical_horizon_var(returns: pd.Series, horizon_days: int,
                          level: float = 0.95) -> Optional[float]:
    """VaR mesurée directement sur des fenêtres glissantes de `horizon_days`.

    Contrôle du √h ci-dessus : ici aucune hypothèse d'indépendance, la
    grappe de volatilité est dans les données. En contrepartie les fenêtres
    se chevauchent, donc les observations ne sont pas indépendantes et
    l'intervalle de confiance autour du quantile est plus large qu'il n'y
    paraît. Renvoie None si l'historique ne permet pas assez de fenêtres.
    """
    if len(returns) < horizon_days + MIN_OBSERVATIONS:
        return None
    cumules = (1 + returns).rolling(horizon_days).apply(np.prod, raw=True) - 1
    cumules = cumules.dropna()
    if len(cumules) < MIN_OBSERVATIONS:
        return None
    return float(-np.quantile(cumules.values, 1.0 - level))


# =============================================================================
# Structure du portefeuille
# =============================================================================

def annualized_volatility(returns: pd.Series) -> float:
    return float(returns.std(ddof=1) * np.sqrt(CRYPTO_DAYS_PER_YEAR))


def max_drawdown(returns: pd.Series) -> float:
    """Pire perte depuis un sommet, sur le chemin quotidien (valeur négative).

    Richesse initiale incluse en tête, pour la même raison que dans le
    backtest : sans elle, une perte dès le premier jour serait invisible.
    """
    richesse = (1 + returns).cumprod()
    chemin = pd.concat([pd.Series([1.0]), richesse], ignore_index=True)
    return float((chemin / chemin.cummax() - 1.0).min())


def concentration(weights: Dict[str, float]) -> Dict:
    """Concentration du portefeuille — Herfindahl et nombre effectif d'actifs.

    Le nombre effectif (1/HHI) se lit sans effort : un portefeuille de cinq
    lignes dont l'une pèse 80 % a un nombre effectif proche de 1,5. Il dit
    donc « tu détiens l'équivalent d'un actif et demi », ce qu'un tableau de
    poids ne crie pas.
    """
    w = np.array([max(0.0, v) for v in weights.values()], dtype=float)
    total = w.sum()
    if total <= 0:
        raise DonneesInsuffisantes("Poids nuls ou négatifs.")
    w = w / total
    hhi = float((w ** 2).sum())
    principal = max(weights, key=lambda t: weights[t])
    return {
        "hhi": hhi,
        "nombre_effectif_actifs": float(1.0 / hhi),
        "poids_max": float(w.max()),
        "actif_principal": principal,
        "part_stablecoins": float(sum(v for t, v in weights.items() if t in STABLECOINS) / total),
    }


def correlation_matrix(prices: pd.DataFrame, tickers: List[str]) -> Dict:
    """Matrice de corrélation des rendements quotidiens + la paire la plus liée.

    En crypto c'est souvent la mesure la plus parlante du dossier : quand
    tout corrèle à 0,8, répartir sur cinq lignes ne diversifie presque rien,
    et le portefeuille est en réalité un pari unique à effet de levier.
    """
    presents = [t for t in tickers if t in prices.columns]
    rendements = prices[presents].pct_change().dropna()
    if len(rendements) < MIN_OBSERVATIONS:
        raise DonneesInsuffisantes(f"{len(rendements)} jours, minimum {MIN_OBSERVATIONS}.")

    # Un portefeuille d'un seul actif n'a pas de corrélation interne. Ce n'est
    # pas une erreur — c'est un cas limite parfaitement légitime (100 % BTC
    # est un benchmark du projet), et il doit traverser le moteur sans le
    # casser.
    if len(presents) < 2:
        return {
            "matrice": {t: {t: 1.0} for t in presents},
            "paire_la_plus_correlee": None,
            "correlation_moyenne_actifs_risques": None,
        }

    matrice = rendements.corr()

    # Un actif à variance nulle n'a PAS de corrélation : pandas y met NaN, et
    # ce NaN est un poison différé — `json.dumps` l'écrit tel quel, ce qui
    # produit un JSON invalide que `JSON.parse` (web), `JSONDecoder` (iOS) et
    # kotlinx.serialization (Android) refusent EN ENTIER. Une matrice avec un
    # seul NaN faisait donc échouer toute la réponse /api/recommend chez les
    # trois clients, avec un message qui n'expliquait rien. La valeur honnête
    # est None : « cette corrélation n'existe pas », pas un zéro inventé.
    def _cellule(a: str, b: str):
        valeur = float(matrice.loc[a, b])
        return None if np.isnan(valeur) else valeur

    paires = [
        (a, b, _cellule(a, b))
        for i, a in enumerate(presents) for b in presents[i + 1:]
    ]
    definies = [p for p in paires if p[2] is not None]
    # Les stablecoins décorrèlent mécaniquement : on cherche la plus forte
    # corrélation entre actifs RISQUÉS, la seule qui renseigne sur la
    # diversification réelle.
    risquees = [p for p in definies
                if p[0] not in STABLECOINS and p[1] not in STABLECOINS]
    pire = max(risquees or definies, key=lambda p: p[2], default=None)
    return {
        "matrice": {a: {b: _cellule(a, b) for b in presents} for a in presents},
        "paire_la_plus_correlee": (
            {"actifs": [pire[0], pire[1]], "correlation": pire[2]}
            if pire is not None else None
        ),
        "correlation_moyenne_actifs_risques": (
            float(np.mean([p[2] for p in risquees])) if risquees else None
        ),
    }


def beta_to(returns: pd.Series, prices: pd.DataFrame, reference: str = "BTC-USD") -> Optional[float]:
    """Bêta du portefeuille à l'actif de référence.

    Un bêta proche de 1 face à BTC dit une chose désagréable mais utile :
    quel que soit le raffinement de l'allocation, le portefeuille est pour
    l'essentiel une position en Bitcoin.
    """
    if reference not in prices.columns:
        return None
    ref = prices[reference].pct_change().dropna()
    commun = returns.index.intersection(ref.index)
    if len(commun) < MIN_OBSERVATIONS:
        return None
    variance = float(ref.loc[commun].var(ddof=1))
    if variance <= 0:
        return None
    covariance = float(np.cov(returns.loc[commun], ref.loc[commun], ddof=1)[0, 1])
    return float(covariance / variance)


# =============================================================================
# Stress testing
# =============================================================================

def _betas_par_actif(prices: pd.DataFrame, tickers: List[str],
                     reference: str = "BTC-USD") -> Dict[str, float]:
    """Bêta de chaque actif à la référence — sert à propager un choc.

    Inventer « BTC −30 %, ETH −40 %, SOL −55 % » serait arbitraire. Mesurer
    la sensibilité historique de chaque actif à BTC et l'appliquer au choc
    donne un scénario **dérivé des données**, donc discutable sur ses
    hypothèses plutôt que sur ses chiffres.
    """
    # La référence entre dans le calcul même si elle n'est PAS détenue : on
    # veut pouvoir répondre à « que devient ce portefeuille si BTC chute »
    # y compris pour un portefeuille sans BTC. Sans cela, un portefeuille
    # intégralement en refuge ferait échouer le stress testing, alors qu'il
    # est justement celui dont la réponse est la plus simple.
    colonnes = [t for t in dict.fromkeys([*tickers, reference]) if t in prices.columns]
    if reference not in colonnes:
        return {t: 0.0 for t in colonnes}

    rendements = prices[colonnes].pct_change().dropna()
    ref = rendements[reference]
    var_ref = float(ref.var(ddof=1))
    betas = {}
    for t in rendements.columns:
        if t == reference:
            betas[t] = 1.0
        elif t in STABLECOINS:
            # Un stablecoin ne suit pas le marché par construction. Lui
            # attribuer son bêta mesuré (proche de zéro mais bruité) ferait
            # bouger la ligne USDT dans un scénario de krach, ce qui n'a pas
            # de sens : sa vraie question est le décrochage, traité à part.
            betas[t] = 0.0
        elif var_ref > 0:
            betas[t] = float(np.cov(rendements[t], ref, ddof=1)[0, 1] / var_ref)
        else:
            betas[t] = 0.0
    return betas


def _pire_fenetre_historique(prices: pd.DataFrame, tickers: List[str],
                             horizon_days: int, reference: str = "BTC-USD") -> Optional[Dict]:
    """La pire fenêtre réellement observée, actif par actif, sur la même dates.

    C'est le scénario le plus défendable de tous : il s'est produit. Il
    conserve la structure de corrélation telle qu'elle était ce jour-là,
    ce qu'aucun choc paramétrique ne sait reproduire.
    """
    presents = [t for t in tickers if t in prices.columns]
    if len(prices) <= horizon_days:
        return None
    fenetres = prices[presents].pct_change(horizon_days).dropna()
    if fenetres.empty:
        return None
    date = fenetres[reference].idxmin() if reference in fenetres.columns else fenetres.mean(axis=1).idxmin()
    return {
        "date_fin": str(getattr(date, "date", lambda: date)()),
        "chocs": {t: float(fenetres.loc[date, t]) for t in presents},
    }


def stress_scenarios(prices: pd.DataFrame, tickers: List[str],
                     horizon_days: int = 30) -> List[Dict]:
    """Jeu de scénarios : un historique, des chocs propagés, un décrochage.

    Le décrochage d'USDT mérite sa place. Tous les autres scénarios traitent
    le stablecoin comme un refuge ; or l'histoire du secteur montre que la
    corrélation qui compte en cas de krach est justement celle qui apparaît
    quand la parité lâche. Un rapport de risque crypto qui suppose USDT
    immobile passe à côté du risque spécifique du portefeuille.
    """
    betas = _betas_par_actif(prices, tickers, reference="BTC-USD")
    presents = [t for t in tickers if t in prices.columns]

    def propage(choc_btc: float) -> Dict[str, float]:
        return {t: float(betas.get(t, 0.0) * choc_btc) for t in presents}

    scenarios: List[Dict] = []

    historique = _pire_fenetre_historique(prices, tickers, horizon_days)
    if historique:
        scenarios.append({
            "nom": f"Worst {horizon_days}-day window observed",
            "type": "historique",
            "note": f"This actually happened, ending {historique['date_fin']}. "
                    "It keeps the correlation structure of that moment.",
            "chocs": historique["chocs"],
        })

    # ⚠️ `nom` et `note` sont AFFICHÉS (dashboard, API, apps). Ils passent en
    # anglais avec les interfaces ; `type` reste un identifiant.
    for choc, libelle in ((-0.30, "BTC −30%"), (-0.50, "BTC −50%")):
        scenarios.append({
            "nom": libelle,
            "type": "propage",
            "note": "Shocks on the other assets are derived from their historical "
                    "beta to BTC, not hand-picked. Assumes the betas hold in a "
                    "crisis — they usually rise, so the scenario is optimistic.",
            "chocs": propage(choc),
        })

    scenarios.append({
        "nom": "USDT de-peg",
        "type": "specifique",
        "note": "The stablecoin loses its peg while the market corrects. No other "
                "scenario tests this risk, which is nonetheless the only one "
                "specific to the portfolio's safe haven.",
        "chocs": {**propage(-0.20), **{t: -0.05 for t in presents if t in STABLECOINS}},
    })

    scenarios.append({
        "nom": "BTC rebound +40%",
        "type": "propage",
        "note": "The upside mirror — a very defensive portfolio loses as much "
                "opportunity here as it avoids loss elsewhere.",
        "chocs": propage(0.40),
    })

    return scenarios


def apply_scenario(weights: Dict[str, float], chocs: Dict[str, float]) -> float:
    """Impact d'un scénario sur le portefeuille : somme pondérée des chocs.

    Exact pour une position au comptant sans levier — il n'y a rien de plus
    subtil à faire ici, et prétendre le contraire serait de la fausse
    précision.
    """
    total = sum(weights.values())
    if total <= 0:
        raise DonneesInsuffisantes("Poids nuls ou négatifs.")
    return float(sum(w / total * chocs.get(t, 0.0) for t, w in weights.items()))


# =============================================================================
# Rapport complet
# =============================================================================

def risk_report(prices: pd.DataFrame, weights: Dict[str, float],
                horizon_days: int = 30, reference: str = "BTC-USD") -> Dict:
    """Rapport de risque complet d'une allocation. Aucun appel de modèle."""
    tickers = list(weights)
    rendements = portfolio_returns(prices, weights, rebalance="constant")

    tail = {}
    for niveau in NIVEAUX_VAR:
        var_1j = historical_var(rendements, niveau)
        cvar_1j = historical_cvar(rendements, niveau)
        empirique = empirical_horizon_var(rendements, horizon_days, niveau)
        tail[f"{int(niveau * 100)}"] = {
            "var_1j": var_1j,
            "cvar_1j": cvar_1j,
            "var_gaussienne_1j": parametric_var(rendements, niveau),
            "var_horizon_racine_t": scale_to_horizon(var_1j, horizon_days),
            "cvar_horizon_racine_t": scale_to_horizon(cvar_1j, horizon_days),
            # Le contrôle : mesuré sur fenêtres glissantes, sans hypothèse
            # d'indépendance. S'il dépasse nettement le √h, c'est que la
            # volatilité s'agglutine et que la mise à l'échelle ment.
            "var_horizon_empirique": empirique,
        }

    # Le portefeuille tel qu'il vit réellement : cible tous les 30 jours,
    # dérive entre deux. L'écart avec la version à poids constants chiffre ce
    # que la dérive ajoute de risque — à mettre en face du coût de
    # transaction qu'un rebalancement plus fréquent coûterait.
    try:
        rendements_periodique = portfolio_returns(
            prices, weights, rebalance="periodic", horizon_days=horizon_days
        )
        vol_periodique = annualized_volatility(rendements_periodique)
        dd_periodique = max_drawdown(rendements_periodique)
    except (DonneesInsuffisantes, ValueError):
        vol_periodique, dd_periodique = None, None

    scenarios = [
        {**s, "impact_portefeuille": apply_scenario(weights, s["chocs"])}
        for s in stress_scenarios(prices, tickers, horizon_days)
    ]

    return {
        "fenetre": {
            "debut": str(prices.index[0].date()),
            "fin": str(prices.index[-1].date()),
            "jours": int(len(prices)),
        },
        "horizon_jours": horizon_days,
        "poids": dict(weights),
        "pertes_de_queue": tail,
        "volatilite_annualisee": annualized_volatility(rendements),
        "volatilite_annualisee_rebalancement_periodique": vol_periodique,
        "max_drawdown_fenetre": max_drawdown(rendements),
        "max_drawdown_fenetre_rebalancement_periodique": dd_periodique,
        "beta": {"reference": reference, "valeur": beta_to(rendements, prices, reference)},
        "concentration": concentration(weights),
        "correlations": correlation_matrix(prices, tickers),
        "stress_tests": scenarios,
        "avertissements": _avertissements(rendements, tail, horizon_days),
    }


def _avertissements(rendements: pd.Series, tail: Dict, horizon_days: int) -> List[str]:
    """Ce que les chiffres disent et qu'un lecteur pressé raterait.

    Le rapport doit se critiquer lui-même : c'est la différence entre une
    mesure de risque et un argument de vente.
    """
    messages = []

    n95 = tail.get("95", {})
    gaussienne, historique = n95.get("var_gaussienne_1j"), n95.get("var_1j")
    if gaussienne and historique and historique > gaussienne * 1.10:
        messages.append(
            f"Fat tail: the historical 95% VaR ({historique:.2%}) exceeds what a "
            f"Gaussian would predict by {(historique / gaussienne - 1) * 100:.0f}%. "
            "Any normal model underestimates this portfolio."
        )

    # La mise à l'échelle en √t peut se tromper dans les DEUX sens, et la
    # première version ne surveillait que la sous-estimation. Sur une queue
    # très épaisse elle explose au contraire : une VaR quotidienne à 99 % de
    # 17 % donne 93 % à 30 jours, chiffre dénué de sens pour un portefeuille
    # au comptant — et qui s'affichait sans la moindre réserve.
    for niveau, bloc in tail.items():
        racine = bloc.get("var_horizon_racine_t")
        empirique = bloc.get("var_horizon_empirique")
        if racine and racine > 0.90:
            messages.append(
                f"{niveau}% VaR at {horizon_days} days by square root of time: "
                f"{racine:.0%}. A loss of that order makes no sense for an "
                "unlevered spot portfolio — it is the scaling that breaks on a fat "
                "tail, not the portfolio that risks losing everything. Use the "
                "empirical measurement."
            )
        if racine and empirique:
            if empirique > racine * 1.10:
                messages.append(
                    f"{niveau}% VaR: the square root of time UNDER-estimates — "
                    f"{racine:.1%} against {empirique:.1%} measured on rolling "
                    f"{horizon_days}-day windows. The signature of clustering "
                    "volatility."
                )
            elif racine > empirique * 1.50:
                messages.append(
                    f"{niveau}% VaR: the square root of time OVER-estimates by a wide "
                    f"margin — {racine:.1%} against {empirique:.1%} measured. A few "
                    "extreme days inflate the daily standard deviation, which √t then "
                    "propagates mechanically."
                )

    if len(rendements) < 180:
        messages.append(
            f"Short window ({len(rendements)} days): the tail quantiles rest on few "
            "extreme events and are unstable."
        )

    return messages
