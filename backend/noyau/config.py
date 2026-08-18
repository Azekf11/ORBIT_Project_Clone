"""Constantes et réglages du moteur quantitatif.

**Un paramètre n'a de sens qu'avec la raison qui l'a fixé**, et c'est
pourquoi ils vivent tous ici plutôt que dispersés près de leur usage : le
projet a un test (`test_audit_parametres.py`) qui les épingle à leur valeur
auditée, et une valeur qu'on ne retrouve pas ne s'audite pas.
"""

from __future__ import annotations

import os

# ==============================================================================
# 0. CONFIGURATION GLOBALE
# ==============================================================================
# Racine du DÉPÔT — importée, plus recalculée.
#
# **Toujours ancrer un chemin au fichier, jamais au terminal.** Un script
# lancé par chemin absolu depuis un autre dossier cherchait
# `backtest_progress.json` à côté du terminal et annonçait « le bras A n'existe
# pas » alors qu'il était bien là.
#
# Le double `dirname` écrit ici donnait la racine tant que `noyau/` y vivait ;
# depuis `backend/noyau/`, il donne `backend/` — où aucune donnée ne se trouve.
# C'est exactement la classe de faute que `backend/chemins.py` supprime en
# n'ayant qu'UN endroit qui décide.
# Ré-exporté volontairement : `tests/test_chemins.py` vérifie que
# `noyau.config.RACINE_PROJET` et `chemins.RACINE_PROJET` désignent bien la
# même chose. Le supprimer parce qu'il « n'est pas utilisé ici » rouvrirait
# la divergence de racines que ce test existe pour interdire.
from ..chemins import RACINE_PROJET, charger_env  # noqa: F401

# ⚠️ `charger_env` et non `load_dotenv()` nu : le second cherche depuis le
# DOSSIER COURANT en remontant, donc il trouve le `.env` d'un projet voisin
# aussi bien que le nôtre. `charger_env` ne lit que la racine du dépôt.
charger_env()

TICKERS: list[str] = ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "USDT-USD"]

# USDT n'a pas de paire directe sur Binance (il sert lui-même de monnaie de
# cotation pour presque toutes les autres paires), donc son prix est
# récupéré séparément via Kraken (voir fetch_usdt_price_history) plutôt
# que par fetch_price_history_binance comme les 4 autres tickers.
USDT_TICKER = "USDT-USD"

# Poids maximum autorisé pour USDT dans l'optimiseur. Sans ça, un actif à
# volatilité quasi nulle peut écraser toute l'allocation dans un calcul
# mean-variance (il a l'air d'un "repas gratuit" mathématiquement), ce
# qu'on avait identifié comme risque avant même de l'intégrer.
USDT_MAX_WEIGHT = 0.30

# Fenêtre glissante d'ESTIMATION : la profondeur d'historique sur laquelle on
# calcule la covariance et les vues, à chaque rebalancement.
#
# ⚠️ **Elle vit ici, et non plus dans `backtest.py`, parce qu'elle était
# déclarée DEUX fois.** `service/etat.py` en portait sa propre copie (« la
# même que le backtest », promettait le commentaire — rien ne le tenait), et
# la conséquence était sournoise : le CALCUL de l'état du jour lisait la
# copie, tandis que l'étiquette `engine_version` — celle qu'on estampille sur
# chaque portefeuille sauvegardé — lisait le MOTEUR. Changer la fenêtre du
# moteur aurait donc fait mentir l'étiquette sur la valeur réellement
# employée, dans une table append-only dont l'argument EST la
# reproductibilité.
#
# `config.py` est le bon endroit : c'est déjà là que vivent les autres
# paramètres du moteur (`USDT_MAX_WEIGHT`, `RISK_AVERSION_DELTA`,
# `CRYPTO_RISK_FREE_RATE`), et le module est assez léger pour être importé
# par la couche HTTP sans réveiller pandas — ce que `backtest.py`, lui,
# n'aurait pas permis.
BACKTEST_LOOKBACK_DAYS = 180

# Mapping ticker -> paire Binance. A compléter si tu ajoutes d'autres tickers.
BINANCE_SYMBOL_BY_TICKER: dict[str, str] = {
    "BTC-USD": "BTCUSDT",
    "ETH-USD": "ETHUSDT",
    "SOL-USD": "SOLUSDT",
    "XRP-USD": "XRPUSDT",
}
BINANCE_KLINES_URL = "https://api.binance.com/api/v3/klines"

# Aversion au risque (delta) utilisée pour le prior de marché.
# En toute rigueur on la calibrerait via market_implied_risk_aversion() sur un
# indice de marché (ex: total crypto market cap). Faute d'indice propre au
# marché crypto facilement accessible en pratique, on fixe une valeur
# standard couramment utilisée (2.5). A affiner si besoin.
RISK_AVERSION_DELTA = 2.5

# Taux "sans risque" utilisé dans le modèle Black-Litterman (prior de marché
# ET optimisation Sharpe). Choix : reste à 0.0 partout, pour rester simple et
# cohérent, plutôt que d'utiliser le rendement du prêt de stablecoins comme
# proxy (ce qu'on avait fait dans une version précédente).
# L'USDT est traité séparément : ce sera un actif à faible risque ajouté
# plus tard directement dans le portefeuille optimisé (BTC/ETH/SOL/XRP/USDT),
# pas une référence "sans risque" injectée dans la formule. Les deux idées
# ne doivent pas être mélangées, d'où ce choix.
CRYPTO_RISK_FREE_RATE = 0.0

# Les cryptos cotent 7j/7 : l'annualisation se fait sur 365 jours, pas sur
# les 252 jours ouvrés hérités des marchés actions (défaut de PyPortfolioOpt).
CRYPTO_DAYS_PER_YEAR = 365

# CoinGecko utilise ses propres identifiants ("bitcoin", pas "BTC-USD").
# A completer si tu ajoutes d'autres tickers plus tard.
COINGECKO_ID_BY_TICKER: dict[str, str] = {
    "BTC-USD": "bitcoin",
    "ETH-USD": "ethereum",
    "SOL-USD": "solana",
    "XRP-USD": "ripple",
    "USDT-USD": "tether",
}

# Clé Demo CoinGecko (gratuite, sans carte bancaire, mais nécessite un compte
# et une clé depuis mi-2025 : https://www.coingecko.com/en/developers/dashboard)
COINGECKO_API_KEY = os.environ.get("COINGECKO_API_KEY")

# Sources du contexte donné à l'IA. Toutes gratuites, toutes réelles, chacune
# indépendamment optionnelle en mode non strict (si une échoue, elle est
# juste omise, jamais remplacée par une valeur inventée).

# 1. Actu crypto (RSS, sans clé)
NEWS_RSS_URL = "https://cointelegraph.com/rss"
NEWS_HEADLINE_COUNT = 6

# 2. Actu monde/macro/politique (RSS, sans clé) : ajoutée pour donner à l'IA
# un contexte plus large que la seule sphère crypto (taux, guerres,
# élections... tout ce qui peut faire bouger le marché indirectement)
BBC_WORLD_RSS_URL = "https://feeds.bbci.co.uk/news/world/rss.xml"

# 3. FRED (Federal Reserve Economic Data) : vrai taux directeur US en chiffre,
# pas du texte à interpréter. Nécessite une clé gratuite (inscription sur
# fred.stlouisfed.org/docs/api/api_key.html), contrairement aux 2 flux RSS.
FRED_API_KEY = os.environ.get("FRED_API_KEY")
FRED_SERIES_ID = "FEDFUNDS"  # taux des fonds fédéraux, mensuel
FRED_API_URL = "https://api.stlouisfed.org/fred/series/observations"

# 4. Fear & Greed Index crypto (alternative.me), gratuit, sans clé
FEAR_GREED_API_URL = "https://api.alternative.me/fng/"

# Utilisé uniquement si TOUTES les sources ci-dessus échouent ET qu'on n'est
# pas en strict_mode : un texte qui dit honnêtement "je n'ai rien pu
# récupérer", jamais un faux contenu qui se ferait passer pour une vraie actu.
NEWS_UNAVAILABLE_PLACEHOLDER = (
    "Aucun contexte d'actualité/macro n'a pu être récupéré pour cette "
    "exécution (échec de toutes les sources)."
)

# Modèle utilisé pour le noeud AI Analyst : Llama 3.1 8B via Groq, gratuit,
# et surtout coupure de connaissances fin 2023 (décembre 2023), ce qui
# garantit qu'il ne peut pas "connaître" une période testée après cette
# date. C'est le point central de ce script : un test sur 2024 ou plus tard
# est un vrai test à l'aveugle, contrairement à un modèle comme Gemini dont
# la coupure est trop récente pour ça.
GROQ_MODEL_NAME = "llama-3.1-8b-instant"

# Nombre de fois qu'on interroge l'IA pour la même question, pour mesurer une
# vraie dispersion de réponses (voir LLM_SAMPLING_TEMPERATURE juste en dessous,
# indispensable pour que cette dispersion existe) et calculer une confiance à
# partir de cette dispersion plutôt que d'une auto-évaluation. Le papier
# LLM-BLM utilisait 100 répétitions. Passé de 20 à 10 (même valeur que
# BACKTEST_N_LLM_SAMPLES) : avec 5 tickers maintenant (USDT en plus), chaque
# appel coûte plus de tokens, le quota journalier Groq (500k tokens/jour)
# se vidait avant la fin des 20 appels (constaté en test réel, plantage à
# l'appel 8/20). Avec 10, un test isolé complet tient dans le quota.
N_LLM_SAMPLES = 10

# Nombre d'appels réduit, utilisé SPECIFIQUEMENT quand on tourne dans la
# boucle de backtest (détecté via prediction_horizon_days). La boucle
# enchaîne beaucoup de rebalancements, chacun consommant N appels : avec
# N_LLM_SAMPLES=20 partout, le plafond quotidien de tokens Groq (constaté en
# usage réel : 500 000 tokens/jour sur le tier gratuit) se vide en quelques
# périodes seulement. Réduire à 10 ici double grossièrement le nombre de
# périodes qu'on peut tester avant d'épuiser le quota du jour.
BACKTEST_N_LLM_SAMPLES = 10

# Température utilisée SPECIFIQUEMENT pour les N_LLM_SAMPLES appels répétés.
# ATTENTION, contre-intuitif : temperature=0 (utilisé partout ailleurs dans
# ce projet pour la stabilité) casserait totalement la technique des N
# répétitions. temperature=0 force le modèle à toujours choisir le token le
# plus probable, donc sur une inférence déterministe (vLLM/Groq), 20 appels
# identiques donnent 20 réponses identiques : aucune dispersion à mesurer,
# confiance artificiellement à 1.0 à chaque fois (constaté en test réel).
# Il faut au contraire un peu d'aléatoire ICI pour que la dispersion entre
# les N réponses ait un sens à mesurer. 0.7 est un choix courant pour ce
# genre d'échantillonnage (assez de variabilité réelle, sans réponses
# incohérentes).
LLM_SAMPLING_TEMPERATURE = 0.7

# Nombre de tentatives pour UN appel individuel avant de l'abandonner. Avec
# LLM_SAMPLING_TEMPERATURE > 0, le modèle peut de temps en temps mal
# formater sa sortie structurée (constaté en test réel : erreur Groq
# "Failed to call a function"). Sans retry, un seul appel raté sur 20 fait
# planter tout le noeud, alors que les 19 autres avaient réussi.
MAX_LLM_RETRIES_PER_SAMPLE = 3

# Petite pause entre chaque appel de la boucle N_LLM_SAMPLES, pour rester
# sous la limite de débit gratuite de Groq (429 Too Many Requests, constaté
# en usage réel après plusieurs tests consécutifs dans la même session).
# Mieux vaut ralentir nous-mêmes que de taper la limite et laisser la
# librairie Groq réessayer automatiquement en silence (ce qui donne
# l'impression que le script est bloqué).
LLM_CALL_DELAY_SECONDS = 1.0


class GroqDailyQuotaExceeded(Exception):
    """
    Levée quand Groq renvoie une limite de TOKENS PAR JOUR (TPD), pas une
    limite par minute. Contrairement à un 429 classique (RPM), retenter
    dans la minute ne sert à rien : le message d'erreur donne des temps
    d'attente de plusieurs minutes, et le quota ne se réinitialise vraiment
    qu'après ~24h. Constaté en usage réel : le script s'est acharné à
    retenter 3 fois par appel sur 2 périodes entières de la boucle de
    backtest, pour rien, avant qu'on ajoute cette détection.
    """


# Convertit un écart-type de rendements en confiance [0,1] pour Black-Litterman
# (PyPortfolioOpt avec omega="idzorek" attend une confiance dans cet
# intervalle, pas une variance brute comme dans l'implémentation du papier).
# Choix arbitraire mais documenté : std=0 -> confiance 1.0, std croissant ->
# confiance qui tend vers 0. LLM_CONFIDENCE_SCALE contrôle la vitesse de
# décroissance (plus haut = confiance qui chute plus vite avec la dispersion).
LLM_CONFIDENCE_SCALE = 5.0

# ──────────────────────────────────────────────────────────────────────────
# τ (tau) de Black-Litterman — EXPLICITE, plus un défaut de bibliothèque
# ──────────────────────────────────────────────────────────────────────────
#
# PyPortfolioOpt applique 0.05 quand on ne dit rien : un défaut hérité des
# marchés actions, exactement le genre de valeur qu'un audit doit débusquer.
# Ici il est écrit, et la valeur est CELLE QUI ÉTAIT DÉJÀ APPLIQUÉE — poser
# le nombre ne change donc aucun chiffre publié.
#
# **Ce que l'audit a établi, et qui est contre-intuitif : τ est presque
# inerte dans cette configuration.** Avec `omega="idzorek"`, PyPortfolioOpt
# calcule Ω_k = τ · α_k · PΣPᵀ (Walters 2014, formule 41). Les deux termes du
# posterior — (τΣ)⁻¹ et Ω⁻¹ — s'échelonnent alors en 1/τ, et τ s'annule
# exactement dans la moyenne posterior. Mesuré sur le vrai chemin de code :
# rendements posterior IDENTIQUES de τ=0,01 à τ=1,0.
#
# Il survit en revanche dans `bl_cov()`, que l'optimiseur consomme. Écart
# mesuré sur les poids finaux : 0,1 pt entre τ=0,01 et τ=0,05, mais 1,8 pt à
# τ=1,0. Le fixer bas et explicitement est donc à la fois sans effet sur les
# résultats publiés et une protection contre une future dérive.
#
# **Conséquence à retenir** : l'arbitrage prior ↔ vue ne se pilote PAS par τ
# dans ce projet, il se pilote par la confiance. C'est ce qui justifie
# `confidence_sensitivity.py` — et ce qui rend le plafond ci-dessous
# important.
TAU_BLACK_LITTERMAN = 0.05

# ──────────────────────────────────────────────────────────────────────────
# Plafond de confiance — la divergence d'Idzorek
# ──────────────────────────────────────────────────────────────────────────
#
# Idzorek pose α = (1 − confiance) / confiance. À confiance = 1, α = 0, donc
# **Ω = 0 : la vue est traitée comme une CERTITUDE et le prior de marché est
# intégralement écrasé.** Mesuré : posterior BTC = +2,000 % pour une vue de
# +2,00 %, alors que le prior d'équilibre disait +3,74 %.
#
# Et ce cas arrive sur des données réelles. `confiance = 1/(1 + 5·dispersion)`
# vaut exactement 1,000 quand les N réponses du modèle sont IDENTIQUES :
#   - campagne publiée : 2 cas sur 155, tous deux USDT (bénin — un stablecoin
#     a réellement une dispersion nulle et une vue nulle) ;
#   - campagne du bras C : BTC-USD (2025-12-21), XRP-USD (2026-01-20) et
#     USDT-USD (2026-04-20) — sur les deux premiers, le prior compte.
#
# Trois réponses identiques d'un modèle de 8 milliards de paramètres ne sont
# pas une certitude : c'est un mode de collapse. Le plafond existe pour
# refuser cette lecture.
#
# ✅ **ACTIVÉ le 2026-08-06**, une fois la campagne du bras C complète et
# versionnée — c'était la condition, et elle est tenue. Les quatre prédictions
# du préenregistrement 14 tiennent : écart de poids médian 0,000 pt, maximal
# 2,635 pt, effet sur le net +0,38 pt sur 31 périodes, USDT sous 0,1 pt.
#
# ⚠️ **Correction de PRINCIPE, pas de performance.** Ces +0,38 pt valent
# ~0,01 % par période, très au-dessous du seuil de détection du plan
# (expérience 13). Écrire « le plafond améliore le rendement » serait
# indéfendable.
#
# Rien de rétroactif : `backtest_progress.json`, `backtest_results.json` et
# `agents_campaign_progress.json` sont inchangés. La campagne du bras C a été
# collectée SOUS `CONFIANCE_MAX = 1.0`, et ses trois confiances à 1,000 sont
# donc réelles dans les données publiées.
#
# Verdict complet : `experiments/preenregistrements/14-plafond-de-confiance.md`.
CONFIANCE_MAX = 0.95
