"""
================================================================================
CONSTITUTION DE L'ARCHIVE LOCALE DE PRIX USDT/USD — download_usdt_archive.py
================================================================================

Pourquoi ce script existe :
    L'API OHLC publique de Kraken (source USDT du pipeline, voir
    fetch_usdt_price_history dans black_litterman.py) ne remonte qu'à environ
    700 jours en arrière depuis aujourd'hui. Les 15 premières périodes du
    backtest (lookbacks dès 2023-07-05) sont donc structurellement
    inaccessibles par cette API. Ce script télécharge une bonne fois les
    données quotidiennes manquantes et les range dans un CSV local
    (data/usdt_usd_daily_archive.csv) que le pipeline utilise UNIQUEMENT pour
    les dates hors de portée de l'API.

Pourquoi Coinbase et pas l'archive OHLCVT officielle de Kraken :
    L'archive Kraken (fichiers trimestriels sur Google Drive, cf. article
    support 360047124832) était le premier choix, mais son compte Drive était
    en "Quota exceeded" (bande passante partagée épuisée, blocage ~24h) au
    moment de la mise en place (2026-07-31), sur TOUS les fichiers. Coinbase
    Exchange cote une vraie paire USDT-USD depuis 2021 et expose ses bougies
    historiques via une API publique sans clé ni limite de profondeur
    (endpoint /products/USDT-USD/candles). C'est une donnée de marché réelle
    d'une autre grande place réglementée — PAS un fallback inventé.

Garde-fou intégré (même principe strict que le reste du projet) :
    Avant d'écrire le fichier, le script CROSS-VALIDE Coinbase contre Kraken
    sur leur fenêtre de recouvrement (l'API Kraken couvre les ~700 derniers
    jours) et refuse d'écrire si l'écart dépasse MAX_DEVIATION_BASIS_POINTS.
    Constaté au premier run (2026-07-31, 690 jours communs) : écart absolu
    moyen 0.95 bp, max 5.90 bp. Un vrai désaccord entre places (dépeg local,
    incident de données) ferait échouer le script plutôt que de polluer le
    backtest silencieusement.

Usage :
    python download_usdt_archive.py
    Re-exécutable à volonté : reconstruit le fichier complet à chaque run
    (ARCHIVE_START -> aujourd'hui), donc sert aussi à ETENDRE l'archive
    quand la jonction avec l'API Kraken risque de se décaler dans le temps.
"""

import os
import sys
import time

import pandas as pd
import requests

# Début de l'archive : environ un mois de marge avant le lookback le plus
# ancien du backtest (2023-07-05, soit 180 jours avant la première date de
# rebalancement du 2024-01-01). Etendre ici si le backtest recule un jour.
ARCHIVE_START = "2023-06-01"

# Bougies quotidiennes publiques de Coinbase Exchange (aucune clé requise).
# Limite documentée : 300 bougies par requête, d'où la pagination.
COINBASE_CANDLES_URL = "https://api.exchange.coinbase.com/products/USDT-USD/candles"
COINBASE_MAX_DAYS_PER_REQUEST = 290  # marge sous la limite de 300

# Seuil de cross-validation contre Kraken, en points de base (1 bp = 0.01%).
# Large par rapport aux ~6 bp max constatés entre les deux places, mais
# assez serré pour détecter un vrai problème de données : pour un stablecoin
# qui vaut ~1.00, un désaccord de 30 bp entre deux grandes places serait
# une anomalie à investiguer, pas un bruit normal.
MAX_DEVIATION_BASIS_POINTS = 30.0

# Recouvrement minimum exigé pour que la cross-validation ait un sens
# statistique. En dessous, on refuse de valider (et donc d'écrire).
MIN_OVERLAP_DAYS = 60

# Fichier de sortie, lu par black_litterman.fetch_usdt_price_history.
# Chemin ancré sur l'emplacement de CE fichier, pas sur le cwd, pour que le
# script soit lançable de n'importe où.
# La racine du DÉPÔT, jamais le dossier de ce fichier : les données
# vivent à la racine et le code dans backend/. Voir backend/chemins.py.
from .chemins import RACINE_PROJET as PROJECT_DIR

OUTPUT_CSV = os.path.join(PROJECT_DIR, "data", "usdt_usd_daily_archive.csv")


def fetch_coinbase_usdt_daily(start_date: str, end_date: str) -> pd.Series:
    """
    Récupère les clôtures quotidiennes USDT-USD sur Coinbase Exchange entre
    deux dates, en paginant par tranches (limite 300 bougies par requête).
    Lève une exception à la moindre erreur HTTP ou si un trou de plus d'un
    jour apparaît dans la série (aucune donnée partielle silencieuse).
    """
    rows = []
    cursor = pd.Timestamp(start_date)
    final_end = pd.Timestamp(end_date)

    while cursor <= final_end:
        chunk_end = min(cursor + pd.Timedelta(days=COINBASE_MAX_DAYS_PER_REQUEST), final_end + pd.Timedelta(days=1))
        response = requests.get(
            COINBASE_CANDLES_URL,
            params={
                "granularity": 86400,  # bougies quotidiennes
                "start": cursor.strftime("%Y-%m-%dT00:00:00Z"),
                "end": chunk_end.strftime("%Y-%m-%dT00:00:00Z"),
            },
            timeout=30,
        )
        response.raise_for_status()
        rows.extend(response.json())  # format : [ts, low, high, open, close, volume]
        cursor = chunk_end
        time.sleep(0.5)  # politesse : bien sous la limite de débit publique de Coinbase

    if not rows:
        raise RuntimeError(f"Aucune bougie USDT-USD renvoyée par Coinbase pour {start_date} -> {end_date}.")

    df = pd.DataFrame(rows, columns=["ts", "low", "high", "open", "close", "volume"])
    df = df.drop_duplicates("ts").sort_values("ts")
    dates = pd.to_datetime(df["ts"], unit="s")

    gaps = dates.diff().dt.days.dropna()
    if (gaps > 1).any():
        holes = dates[gaps > 1].dt.strftime("%Y-%m-%d").tolist()
        raise RuntimeError(
            f"Trou(s) dans la série Coinbase (jours sans bougie) autour de : {holes}. "
            "Refus d'écrire une archive à trous."
        )

    return pd.Series(df["close"].values, index=pd.DatetimeIndex(dates), name="close")


def cross_validate_against_kraken(coinbase_series: pd.Series) -> None:
    """
    Compare les clôtures Coinbase aux clôtures Kraken (via le pipeline
    existant, donc exactement la même source que le backtest) sur la fenêtre
    où les deux existent. Lève si le recouvrement est trop court ou si
    l'écart dépasse le seuil — dans ce cas rien n'est écrit sur disque.
    """
    # Import ici et pas en tête de fichier : black_litterman tire des
    # dépendances lourdes (langchain, pypfopt) inutiles au téléchargement
    # pur, et l'import réciproque serait un risque de cycle.
    sys.path.insert(0, PROJECT_DIR)
    from backend.black_litterman import (
        KRAKEN_MAX_LOOKBACK_DAYS,
        fetch_usdt_price_history,
    )

    overlap_start = (pd.Timestamp.today() - pd.Timedelta(days=KRAKEN_MAX_LOOKBACK_DAYS - 10)).strftime("%Y-%m-%d")
    overlap_end = min(coinbase_series.index.max(), pd.Timestamp.today() - pd.Timedelta(days=1)).strftime("%Y-%m-%d")

    kraken = fetch_usdt_price_history(overlap_start, overlap_end)
    joined = coinbase_series.to_frame("coinbase").join(kraken.to_frame("kraken"), how="inner").dropna()

    if len(joined) < MIN_OVERLAP_DAYS:
        raise RuntimeError(
            f"Recouvrement Coinbase/Kraken trop court ({len(joined)} jours < {MIN_OVERLAP_DAYS}) "
            "pour une cross-validation sérieuse. Archive NON écrite."
        )

    deviation_bp = (joined["coinbase"] - joined["kraken"]).abs() * 1e4
    print(
        f"[CrossValidation] {len(joined)} jours communs : écart moyen "
        f"{deviation_bp.mean():.2f} bp, max {deviation_bp.max():.2f} bp "
        f"(seuil {MAX_DEVIATION_BASIS_POINTS:.0f} bp)"
    )
    if deviation_bp.max() > MAX_DEVIATION_BASIS_POINTS:
        worst_day = deviation_bp.idxmax().strftime("%Y-%m-%d")
        raise RuntimeError(
            f"Ecart Coinbase/Kraken de {deviation_bp.max():.1f} bp le {worst_day}, "
            f"au-delà du seuil de {MAX_DEVIATION_BASIS_POINTS:.0f} bp. Les deux places "
            "sont en désaccord : à investiguer manuellement. Archive NON écrite."
        )


def main() -> None:
    # Borné à HIER : la bougie du jour n'est pas encore clôturée, la figer
    # dans l'archive stockerait une valeur non définitive comme définitive
    # (relevé en revue). L'API Kraken en direct couvre de toute façon les
    # dates récentes, aujourd'hui inclus.
    end_date = (pd.Timestamp.today() - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    print(f"[Archive] Téléchargement Coinbase USDT-USD {ARCHIVE_START} -> {end_date}...")
    series = fetch_coinbase_usdt_daily(ARCHIVE_START, end_date)
    print(f"[Archive] {len(series)} bougies reçues ({series.index.min().date()} -> {series.index.max().date()})")

    cross_validate_against_kraken(series)

    os.makedirs(os.path.dirname(OUTPUT_CSV), exist_ok=True)
    out = series.to_frame("close")
    out.insert(0, "date", out.index.strftime("%Y-%m-%d"))
    out["source"] = "coinbase-exchange"  # provenance explicite, colonne auto-documentée
    out.to_csv(OUTPUT_CSV, index=False)
    print(f"[Archive] Ecrit : {OUTPUT_CSV} ({len(out)} lignes, source coinbase-exchange, cross-validée Kraken)")


if __name__ == "__main__":
    main()
