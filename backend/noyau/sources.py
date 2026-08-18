"""Les sources de marché, et la règle qui les gouverne : `strict_mode`.

**Aucune donnée mockée.** Une source indisponible lève une exception ; il
n'existe nulle part ici de valeur de repli inventée. C'est le principe n°1 du
projet, et il est appliqué par le code — pas par une consigne.

Deux particularités qui ont coûté du temps et qu'il faut connaître : l'API
Kraken ne remonte qu'à ~700 jours, donc les périodes anciennes d'USDT passent
par une archive locale cross-validée ; et le chemin de cette archive est
ancré sur la RACINE DU PROJET, jamais sur le dossier courant.
"""

from __future__ import annotations

import os
import random
import time
import traceback
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit

import numpy as np
import pandas as pd
import requests

from .config import (
    BBC_WORLD_RSS_URL,
    BINANCE_KLINES_URL,
    BINANCE_SYMBOL_BY_TICKER,
    COINGECKO_API_KEY,
    COINGECKO_ID_BY_TICKER,
    FEAR_GREED_API_URL,
    FRED_API_KEY,
    FRED_API_URL,
    FRED_SERIES_ID,
    NEWS_HEADLINE_COUNT,
    NEWS_RSS_URL,
    NEWS_UNAVAILABLE_PLACEHOLDER,
    RACINE_PROJET,
    TICKERS,
    USDT_TICKER,
)
from .schemas import PortfolioState

# ==============================================================================
# 3. NOEUD 1 : DataFetcher
# ==============================================================================


# ==============================================================================
# Réessai réseau — transitoire seulement, et JAMAIS un repli
# ==============================================================================

# Trois tentatives au total, attentes courtes entre elles. Constantes de
# module pour que les tests les remplacent (personne ne dort 7 s dans une
# suite de 15 s).
REESSAIS_RESEAU = 3
ATTENTES_REESSAI_S: tuple[float, ...] = (2.0, 5.0)


def _hote(url: str) -> str:
    """L'hôte d'une URL, pour le journal — sans jamais lever.

    ⚠️ La version naïve `url.split("/")[2]` lève `IndexError` sur toute URL
    de moins de trois segments. Levée DANS le bloc `except`, elle
    REMPLACERAIT l'exception réseau d'origine : exactement « l'exception
    maquillée » que ce module s'interdit. Injouable depuis les deux appelants
    actuels (URL absolues codées en dur) — et le helper est générique, dans
    le noyau gelé, où le prochain appelant ne relira pas ce commentaire.
    """
    return urlsplit(url).netloc or url


def _get_avec_reessais(url: str, **kwargs) -> requests.Response:
    """`requests.get` qui réessaie les pannes RÉSEAU transitoires — rien d'autre.

    ⚠️ Le coût qui a motivé cette fonction est OPÉRATIONNEL, pas numérique :
    constaté le 2026-08-11 sur la démo publique, un « Read timed out » de
    CoinGecko (palier gratuit, hoquets fréquents) fait échouer la course
    entière à la collecte — zéro appel de modèle consommé, mais un créneau du
    budget global décompté. Un timeout de 10 s sans réessai transforme chaque
    hoquet d'un tiers en sixième du budget quotidien.

    Les bornes, et elles sont le point :

      - seuls `Timeout` et `ConnectionError` sont réessayés — la définition
        même du transitoire, où ATTENDRE est la seule chose qui marche
        (la leçon des deux budgets de réessai de la collecte). ⚠️ `SSLError`
        et `ProxyError` HÉRITENT de `ConnectionError` : elles sont donc
        exclues explicitement, parce qu'attendre ne répare jamais un
        certificat — et qu'un certificat refusé peut être un signal de
        sécurité, pas un hoquet ;
      - un statut HTTP n'est JAMAIS réessayé ici : la fonction rend la
        réponse et l'appelant garde son `raise_for_status()`. Un 401 (clé
        fausse) doit échouer immédiatement, et marteler un 429 aggraverait
        exactement ce qu'il signale ;
      - après épuisement, l'exception D'ORIGINE se propage : le mode strict
        du projet est intact — une source indisponible lève, jamais une
        valeur de repli.
    """
    for tentative in range(REESSAIS_RESEAU):
        try:
            return requests.get(url, **kwargs)
        except (requests.exceptions.SSLError, requests.exceptions.ProxyError):
            # Sous-classes de ConnectionError, mais JAMAIS transitoires.
            raise
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError):
            if tentative == REESSAIS_RESEAU - 1:
                raise
            base = ATTENTES_REESSAI_S[min(tentative, len(ATTENTES_REESSAI_S) - 1)]
            # ⚠️ **Le jitter n'est pas un raffinement, c'est ce qui empêche la
            # vague.** Sans lui, N clients qui essuient la même panne repartent
            # EXACTEMENT en même temps : la source, déjà en difficulté, reçoit
            # une seconde rafale synchronisée deux secondes plus tard, puis une
            # troisième cinq secondes après. C'est le mécanisme classique du
            # troupeau tonnant, et il transforme un hoquet en panne.
            #
            # Jitter PLEIN (`uniform(0, base)`) et non ±10 % : c'est la forme
            # que la littérature d'AWS mesure comme la meilleure pour étaler
            # les départs, et son coût — attendre parfois un peu moins — est
            # sans conséquence ici, la borne haute restant `base`.
            #
            # `random` et non `secrets` : on étale des départs, on ne protège
            # rien. Et l'attente TOTALE reste bornée par la somme des paliers,
            # ce qu'un test exige.
            attente = random.uniform(0.0, base)
            print(
                f"[DataFetcher] Panne réseau transitoire ({_hote(url)}), "
                f"réessai dans {attente:g} s ({tentative + 2}/{REESSAIS_RESEAU})"
            )
            time.sleep(attente)
    raise AssertionError("inatteignable : la boucle rend ou lève toujours")


def fetch_market_caps_coingecko(tickers: list[str]) -> dict[str, float]:
    """
    Récupère les capitalisations boursières réelles via l'API CoinGecko
    (endpoint /coins/markets, un seul appel pour tous les tickers).

    AUCUN FALLBACK : si un ticker manque du mapping, si la clé est absente,
    ou si l'appel échoue pour n'importe quelle raison, ça lève une exception.
    Pas de mode tolérant, pas de valeur mockée, jamais.
    """
    ids = [COINGECKO_ID_BY_TICKER[t] for t in tickers if t in COINGECKO_ID_BY_TICKER]
    missing_mapping = [t for t in tickers if t not in COINGECKO_ID_BY_TICKER]

    if missing_mapping:
        raise RuntimeError(
            f"Tickers absents de COINGECKO_ID_BY_TICKER : {missing_mapping}. "
            "Ajoute-les au mapping avant de lancer le script."
        )

    if not COINGECKO_API_KEY:
        raise RuntimeError(
            "COINGECKO_API_KEY manquante : impossible de récupérer de vraies "
            "market caps. Ajoute la clé dans ton .env."
        )

    response = _get_avec_reessais(
        "https://api.coingecko.com/api/v3/coins/markets",
        params={
            "vs_currency": "usd",
            "ids": ",".join(ids),
            "x_cg_demo_api_key": COINGECKO_API_KEY,
        },
        timeout=10,
    )
    response.raise_for_status()
    data = response.json()

    # data est une liste de dicts, chacun avec "id" et "market_cap"
    cap_by_coingecko_id = {coin["id"]: coin.get("market_cap") for coin in data}

    market_caps: dict[str, float] = {}
    missing_caps: list[str] = []
    for t in tickers:
        cg_id = COINGECKO_ID_BY_TICKER.get(t)
        cap = cap_by_coingecko_id.get(cg_id) if cg_id else None
        if cap:
            market_caps[t] = float(cap)
        else:
            missing_caps.append(t)

    if missing_caps:
        raise RuntimeError(
            f"CoinGecko n'a pas renvoyé de market cap pour : {missing_caps}."
        )

    print(f"[DataFetcher] Market caps CoinGecko OK pour {list(market_caps.keys())}")
    return market_caps


def fetch_market_caps_coingecko_historical(
    tickers: list[str],
    price_at_start: dict[str, object],
) -> dict[str, float]:
    """
    Estime les capitalisations boursières à une date passée : circulating
    supply ACTUELLE (CoinGecko, réel) x prix RÉEL à cette date passée (déjà
    récupéré via Binance, passé en argument).

    Pourquoi cette approche plutôt que l'endpoint direct /coins/{id}/history :
    ce dernier renvoie 401 sur le plan Demo gratuit, il est réservé aux
    abonnements payants (Analyst et plus). /coins/markets, lui, reste
    accessible en Demo et donne la circulating supply actuelle.

    C'est une APPROXIMATION, pas une valeur inventée : les deux composants
    (supply, prix) sont réels, mais on suppose que la supply en circulation
    n'a pas beaucoup changé depuis la date testée. Vrai à quelques % près
    sur 1 an pour BTC/ETH (émission lente et prévisible), un peu moins
    précis pour SOL (inflation plus marquée).

    AUCUN FALLBACK mocké : la moindre erreur lève une exception.
    """
    if not COINGECKO_API_KEY:
        raise RuntimeError(
            "COINGECKO_API_KEY manquante : impossible de récupérer la circulating "
            "supply. Ajoute la clé dans ton .env."
        )

    missing_mapping = [t for t in tickers if t not in COINGECKO_ID_BY_TICKER]
    if missing_mapping:
        raise RuntimeError(
            f"Tickers absents de COINGECKO_ID_BY_TICKER : {missing_mapping}."
        )

    ids = [COINGECKO_ID_BY_TICKER[t] for t in tickers]
    response = _get_avec_reessais(
        "https://api.coingecko.com/api/v3/coins/markets",
        params={
            "vs_currency": "usd",
            "ids": ",".join(ids),
            "x_cg_demo_api_key": COINGECKO_API_KEY,
        },
        timeout=10,
    )
    response.raise_for_status()
    data = response.json()
    supply_by_coingecko_id = {
        coin["id"]: coin.get("circulating_supply") for coin in data
    }

    market_caps: dict[str, float] = {}
    missing: list[str] = []
    for t in tickers:
        cg_id = COINGECKO_ID_BY_TICKER[t]
        supply = supply_by_coingecko_id.get(cg_id)
        price = price_at_start.get(t)
        if not supply or not price:
            missing.append(t)
            continue
        market_caps[t] = float(supply) * float(price)

    if missing:
        raise RuntimeError(
            f"Impossible de calculer le market cap estimé pour : {missing}."
        )

    print(
        f"[DataFetcher] Market caps estimées (supply actuelle x prix historique) OK pour {list(market_caps.keys())}"
    )
    return market_caps


def _fetch_rss_titles(url: str, count: int, strict: bool = False) -> list[str]:
    """Helper générique : récupère les N derniers titres d'un flux RSS."""
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()

        root = ET.fromstring(response.content)
        titles = [
            item.findtext("title", default="").strip()
            for item in root.findall(".//item")
        ]
        titles = [t for t in titles if t][:count]

        if not titles:
            raise ValueError(
                f"Flux RSS récupéré ({url}) mais aucun titre trouvé dedans."
            )

        print(f"[DataFetcher] RSS OK ({url}) : {len(titles)} titres")
        return titles

    except Exception as exc:
        if strict:
            raise RuntimeError(f"[strict] RSS failed ({url}): {exc}") from exc
        print(f"[DataFetcher] Echec RSS ({url}) : {exc} -> source omise.")
        return []


def fetch_fred_rate(
    strict: bool = False,
    start_date: str | None = None,
    end_date: str | None = None,
) -> str | None:
    """
    Récupère le taux directeur Fed (FEDFUNDS) via l'API FRED.

    Sans start_date/end_date : la valeur la plus récente (usage live/démo).
    Avec start_date/end_date : la moyenne réelle des observations sur cette
    période exacte (usage backtest), pas une valeur d'aujourd'hui plaquée
    sur une autre époque.

    Nécessite FRED_API_KEY (gratuite, mais avec inscription, contrairement
    aux flux RSS).
    """
    if not FRED_API_KEY:
        if strict:
            raise RuntimeError(
                "[strict] FRED_API_KEY missing: cannot retrieve the real "
                "policy rate."
            )
        print(
            "[DataFetcher] Pas de clé FRED -> taux directeur omis (pas de valeur inventée)."
        )
        return None

    try:
        params: dict[str, str | int] = {
            "series_id": FRED_SERIES_ID,
            "api_key": FRED_API_KEY,
            "file_type": "json",
        }
        if start_date and end_date:
            params["observation_start"] = start_date
            params["observation_end"] = end_date
        else:
            params["sort_order"] = "desc"
            params["limit"] = 1

        response = requests.get(FRED_API_URL, params=params, timeout=10)
        response.raise_for_status()
        observations = response.json()["observations"]

        if start_date and end_date:
            values = [
                float(o["value"]) for o in observations if o["value"] not in (".", "")
            ]
            if not values:
                raise ValueError(
                    f"Aucune observation FRED entre {start_date} et {end_date}."
                )
            avg = sum(values) / len(values)
            text = (
                f"Taux directeur Fed moyen (FEDFUNDS) sur {start_date} -> {end_date} : "
                f"{avg:.2f}% (moyenne de {len(values)} observations)"
            )
        else:
            obs = observations[0]
            text = f"Taux directeur Fed (FEDFUNDS, {obs['date']}) : {obs['value']}%"

        print(f"[DataFetcher] FRED OK : {text}")
        return text

    except Exception as exc:
        if strict:
            raise RuntimeError(f"[strict] FRED failed: {exc}") from exc
        print(f"[DataFetcher] Echec FRED ({exc}) -> omis du contexte.")
        return None


def fetch_fear_greed_index(
    strict: bool = False,
    start_date: str | None = None,
    end_date: str | None = None,
) -> str | None:
    """
    Récupère le Fear & Greed Index crypto (alternative.me, sans clé).

    Sans start_date/end_date : la valeur la plus récente (usage live/démo).
    Avec start_date/end_date : la moyenne réelle sur cette période exacte
    (usage backtest), calculée à partir de l'historique complet renvoyé par
    l'API (limit=0).
    """
    try:
        if start_date and end_date:
            response = requests.get(FEAR_GREED_API_URL, params={"limit": 0}, timeout=20)
            response.raise_for_status()
            all_entries = response.json()["data"]

            start_ts = pd.Timestamp(start_date).timestamp()
            end_ts = pd.Timestamp(end_date).timestamp()
            values = [
                int(entry["value"])
                for entry in all_entries
                if start_ts <= int(entry["timestamp"]) <= end_ts
            ]
            if not values:
                raise ValueError(
                    f"Aucune donnée Fear & Greed entre {start_date} et {end_date}."
                )

            avg = sum(values) / len(values)
            text = (
                f"Fear & Greed Index moyen sur {start_date} -> {end_date} : "
                f"{avg:.1f}/100 (moyenne de {len(values)} jours)"
            )
        else:
            response = requests.get(FEAR_GREED_API_URL, params={"limit": 1}, timeout=10)
            response.raise_for_status()
            entry = response.json()["data"][0]
            text = f"Fear & Greed Index crypto : {entry['value']}/100 ({entry['value_classification']})"

        print(f"[DataFetcher] Fear & Greed OK : {text}")
        return text

    except Exception as exc:
        if strict:
            raise RuntimeError(f"[strict] Fear & Greed Index failed: {exc}") from exc
        print(f"[DataFetcher] Echec Fear & Greed ({exc}) -> omis du contexte.")
        return None


def fetch_news_context(
    strict: bool = False,
    start_date: str | None = None,
    end_date: str | None = None,
) -> str:
    """
    Assemble le contexte donné à l'IA.

    Sans start_date/end_date (usage live/démo) : titres crypto (Cointelegraph)
    + titres monde/macro (BBC World) d'aujourd'hui, taux Fed le plus récent,
    Fear & Greed Index le plus récent.

    Avec start_date/end_date (usage backtest, période passée) : les flux RSS
    sont DESACTIVES (un flux RSS ne montre que l'actu récente, impossible de
    lui demander une période passée, donc mélanger "actu d'aujourd'hui" avec
    "prix de 2023" n'aurait aucun sens). Seuls le taux Fed et le Fear & Greed
    sont gardés, mais recalculés comme de vraies moyennes sur la période
    exacte testée, pas des valeurs d'aujourd'hui plaquées dessus.

    strict=False (par défaut) : chaque source est indépendante. Si l'une
    échoue, elle est simplement omise du contexte final (jamais remplacée
    par une valeur inventée). Si TOUTES échouent, on renvoie
    NEWS_UNAVAILABLE_PLACEHOLDER, un texte qui dit honnêtement qu'on n'a
    rien récupéré.

    strict=True (backtest) : la moindre source manquante ou en échec fait
    planter le noeud (RuntimeError), pas d'omission silencieuse.
    """
    is_historical_window = bool(start_date and end_date)
    sections: list[str] = []

    if is_historical_window:
        print(
            "[DataFetcher] Fenêtre historique détectée -> flux RSS désactivés "
            "(pas d'archive disponible), seuls FRED et Fear & Greed sont utilisés, "
            "en moyenne sur la période."
        )
    else:
        crypto_titles = _fetch_rss_titles(
            NEWS_RSS_URL, NEWS_HEADLINE_COUNT, strict=strict
        )
        world_titles = _fetch_rss_titles(
            BBC_WORLD_RSS_URL, NEWS_HEADLINE_COUNT, strict=strict
        )
        if crypto_titles:
            sections.append(
                "Titres d'actualité crypto récents :\n- " + "\n- ".join(crypto_titles)
            )
        if world_titles:
            sections.append(
                "Titres d'actualité monde/macro récents :\n- "
                + "\n- ".join(world_titles)
            )

    fed_rate = fetch_fred_rate(strict=strict, start_date=start_date, end_date=end_date)
    fear_greed = fetch_fear_greed_index(
        strict=strict, start_date=start_date, end_date=end_date
    )

    if fed_rate:
        sections.append(fed_rate)
    if fear_greed:
        sections.append(fear_greed)

    if not sections:
        return NEWS_UNAVAILABLE_PLACEHOLDER

    return "\n\n".join(sections)


def fetch_price_history_binance(
    tickers: list[str],
    start_date: str,
    end_date: str,
    strict: bool = False,
) -> pd.DataFrame:
    """
    Récupère l'historique des prix de clôture quotidiens via l'API PUBLIQUE
    de Binance (endpoint /klines), sur une fenêtre de dates précise et fixe
    (start_date/end_date au format "YYYY-MM-DD"). Aucune clé API requise
    pour ces données de marché.

    Contrairement à yfinance qui donne plutôt "les N derniers jours glissants",
    ceci permet de figer une fenêtre exacte, indispensable pour un backtest
    (ex: tout 2024, sans que la fenêtre bouge selon le jour d'exécution).

    Pagine automatiquement si la fenêtre dépasse 1000 jours (limite Binance
    par requête).
    """
    start_ms = int(pd.Timestamp(start_date).timestamp() * 1000)
    end_ms = int(pd.Timestamp(end_date).timestamp() * 1000)

    series_by_ticker: dict[str, pd.Series] = {}

    for t in tickers:
        symbol = BINANCE_SYMBOL_BY_TICKER.get(t)
        if not symbol:
            msg = f"Ticker {t} missing from BINANCE_SYMBOL_BY_TICKER."
            if strict:
                raise RuntimeError(f"[strict] {msg}")
            print(f"[DataFetcher] {msg} Ignoré.")
            continue

        dates: list[pd.Timestamp] = []
        closes: list[float] = []
        cursor = start_ms

        try:
            while cursor < end_ms:
                response = requests.get(
                    BINANCE_KLINES_URL,
                    params={
                        "symbol": symbol,
                        "interval": "1d",
                        "startTime": cursor,
                        "endTime": end_ms,
                        "limit": 1000,
                    },
                    timeout=10,
                )
                response.raise_for_status()
                candles = response.json()

                if not candles:
                    break

                for candle in candles:
                    dates.append(pd.to_datetime(candle[0], unit="ms"))
                    closes.append(float(candle[4]))  # index 4 = close price

                cursor = candles[-1][0] + 1  # juste après la dernière bougie reçue
                if len(candles) < 1000:
                    break  # pas d'autre page à aller chercher

            if not closes:
                raise ValueError(f"Aucune donnée renvoyée par Binance pour {symbol}.")

            series_by_ticker[t] = pd.Series(
                closes, index=pd.DatetimeIndex(dates), name=t
            )

        except Exception as exc:
            if strict:
                raise RuntimeError(
                    f"[strict] Binance failed for {t} ({symbol}): {exc}"
                ) from exc
            print(f"[DataFetcher] Echec Binance pour {t} ({symbol}) : {exc}")

    if not series_by_ticker:
        raise ValueError("Aucun prix récupéré via Binance, pour aucun ticker.")

    df = pd.DataFrame(series_by_ticker)
    return df.dropna(how="all").astype(np.float32)


KRAKEN_OHLC_URL = "https://api.kraken.com/0/public/OHLC"

# Limite CONSTATÉE en test réel : l'API publique Kraken (endpoint OHLC en
# direct, pas l'archive téléchargeable) ne renvoie jamais plus d'environ 720
# bougies journalières, TOUJOURS comptées à rebours à partir d'aujourd'hui,
# quelle que soit la date demandée dans "since". Concrètement, ça remonte à
# environ 2 ans avant la date du jour, pas plus loin, même si on demande
# une date plus ancienne.
KRAKEN_MAX_LOOKBACK_DAYS = 700  # marge de sécurité sous les ~720 réels

# Limite de DEBIT de l'API publique Kraken, constatée en usage réel : la
# boucle d'évaluation du backtest (evaluate_backtest_loop) appelle
# fetch_all_prices une fois par période, donc Kraken une fois par période,
# sans aucune pause entre les appels -> au bout de ~9 périodes, Kraken
# renvoie "EGeneral:Too many requests". A ne pas confondre avec la limite
# des ~700 jours d'historique juste au-dessus : ici c'est un refus
# TEMPORAIRE (trop de requêtes rapprochées), attendre puis réessayer
# suffit, les données existent bel et bien.
#
# Espacement minimum entre deux requêtes Kraken, partagé entre TOUS les
# appels du process (peu importe qui appelle : boucle d'évaluation,
# calibration, pipeline principal). Même logique préventive que
# LLM_CALL_DELAY_SECONDS pour Groq : mieux vaut ralentir nous-mêmes que de
# taper la limite et devoir attendre bien plus longtemps ensuite.
KRAKEN_MIN_SECONDS_BETWEEN_CALLS = 1.5

# Nombre maximum de tentatives pour UNE même requête Kraken refusée pour
# cause de débit, avant d'abandonner et de lever une exception. Le principe
# "aucun fallback mocké" du reste du code s'applique aussi ici : réessayer
# en attendant ne renvoie jamais que des données réelles de Kraken (ou
# rien du tout), jamais une valeur inventée.
# Passé de 6 à 8 : constaté en usage réel (2026-07-31), après une rafale
# d'appels soutenue, Kraken peut imposer un blocage de PLUSIEURS minutes,
# pas les quelques dizaines de secondes du compteur nominal — 6 tentatives
# (~93s d'attente cumulée) ne suffisaient pas à le traverser.
KRAKEN_MAX_ATTEMPTS = 8

# Attente après le premier refus, doublée à chaque tentative suivante et
# PLAFONNEE (3s, 6s, 12s, 24s, 48s, 96s, 120s : ~5 min cumulées) : le
# plafond évite des attentes exponentielles absurdes tout en couvrant les
# blocages prolongés constatés.
KRAKEN_BACKOFF_BASE_SECONDS = 3.0
KRAKEN_BACKOFF_MAX_WAIT_SECONDS = 120.0

# Fragments de message qui identifient un refus pour cause de débit dans le
# JSON de Kraken. Nécessaire car Kraken renvoie souvent HTTP 200 avec
# l'erreur dans le corps ("error": ["EGeneral:Too many requests"]), pas un
# vrai 429 HTTP (les deux cas sont gérés).
KRAKEN_RATE_LIMIT_MARKERS = ("too many requests", "rate limit")

# Tolérance (en jours) entre le début de fenêtre demandé et la première
# bougie réellement renvoyée par Kraken, au-delà de laquelle on considère
# les données comme TRONQUEES et on lève. Quelques jours de marge pour
# absorber les effets de bord de timezone/bougie journalière, pas plus :
# une série qui commence des semaines après start_date n'est pas un effet
# de bord, c'est la limite d'historique qui a mangé le début de la fenêtre.
KRAKEN_COVERAGE_TOLERANCE_DAYS = 3

# Archive LOCALE de clôtures quotidiennes USDT/USD, pour les dates hors de
# portée de l'API Kraken (limite des ~700 jours ci-dessus). Construite par
# le script download_usdt_archive.py (voir sa docstring complète) : données
# Coinbase Exchange — place réelle qui cote une vraie paire USDT-USD depuis
# 2021 — CROSS-VALIDEES contre Kraken sur leur fenêtre de recouvrement
# avant toute écriture (constaté au premier run : écart moyen ~1 bp, max
# ~6 bp sur 690 jours communs). Ce n'est PAS un fallback inventé : c'est
# une seconde source de marché réelle, utilisée uniquement là où Kraken ne
# peut structurellement pas répondre, et le pipeline lève toujours si elle
# manque ou ne couvre pas la fenêtre. (L'archive OHLCVT officielle de
# Kraken était le premier choix mais son Google Drive était en "Quota
# exceeded" pour ~24h au moment de la mise en place ; le script documente
# ce contexte et reste re-exécutable.)
# Chemin ancré sur l'emplacement de CE fichier, pas sur le cwd, pour que le
# backtest soit lançable de n'importe où.
USDT_ARCHIVE_CSV = os.path.join(
    RACINE_PROJET, "data", "usdt_usd_daily_archive.csv"
)

# Horodatage (horloge monotone, insensible aux changements d'heure système)
# du dernier appel Kraken parti, pour appliquer l'espacement préventif
# ci-dessus quel que soit l'endroit du code qui déclenche l'appel.
_kraken_last_call_monotonic = 0.0


def _kraken_ohlc_get(params: dict[str, object]) -> dict:
    """
    Effectue UNE requête vers l'endpoint OHLC public de Kraken en gérant la
    limite de débit : espacement préventif entre les appels, puis backoff
    exponentiel si Kraken refuse quand même ("Too many requests", HTTP 429,
    ou 5xx transitoire du CDN), et exception franche après
    KRAKEN_MAX_ATTEMPTS tentatives.

    Pourquoi une fonction séparée plutôt que du code inline dans
    fetch_usdt_price_history : la pagination de cette dernière peut émettre
    plusieurs requêtes, et de toute façon la gestion du débit doit être
    IDENTIQUE pour chaque requête émise vers Kraken. La centraliser ici
    évite de la dupliquer (même raisonnement que fetch_all_prices, née d'un
    USDT oublié dans 3 call sites sur 4).

    Une erreur applicative NON liée au débit (mauvaise paire, maintenance...)
    lève immédiatement : le backoff n'y changerait rien, et le principe
    strict du projet veut qu'on plante tôt plutôt que de masquer un vrai
    problème derrière des retries.
    """
    global _kraken_last_call_monotonic

    for attempt in range(1, KRAKEN_MAX_ATTEMPTS + 1):
        # Espacement préventif : si le dernier appel Kraken (d'où qu'il
        # vienne dans le code) est trop récent, on attend la différence.
        elapsed = time.monotonic() - _kraken_last_call_monotonic
        if elapsed < KRAKEN_MIN_SECONDS_BETWEEN_CALLS:
            time.sleep(KRAKEN_MIN_SECONDS_BETWEEN_CALLS - elapsed)
        _kraken_last_call_monotonic = time.monotonic()

        response = requests.get(KRAKEN_OHLC_URL, params=params, timeout=15)

        # Réessayable : 429 explicite, mais aussi tout 5xx. Sous charge, le
        # CDN devant api.kraken.com renvoie parfois 503/520 à la place d'un
        # vrai 429 pour un refus de débit. Un 5xx est par nature transitoire
        # (problème côté serveur, pas côté requête) : le réessayer un nombre
        # borné de fois ne viole pas le principe strict, on finit toujours
        # par lever si ça persiste.
        retryable = response.status_code == 429 or response.status_code >= 500
        if not retryable:
            response.raise_for_status()
            try:
                data = response.json()
            except ValueError as exc:
                # HTTP 200 mais corps non-JSON (typiquement une page de
                # maintenance servie par le CDN) : erreur explicite et
                # contextualisée plutôt qu'une JSONDecodeError brute.
                raise RuntimeError(
                    f"Réponse Kraken illisible (HTTP {response.status_code}, "
                    f"corps non-JSON) : {response.text[:200]!r}"
                ) from exc

            errors = data.get("error") or []
            if isinstance(errors, str):
                # L'API documente une liste, mais on normalise par sécurité :
                # itérer une chaîne caractère par caractère ne matcherait
                # jamais aucun marqueur et transformerait un rate limit
                # temporaire en erreur fatale.
                errors = [errors]
            retryable = any(
                marker in err.lower()
                for err in errors
                for marker in KRAKEN_RATE_LIMIT_MARKERS
            )
            if errors and not retryable:
                # Erreur applicative non transitoire (mauvaise paire,
                # argument invalide...) : le backoff n'y changerait rien.
                raise RuntimeError(f"Erreur Kraken : {errors}")
            if not retryable:
                return data

        if attempt == KRAKEN_MAX_ATTEMPTS:
            raise RuntimeError(
                f"Refus Kraken (rate limit ou 5xx) toujours actif après "
                f"{KRAKEN_MAX_ATTEMPTS} tentatives espacées en backoff "
                f"exponentiel. Pas de fallback : réessaie plus tard (le "
                f"compteur public Kraken se réinitialise en principe en moins "
                f"d'une minute, un blocage aussi long est anormal et mérite "
                f"d'être investigué)."
            )

        wait_seconds = min(
            KRAKEN_BACKOFF_BASE_SECONDS * (2 ** (attempt - 1)),
            KRAKEN_BACKOFF_MAX_WAIT_SECONDS,
        )
        print(
            f"[Kraken] Réponse transitoire (HTTP {response.status_code}, tentative "
            f"{attempt}/{KRAKEN_MAX_ATTEMPTS}), attente {wait_seconds:.0f}s avant de réessayer..."
        )
        time.sleep(wait_seconds)


def _load_usdt_archive_series() -> pd.Series:
    """
    Charge l'archive locale de clôtures quotidiennes USDT/USD (voir le
    commentaire de USDT_ARCHIVE_CSV et la docstring de
    download_usdt_archive.py pour toute l'histoire : source Coinbase
    Exchange, cross-validée contre Kraken avant écriture).

    Levée d'exception claire si le fichier manque — avec la commande pour
    le générer — jamais de valeurs inventées à la place.
    """
    if not os.path.exists(USDT_ARCHIVE_CSV):
        raise RuntimeError(
            f"Fenêtre USDT antérieure à l'horizon de l'API Kraken et archive "
            f"locale absente ({USDT_ARCHIVE_CSV}). Génère-la avec : "
            f"python download_usdt_archive.py (elle sera cross-validée contre "
            f"Kraken avant d'être écrite, voir la docstring du script)."
        )
    df = pd.read_csv(USDT_ARCHIVE_CSV, parse_dates=["date"])
    index = pd.DatetimeIndex(df["date"])

    # Validation stricte AU CHARGEMENT : le pipeline fait ensuite une
    # confiance totale à ce fichier, or un fichier dégradé (édition
    # manuelle, écriture interrompue) créerait un trou INTERIEUR que les
    # contrôles de fenêtre en aval ne voient pas (ils regardent le début et
    # la fin, pas le milieu), et que la jointure inner de fetch_all_prices
    # propagerait ensuite à tous les actifs en silence.
    if not index.is_monotonic_increasing or index.has_duplicates:
        raise RuntimeError(
            f"Archive USDT corrompue ({USDT_ARCHIVE_CSV}) : dates en désordre ou en "
            f"double. Regénère-la avec : python download_usdt_archive.py"
        )
    day_gaps = index.to_series().diff().dt.days.dropna()
    if (day_gaps > 1).any():
        holes = index[1:][day_gaps.values > 1].strftime("%Y-%m-%d").tolist()
        raise RuntimeError(
            f"Archive USDT trouée ({USDT_ARCHIVE_CSV}) : jour(s) manquant(s) avant "
            f"{holes}. Regénère-la avec : python download_usdt_archive.py"
        )

    return pd.Series(df["close"].values, index=index, name=USDT_TICKER)


def fetch_usdt_price_history(start_date: str, end_date: str) -> pd.Series:
    """
    Récupère l'historique de prix RÉEL de l'USDT en USD, en combinant deux
    sources réelles selon la date demandée :

    - dates dans les ~700 derniers jours : API publique Kraken (endpoint
      /0/public/OHLC, paire USDTUSD, gratuite et sans clé), la source
      d'origine du projet. Remplace une première tentative via CoinGecko
      qui a échoué en 401 (endpoint /market_chart/range non inclus dans le
      plan Demo gratuit).
    - dates plus anciennes (l'API Kraken ne remonte structurellement pas
      plus loin, quelle que soit la date demandée) : archive locale
      construite par download_usdt_archive.py (Coinbase Exchange,
      cross-validée contre Kraken — voir USDT_ARCHIVE_CSV).

    La jonction entre les deux segments est VERIFIEE : s'il existe un trou
    entre la fin de l'archive et le début de l'historique accessible par
    l'API, on lève au lieu de continuer avec une série trouée. Idem si
    l'archive est absente ou trop courte pour la fenêtre demandée.

    Le prix de l'USDT n'est PAS exactement 1.00 en permanence : il varie
    légèrement autour de la parité (dépegs temporaires, ex: ~0.997 lors de
    la crise SVB/USDC de mars 2023). C'est une vraie donnée de marché,
    confirmée en test réel, pas une constante inventée.

    La limite de DEBIT de l'API (requêtes trop rapprochées, distincte de la
    limite d'historique) est gérée par _kraken_ohlc_get : espacement
    préventif + backoff exponentiel, voir sa docstring.

    AUCUN FALLBACK INVENTE : la moindre erreur (hors rate limit temporaire,
    qui est réessayé un nombre borné de fois) lève une exception.
    """
    start_ts_req = pd.Timestamp(start_date)
    end_ts_req = pd.Timestamp(end_date)
    # normalize() : la comparaison se fait entre jours calendaires (les
    # bougies sont à minuit) — garder l'heure courante déplacerait la
    # frontière archive/API au milieu d'une journée et créerait des faux
    # positifs de "trou" sur le jour limite exact.
    earliest_live = pd.Timestamp.today().normalize() - pd.Timedelta(
        days=KRAKEN_MAX_LOOKBACK_DAYS
    )

    pieces: list[pd.Series] = []
    live_start: str | None = start_date

    if start_ts_req < earliest_live:
        # Segment ancien -> archive locale. Découpée à la fenêtre demandée
        # ET tronquée à l'horizon de l'API : l'archive s'étend jusqu'à sa
        # date de génération, donc sans cette troncature, toute fenêtre
        # commençant avant l'horizon serait servie A 100% par l'archive et
        # l'API Kraken ne serait plus jamais consultée — contraire au
        # principe "Kraken reste la source de référence partout où elle
        # peut répondre" (et une même date viendrait d'une source
        # différente selon la fenêtre qui la demande).
        archive = _load_usdt_archive_series()
        piece = archive[
            (archive.index >= start_ts_req)
            & (archive.index <= end_ts_req)
            & (archive.index < earliest_live)
        ]
        if piece.empty or piece.index.min() > start_ts_req + pd.Timedelta(
            days=KRAKEN_COVERAGE_TOLERANCE_DAYS
        ):
            archive_first = (
                archive.index.min().strftime("%Y-%m-%d") if len(archive) else "vide"
            )
            raise RuntimeError(
                f"L'archive locale ({USDT_ARCHIVE_CSV}) ne couvre pas le début de la "
                f"fenêtre demandée ({start_date}) : elle commence le {archive_first}. "
                f"Etends-la (ARCHIVE_START plus ancien dans download_usdt_archive.py) "
                f"plutôt que de continuer avec une fenêtre partielle."
            )
        pieces.append(piece)

        if piece.index.max() >= end_ts_req:
            live_start = None  # l'archive couvre toute la fenêtre, aucun appel API
        else:
            # L'API doit prendre le relais exactement là où l'archive
            # s'arrête ; un trou entre les deux serait une série trouée
            # silencieuse, exactement ce que ce projet refuse.
            junction = piece.index.max() + pd.Timedelta(days=1)
            if junction < earliest_live:
                raise RuntimeError(
                    f"Trou de données USDT entre la fin de l'archive locale "
                    f"({piece.index.max().strftime('%Y-%m-%d')}) et le début de "
                    f"l'historique accessible par l'API Kraken "
                    f"({earliest_live.strftime('%Y-%m-%d')}). Relance "
                    f"download_usdt_archive.py pour étendre l'archive."
                )
            live_start = junction.strftime("%Y-%m-%d")

    if live_start is None:
        series = pd.concat(pieces).sort_index()
        series.name = USDT_TICKER
        return series.groupby(series.index).last()

    since = int(pd.Timestamp(live_start).timestamp())
    end_ts = int(end_ts_req.timestamp())

    dates: list[pd.Timestamp] = []
    closes: list[float] = []

    while True:
        # Throttle + retry sur rate limit gérés dans le helper : ici on ne
        # voit passer que des réponses valides ou des exceptions franches.
        data = _kraken_ohlc_get({"pair": "USDTUSD", "interval": 1440, "since": since})

        # "result" contient DEUX clés : celle de la paire (pas forcément
        # littéralement "USDTUSD", Kraken renvoie souvent un alias interne)
        # et "last" (curseur de pagination). On sélectionne explicitement
        # celle qui n'est pas "last" plutôt que de dépendre de l'ordre
        # d'insertion du JSON, que l'API ne garantit nulle part.
        candles = data["result"][next(k for k in data["result"] if k != "last")]
        if not candles:
            break

        for candle in candles:
            ts = int(candle[0])
            if ts > end_ts:
                break
            dates.append(pd.Timestamp(ts, unit="s"))
            closes.append(float(candle[4]))  # index 4 = close

        last = data["result"]["last"]
        if last == since or candles[-1][0] >= end_ts:
            break
        since = last

    if not closes:
        raise RuntimeError(
            f"Aucun prix USDT renvoyé par l'API Kraken pour {live_start} -> {end_date}."
        )

    api_piece = pd.Series(closes, index=pd.DatetimeIndex(dates), name=USDT_TICKER)

    # Jonction vérifiée sur ce que l'API a REELLEMENT renvoyé, pas
    # seulement sur l'horizon supposé (~700 jours, non contractuel et
    # constaté plutôt vers ~720) : si la première bougie API arrive après
    # live_start, il y a un trou entre l'archive et l'API que le contrôle
    # de début de fenêtre ne verrait pas (le début, lui, vient de
    # l'archive).
    if api_piece.index.min() > pd.Timestamp(live_start) + pd.Timedelta(
        days=KRAKEN_COVERAGE_TOLERANCE_DAYS
    ):
        raise RuntimeError(
            f"Trou à la jonction archive/API : l'API Kraken ne renvoie de l'USDT "
            f"qu'à partir du {api_piece.index.min().strftime('%Y-%m-%d')} alors que "
            f"le segment API devait commencer le {live_start} (horizon réel de "
            f"l'API plus court que prévu). Relance download_usdt_archive.py pour "
            f"étendre l'archive plutôt que de continuer avec une série trouée."
        )
    pieces.append(api_piece)

    # Kraken donne déjà une bougie par jour avec interval=1440, ce groupby
    # est surtout une sécurité si jamais deux bougies partageaient un même
    # jour (ne devrait pas arriver en usage normal).
    series = pd.concat(pieces).sort_index()
    series = series.groupby(series.index).last()
    series.name = USDT_TICKER

    # Vérifications finales sur la série ASSEMBLEE (archive + API) — début,
    # continuité intérieure, fin. Une série qui a l'air complète mais à
    # laquelle il manque des jours serait ensuite rétrécie EN SILENCE pour
    # tous les actifs par la jointure inner de fetch_all_prices :
    # précisément la troncature silencieuse que ce projet refuse.
    first_received = series.index.min()
    if first_received > pd.Timestamp(start_date) + pd.Timedelta(
        days=KRAKEN_COVERAGE_TOLERANCE_DAYS
    ):
        raise RuntimeError(
            f"Données USDT tronquées : l'historique assemblé (archive + API Kraken) "
            f"ne commence que le {first_received.strftime('%Y-%m-%d')} alors que la "
            f"fenêtre demandée commence le {start_date}. Etends l'archive via "
            f"download_usdt_archive.py plutôt que de continuer avec une fenêtre "
            f"partielle."
        )

    internal_gaps = series.index.to_series().diff().dt.days.dropna()
    if (internal_gaps > KRAKEN_COVERAGE_TOLERANCE_DAYS).any():
        worst = series.index[1:][internal_gaps.values > KRAKEN_COVERAGE_TOLERANCE_DAYS][
            0
        ]
        raise RuntimeError(
            f"Trou intérieur dans la série USDT assemblée (jours manquants avant le "
            f"{worst.strftime('%Y-%m-%d')}). Série refusée : regénère l'archive avec "
            f"download_usdt_archive.py et réessaie."
        )

    # Couverture de FIN : bornée à aujourd'hui, car demander une fenêtre
    # qui se termine dans le futur (mode live) donne légitimement une
    # dernière bougie à aujourd'hui, pas à end_date.
    expected_end = min(end_ts_req, pd.Timestamp.today().normalize())
    if series.index.max() < expected_end - pd.Timedelta(
        days=KRAKEN_COVERAGE_TOLERANCE_DAYS
    ):
        raise RuntimeError(
            f"Données USDT tronquées en fin de fenêtre : dernière bougie le "
            f"{series.index.max().strftime('%Y-%m-%d')} pour une fenêtre demandée "
            f"jusqu'au {end_date}. Refus de continuer avec une fenêtre partielle."
        )

    return series


def fetch_all_prices(
    tickers: list[str],
    start_date: str,
    end_date: str,
    strict: bool = False,
) -> pd.DataFrame:
    """
    Récupère les prix pour TOUS les tickers demandés, en choisissant
    automatiquement la bonne source par ticker : Binance pour tout sauf
    USDT, Kraken pour USDT (qui n'a pas de paire directe sur Binance, voir
    fetch_usdt_price_history). Fusionne le tout par date (jointure stricte,
    pas de remplissage de trous).

    Centralise cette logique pour que CHAQUE endroit du code qui a besoin
    de prix (data_fetcher_node, evaluate_predictions, evaluate_backtest_loop,
    calibrate_risk_aversion_delta) fasse exactement la même chose. Avant
    cette fonction, chacun appelait fetch_price_history_binance directement
    de son côté, et USDT avait été oublié dans 3 endroits sur 4 (constaté
    en usage réel : KeyError sur 'USDT-USD' dans evaluate_predictions).
    """
    binance_tickers = [t for t in tickers if t != USDT_TICKER]

    prices = (
        fetch_price_history_binance(
            binance_tickers, start_date, end_date, strict=strict
        )
        if binance_tickers
        else pd.DataFrame()
    )

    if USDT_TICKER in tickers:
        usdt_prices = fetch_usdt_price_history(start_date, end_date)
        prices = (
            prices.join(usdt_prices, how="inner").astype(np.float32)
            if not prices.empty
            else usdt_prices.to_frame()
        )

    return prices


def data_fetcher_node(state: PortfolioState) -> PortfolioState:
    """
    Récupère les prix de clôture pour les tickers du portefeuille (via
    Binance, fenêtre de dates précise) et détermine les capitalisations
    boursières (priors de marché).

    Reste volontairement léger en mémoire : on ne garde que le prix de
    clôture par jour, casté en float32.
    """
    tickers = state.get("tickers", TICKERS)
    strict = state.get("strict_mode", False)

    # Important : on regarde AVANT toute valeur par défaut si l'utilisateur a
    # explicitement fixé une fenêtre (= backtest sur une période passée), pour
    # savoir si le contexte d'actu doit passer en mode "historique" (RSS
    # désactivés, FRED/Fear & Greed en moyenne sur la période) ou rester en
    # mode "live" normal.
    user_fixed_window = bool(state.get("start_date") or state.get("end_date"))

    # Fenêtre par défaut : les 365 derniers jours jusqu'à aujourd'hui (usage
    # "live"/démo). Pour un backtest, passe start_date/end_date explicitement
    # dans le state pour figer une fenêtre précise au lieu de cette valeur
    # glissante.
    end_date = state.get("end_date") or pd.Timestamp.today().strftime("%Y-%m-%d")
    start_date = state.get("start_date") or (
        pd.Timestamp(end_date) - pd.Timedelta(days=365)
    ).strftime("%Y-%m-%d")

    print(
        f"[DataFetcher] Récupération des prix historiques ({start_date} -> {end_date})..."
    )

    try:
        # fetch_all_prices choisit automatiquement la bonne source par
        # ticker (Binance sauf pour USDT, qui vient de Kraken).
        close_prices = fetch_all_prices(tickers, start_date, end_date, strict=strict)

        if close_prices.shape[0] < 30:
            raise ValueError(
                f"Historique insuffisant ({close_prices.shape[0]} points) pour calculer "
                "une matrice de covariance fiable."
            )

        # Market caps réelles via CoinGecko. En fenêtre fixe (backtest), on
        # ESTIME le market cap historique (supply actuelle x prix réel au
        # début de la fenêtre), sinon la version live donnerait la
        # capitalisation d'aujourd'hui mélangée à des prix d'une autre
        # époque. Aucun fallback mocké : la moindre erreur remonte et
        # arrête le pipeline.
        if user_fixed_window:
            price_at_start = close_prices.iloc[0].to_dict()
            market_caps = fetch_market_caps_coingecko_historical(
                tickers, price_at_start
            )
        else:
            market_caps = fetch_market_caps_coingecko(tickers)

        state["price_history"] = close_prices
        state["market_caps"] = market_caps
        state["news_context"] = fetch_news_context(
            strict=strict,
            start_date=start_date if user_fixed_window else None,
            end_date=end_date if user_fixed_window else None,
        )
        # On réécrit les dates effectives dans le state (même si elles
        # viennent de la valeur par défaut glissante), pour que le noeud
        # AI Analyst puisse ancrer sa date d'analyse dans le prompt.
        state["start_date"] = start_date
        state["end_date"] = end_date
        state["error"] = None

        print(
            f"[DataFetcher] OK — {close_prices.shape[0]} points de prix récupérés pour {tickers}"
        )

    except Exception as exc:
        state["error"] = f"[DataFetcher] Echec de la récupération des données : {exc}"
        print(state["error"])
        traceback.print_exc()

    return state
