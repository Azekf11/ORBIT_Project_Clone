"""Ce que plusieurs routes calculent, calculé UNE fois.

Instantané de marché, état du jour, fraîcheur des vues, poids d'équilibre,
arrondi à somme un, part du chemin prior → vue. Aucune de ces fonctions ne
connaît HTTP : elles prennent des données et rendent des données, ce qui les
rend testables sans monter de serveur — et c'est comme ça que les tests du
projet les exercent déjà.

**Les imports lourds restent différés.** `black_litterman` tire pandas, pypfopt
et langchain ; les charger à l'import de ce module rendrait le démarrage du
serveur pénible alors que la majorité des requêtes ne sert que des fichiers.
"""

import datetime
import json
import os
import sys
import threading

# Fenêtre d'estimation. La même que le backtest : un état du jour calculé sur
# une autre profondeur d'historique ne serait pas comparable aux 31 périodes.
#
# ⚠️ **Elle est LUE, plus recopiée — et la copie était pire qu'une redite.**
# Ce commentaire promettait déjà « la même que le backtest » ; rien ne le
# tenait. Le CALCUL de l'état du jour lisait la copie, tandis que
# `version_du_moteur()` — l'étiquette estampillée sur chaque portefeuille
# sauvegardé — lisait le MOTEUR. Déplacer la fenêtre côté moteur aurait donc
# fait mentir l'étiquette sur la valeur réellement employée, dans une table
# append-only dont l'argument EST la reproductibilité.
#
# ⚠️ On importe `noyau.config` et NON `black_litterman` : l'en-tête de ce
# module impose de garder les imports lourds différés (pandas, pypfopt), et
# `config` ne tire que `os`. C'est la raison pour laquelle la constante a
# déménagé de `noyau/backtest.py` vers `noyau/config.py`.
from ..noyau.config import BACKTEST_LOOKBACK_DAYS as LOOKBACK_JOURS
from . import archive_marche, messages
from .fichiers import AGENTS_FILE, PROJECT_DIR, RESULTS_FILE

# ==============================================================================
# Une exécution de la chaîne d'agents à la fois
# ==============================================================================
#
# Deux chaînes simultanées se disputeraient le même quota, écriraient dans le
# même journal, et l'interface montrerait un mélange des deux sans moyen de les
# distinguer.
verrou_execution = threading.Lock()
execution_en_cours: "threading.Thread | None" = None


# ==============================================================================
# Instantané de marché mis en cache
# ==============================================================================
#
# Le recalcul a besoin des prix et des capitalisations. Les rechercher à chaque
# ajustement de curseur serait intenable : l'utilisateur fait glisser son doigt,
# cela déclencherait des dizaines d'appels à Binance et Kraken — ce dernier
# ayant en plus un espacement imposé de 1,5 s entre requêtes.
#
# On les récupère donc UNE fois, à la première demande, et on les garde en
# mémoire. La fenêtre vient du rapport d'agents, pour que le recalcul porte
# exactement sur les mêmes données que la recommandation affichée : sinon on
# comparerait deux allocations issues de marchés différents.
snapshot_cache: dict = {}

# ==============================================================================
# L'état du marché À LA DATE DU JOUR
# ==============================================================================
#
# Distinction structurante du projet : il y a TROIS horloges, et les confondre
# est la seule façon de mentir sans écrire un chiffre faux.
#
#   1. Le MARCHÉ — recalculé à chaque lancement, à la date du système. Prix,
#      capitalisations, covariance, prior d'équilibre. Aucun appel de modèle,
#      donc aucun quota consommé et aucune raison de ne pas le rafraîchir.
#   2. Les VUES — datées. Elles viennent d'un appel de modèle qui a eu lieu un
#      jour donné, et elles ne se régénèrent pas toutes seules. Leur ÂGE fait
#      partie de la donnée : appliquer à aujourd'hui des vues qui annonçaient un
#      horizon de 30 jours et en ont 45 est une extrapolation hors de leur
#      propre fenêtre, et l'interface doit le dire.
#   3. La RECHERCHE — les 31 périodes publiées, gelées par principe. Elles ne
#      bougent jamais, et surtout pas parce qu'on a lancé le serveur un autre
#      jour.
#
# Le défaut que ça corrige était visible à l'œil : le site affichait
# `date_analyse` — le jour où la chaîne d'agents avait tourné — comme si c'était
# l'état du marché. Quatre jours plus tard, il montrait toujours le même prix du
# Bitcoin sans que rien ne le signale.
today_cache: dict = {}

# ==============================================================================
# ⚠️ AMPLIFICATION VERS LES SOURCES — mesurée le 2026-08-11
# ==============================================================================
#
# `etat_du_jour` appelle DIRECTEMENT `fetch_all_prices` (Binance + Kraken) et
# `fetch_market_caps_coingecko` : il n'emprunte pas le cache de
# `market_snapshot`. Et `today_cache` était vidé avant chaque écriture, donc il
# ne gardait qu'UNE entrée.
#
# Conséquence : deux valeurs de paramètre alternées suffisaient à faire manquer
# le cache à CHAQUE requête, et chaque manque repartait sur le réseau. Le
# limiteur borne à 60 requêtes/minute et par adresse — soit **3 600 allers vers
# les sources par heure et par visiteur**, sur des paliers gratuits dont l'un
# impose déjà 1,5 s entre appels. Le risque n'est pas la mémoire du serveur :
# c'est de faire bannir la clé du propriétaire.
#
# Deux bornes, et aucune ne change un seul chiffre :
#
#   1. **la mémoïsation est à clé EXACTE** — même date, mêmes tickers, même
#      début ⇒ même appel, donc même résultat. Aucune approximation, aucun
#      arrondi de fenêtre : on ne rejoue pas un appel identique, c'est tout.
#      (Une version « on tranche une fenêtre plus large » a été écartée : elle
#      supposerait que `fetch_all_prices` rend exactement les mêmes lignes
#      qu'un appel direct, ce qui n'est vérifiable qu'avec le réseau — et la
#      suite est hors ligne par principe.) ;
#   2. **les capitalisations ne dépendent NI de l'horizon NI du lookback.**
#      Elles sont donc mémoïsées à la journée : quels que soient les
#      paramètres, CoinGecko n'est appelé qu'une fois par jour.
#
# Les trois caches sont BORNÉS et remis à zéro au changement de date : un
# processus qui tourne des semaines ne doit pas grossir indéfiniment.
MAX_ENTREES_CACHE = 8

prix_cache: dict = {}
caps_cache: dict = {}

# ⚠️ Le verrou des COLLECTES, à ne pas confondre avec `verrou_execution`
# (qui borne la chaîne d'agents, plus haut).
#
# Les routes de calcul sont des fonctions SYNCHRONES : FastAPI les exécute
# dans son threadpool, donc plusieurs requêtes traversent réellement ce
# module en même temps — un seul worker uvicorn n'y change rien. Sans ce
# verrou, N visiteurs arrivant ensemble sur une instance dont le cache est
# froid font N trajets vers Binance, Kraken et CoinGecko : le cache ne
# protège que ceux qui arrivent APRÈS le premier retour.
#
# C'est exactement le cas du démarrage : le front charge `/today`, `/risk` et
# `/recommend` en parallèle. Le verrou fait attendre les suivants, qui
# relisent alors le cache au lieu de repayer la collecte.
_verrou_collecte = threading.Lock()


def _ranger(cache: dict, cle, valeur):
    """Écrit dans un cache BORNÉ — la plus ancienne entrée sort.

    `dict` conserve l'ordre d'insertion depuis Python 3.7 : la première clé est
    donc la plus anciennement écrite. Huit entrées suffisent très largement au
    trafic réel (une poignée de combinaisons de paramètres), et l'important est
    qu'il y ait un plafond du tout.
    """
    if cle not in cache and len(cache) >= MAX_ENTREES_CACHE:
        del cache[next(iter(cache))]
    cache[cle] = valeur


def _vider_si_autre_jour(cache: dict, aujourdhui: str):
    """Un cache indexé par date ne doit garder QUE la date en cours."""
    for cle in [c for c in cache if c[0] != aujourdhui]:
        del cache[cle]


def prix_memoises(tickers, aujourdhui: str, debut: str):
    """Les prix de la fenêtre `debut → aujourd'hui`, collectés AU PLUS une fois.

    ⚠️ **Le défaut que ça ferme est une non-reproductibilité**, mesurée le
    2026-08-11 sur le conteneur de production : deux appels IDENTIQUES à
    `/api/today` rendaient des posteriors différents. Le bloc `marche` était
    bien stable — c'est `_posterior_du_jour` qui refaisait un aller vers
    Binance et Kraken, non mémoïsé, et la dernière bougie bougeait entre les
    deux. Écarts de l'ordre de 1e-8 en relatif, donc invisibles à l'œil et
    parfaitement réels : sur un produit dont l'argument est la
    reproductibilité, deux réponses différentes à la même question est un
    défaut de fond.

    Effet second, moins subtil : `/api/today` faisait DEUX collectes de prix
    par requête au lieu d'une.
    """
    from .. import black_litterman as bl  # import différé : voir l'en-tête

    _vider_si_autre_jour(prix_cache, aujourdhui)
    cle = (aujourdhui, tuple(tickers), debut)
    if cle in prix_cache:
        return prix_cache[cle]
    with _verrou_collecte:
        # Relecture SOUS le verrou. Sans elle, le verrou ne ferait que mettre
        # les collectes à la queue leu leu au lieu de les éviter : chaque fil
        # qui a attendu repartirait sur le réseau alors que le premier vient
        # de ranger le résultat.
        if cle in prix_cache:
            return prix_cache[cle]
        print(f"[API] État du marché au {aujourdhui} (fenêtre {debut} -> {aujourdhui})")
        prix = bl.fetch_all_prices(list(tickers), debut, aujourdhui, strict=True)
        _ranger(prix_cache, cle, prix)
        return prix


def caps_memoisees(tickers, aujourdhui: str):
    """Les capitalisations du jour, collectées AU PLUS une fois.

    Elles ne dépendent NI de l'horizon NI du lookback : une seule visite chez
    CoinGecko par jour, quels que soient les paramètres de la requête. Extrait
    de `etat_du_jour` pour porter le même verrou que les prix — c'est le
    fetcher le plus lent des trois, et celui qui a déjà fait tomber une course
    entière sur un « Read timed out ».
    """
    from .. import black_litterman as bl  # import différé : voir l'en-tête

    _vider_si_autre_jour(caps_cache, aujourdhui)
    cle = (aujourdhui, tuple(tickers))
    if cle in caps_cache:
        return caps_cache[cle]
    with _verrou_collecte:
        if cle in caps_cache:
            return caps_cache[cle]
        caps = bl.fetch_market_caps_coingecko(list(tickers))
        _ranger(caps_cache, cle, caps)
        return caps


def vider_les_caches() -> None:
    """Remet à zéro TOUS les caches d'état — le point unique.

    Il existe pour les tests, et sa forme est délibérée : ils comptent les
    appels réseau réellement émis, donc un cache oublié entre deux cas leur
    fait mesurer zéro appel là où ils en attendent un. Les vider un par un
    depuis chaque test rend cette panne inévitable au prochain cache ajouté —
    ce qui est exactement ce qui vient d'arriver.
    """
    for cache in (snapshot_cache, today_cache, prix_cache, caps_cache):
        cache.clear()


def date_du_jour() -> str:
    """La date du système, en ISO. Isolée pour être remplaçable dans les tests."""
    return datetime.date.today().isoformat()


def _signature_du_rapport() -> float:
    """L'identité du rapport d'agents COURANT, pour la clé du cache du jour.

    ⚠️ Le défaut que cette fonction ferme a été constaté en REGARDANT la démo
    publique tourner (2026-08-11) : la chaîne finit sous les yeux du visiteur,
    écrit son nouveau rapport… et l'écran Overview continue d'afficher
    « Views · 5 d old » avec l'ancien posterior jusqu'au LENDEMAIN — le cache
    du jour, indexé par la seule date, ne pouvait pas savoir que le rapport
    avait changé.

    Le mtime du fichier est la signature exacte de cet événement : il change
    quand une exécution écrit, jamais autrement, et le lire ne coûte ni réseau
    ni parsing. Le recalcul déclenché derrière réutilise l'instantané de
    marché du jour (`snapshot_cache`, indexé par la date seule — les PRIX ne
    dépendent pas du rapport) : rafraîchir le posterior après une course ne
    coûte donc AUCUN appel réseau, seulement les mathématiques.
    """
    try:
        return os.path.getmtime(AGENTS_FILE)
    except OSError:
        return 0.0


def fenetre_de_calcul(report: dict) -> tuple[str, str]:
    """La fenêtre sur laquelle les routes de calcul travaillent : (début, fin).

    **Deux régimes, et les confondre est le défaut que ce bloc corrige.**

    En mode `live`, le rapport d'agents n'est qu'une source de VUES ; le marché,
    lui, est celui d'aujourd'hui. La fenêtre glisse donc jusqu'à la date du
    système. C'est ce qui distingue un outil d'une capture d'écran : relancé
    demain, le serveur repart des prix de demain sans qu'on ait rien à faire.

    En mode `backtest`, le rapport décrit une période passée qu'on rejoue. Y
    injecter le marché d'aujourd'hui n'aurait aucun sens — la fenêtre reste
    celle du rapport.

    Détail qui compte : c'est la DURÉE de la fenêtre du rapport qui est
    conservée, pas sa date de début. Garder `fenetre_debut` fixe en faisant
    avancer la fin allongerait l'historique d'estimation d'un jour par jour, et
    changerait donc silencieusement un paramètre que
    `docs/research/audit-des-parametres.md` épingle. Même profondeur, glissée.
    """
    debut, fin = report["fenetre_debut"], report["date_analyse"]
    if report.get("mode") == "backtest":
        return debut, fin

    duree = (
        datetime.date.fromisoformat(fin) - datetime.date.fromisoformat(debut)
    ).days or LOOKBACK_JOURS
    aujourdhui = date_du_jour()
    nouveau_debut = (
        datetime.date.fromisoformat(aujourdhui) - datetime.timedelta(days=duree)
    ).isoformat()
    return nouveau_debut, aujourdhui


def market_snapshot():
    """Renvoie (prix, capitalisations, horizon) pour la fenêtre de calcul."""
    if not os.path.exists(AGENTS_FILE):
        # Exception INTERNE, et elle peut rester technique — mais PAS pour
        # la raison que ce commentaire donnait. Les routes ne la « traduisent »
        # pas : elles la passent à `erreur_actionnable`, qui rend une phrase
        # PRODUIT et journalise la cause. Le nom de fichier reste donc au
        # journal du serveur.
        #
        # ⚠️ La distinction compte pour qui écrira la prochaine exception :
        # ce n'est pas la route qui protège, c'est le composeur de message. Un
        # commentaire qui garantit une isolation par le mauvais mécanisme fait
        # écrire le suivant en confiance — et l'audit a trouvé cette promesse
        # fausse avant que le correctif ne la rende vraie.
        raise RuntimeError("agents_report.json is missing")
    with open(AGENTS_FILE) as f:
        report = json.load(f)

    start, end = fenetre_de_calcul(report)
    tickers = report["tickers"]
    key = (start, end, tuple(tickers))
    if key in snapshot_cache:
        return snapshot_cache[key]

    sys.path.insert(0, PROJECT_DIR)
    import backend.black_litterman as bl  # import différé : voir l'en-tête

    with _verrou_collecte:
        # Relecture sous le verrou : même raison que dans `prix_memoises`.
        # Ici elle compte davantage — cette collecte est la plus lourde des
        # trois, et `/api/risk`, `/api/recompute` et `/api/recommend` y
        # entrent tous les trois.
        if key in snapshot_cache:
            return snapshot_cache[key]
        print(f"[API] Instantané de marché {start} -> {end} "
              "(mis en cache pour les recalculs)")
        prices = bl.fetch_all_prices(tickers, start, end, strict=True)
        caps = (
            bl.fetch_market_caps_coingecko_historical(tickers, prices.iloc[0].to_dict())
            if report["mode"] == "backtest"
            else bl.fetch_market_caps_coingecko(tickers)
        )

        snapshot = (prices, caps, report["horizon_jours"])
        # Une seule fenêtre en mémoire. En mode live la clé change chaque jour :
        # sans ce vidage, un serveur laissé allumé accumulerait un instantané de
        # marché complet par journée écoulée.
        snapshot_cache.clear()
        snapshot_cache[key] = snapshot
        return snapshot


def etat_du_jour(horizon_jours: int, lookback_jours: int = LOOKBACK_JOURS) -> dict:
    """Recalcule tout ce qui peut l'être aujourd'hui SANS appeler un modèle.

    Le cache est indexé par la date : au changement de jour, il se vide de
    lui-même et le prochain appel refait le trajet réseau. C'est ce qui rend
    l'outil « vivant » sans transformer chaque rechargement de page en rafale de
    requêtes vers Binance, Kraken et CoinGecko.
    """
    aujourdhui = date_du_jour()
    # La signature du rapport dans la clé : une exécution de la chaîne qui
    # aboutit doit se VOIR au prochain chargement, pas au prochain jour.
    cle = (aujourdhui, horizon_jours, lookback_jours, _signature_du_rapport())
    if cle in today_cache:
        return today_cache[cle]

    sys.path.insert(0, PROJECT_DIR)
    from .. import black_litterman as bl  # import différé : voir l'en-tête

    rapport = None
    if os.path.exists(AGENTS_FILE):
        with open(AGENTS_FILE) as f:
            rapport = json.load(f)
    tickers = (rapport or {}).get("tickers") or bl.TICKERS

    debut = (
        datetime.date.fromisoformat(aujourdhui)
        - datetime.timedelta(days=lookback_jours)
    ).isoformat()

    # ── Les deux allers RÉSEAU, mémoïsés à clé exacte. Voir l'en-tête :
    # sans ça, deux valeurs de paramètre alternées repartaient sur Binance,
    # Kraken et CoinGecko à chaque requête.
    prix = prix_memoises(tickers, aujourdhui, debut)
    caps = caps_memoisees(tickers, aujourdhui)

    # ── L'archive, en tâche de fond et sans conséquence ──
    #
    # ⚠️ Dans un fil, jamais en ligne : on est ici sur le chemin qui répond à
    # un visiteur, et écrire dans Supabase demande un aller-retour réseau.
    # Le faire attendre pour un effet de bord serait payer une dette de
    # provenance avec le temps de quelqu'un d'autre.
    #
    # Ici et pas dans `prix_memoises` : c'est le seul point où les prix ET les
    # capitalisations sont disponibles ensemble. Archiver depuis les deux
    # endroits ferait deux `upsert` dont le second écraserait le premier —
    # une ligne perdrait sa capitalisation selon l'ordre d'arrivée.
    threading.Thread(
        target=archive_marche.archiver_instantane, args=(prix, caps),
        name="archive-marche", daemon=True,
    ).start()

    cov, prior = bl.prior_de_marche(prix, caps, horizon_days=horizon_jours)

    # La dernière date RÉELLEMENT présente dans les prix, qui n'est pas forcément
    # aujourd'hui : la bougie du jour est en cours, et une source peut avoir un
    # jour de retard. On expose les deux plutôt que d'affirmer une fraîcheur
    # qu'on n'a pas vérifiée.
    derniere_cotation = str(prix.index[-1].date())
    dernier, premier = prix.iloc[-1], prix.iloc[0]
    ref_horizon = prix.iloc[-min(horizon_jours + 1, len(prix))]

    etat = {
        "date_du_jour": aujourdhui,
        "derniere_cotation": derniere_cotation,
        "cotation_du_jour_disponible": derniere_cotation == aujourdhui,
        "fenetre": {
            "debut": str(prix.index[0].date()),
            "fin": derniere_cotation,
            "jours": int(len(prix)),
            "lookback_demande": lookback_jours,
        },
        "horizon_jours": horizon_jours,
        "tickers": list(prix.columns),
        "marche": {
            t: {
                "prix": float(dernier[t]),
                # Variation sur l'horizon du modèle : c'est l'échelle à laquelle
                # les vues sont exprimées, donc la seule qui se compare
                # directement au prior et à la vue.
                "variation_horizon": float(dernier[t] / ref_horizon[t] - 1.0),
                "variation_fenetre": float(dernier[t] / premier[t] - 1.0),
                "market_cap": float(caps[t]),
                "volatilite_horizon": float(cov.loc[t, t] ** 0.5),
                "prior": float(prior[t]),
            }
            for t in prix.columns
        },
        "poids_equilibre": poids_dequilibre(caps),
        "risk_aversion_delta": float(bl.RISK_AVERSION_DELTA),
        "appels_de_modele": 0,
    }
    etat.update(fraicheur_des_vues(rapport, aujourdhui, horizon_jours))

    # ⚠️ `clear()` ne gardait qu'UNE entrée : alterner deux valeurs de
    # paramètre faisait manquer le cache à chaque requête, et chaque manque
    # repartait sur le réseau. Le cache est désormais BORNÉ, pas unitaire — et
    # purgé des autres dates, pour qu'un processus qui tourne des semaines ne
    # grossisse jamais.
    _vider_si_autre_jour(today_cache, aujourdhui)
    _ranger(today_cache, cle, etat)
    return etat


def bareme_tout_compris() -> float:
    """Frais + glissement, depuis les constantes du moteur — jamais une copie.

    Le nombre 0.0015 a déjà vécu en dur dans l'API ; c'est exactement le genre
    de doublon qui survit à un changement de barème et fait mentir la
    recommandation sans qu'aucun test ne bronche.
    """
    from ..noyau.benchmarks import SLIPPAGE_RATE, TRANSACTION_FEE_RATE

    return TRANSACTION_FEE_RATE + SLIPPAGE_RATE


def turnover_moyen_publie() -> "float | None":
    """Le turnover moyen de la stratégie IA, lu dans les résultats publiés.

    `None` si le fichier manque : l'estimation de friction sera absente et le
    dira — un zéro inventé ferait passer un horizon long pour gratuit.
    """
    try:
        with open(RESULTS_FILE) as f:
            metriques = json.load(f)["metrics_by_strategy"]["ia"]
        valeur = metriques.get("avg_turnover")
        return float(valeur) if valeur is not None else None
    except (OSError, KeyError, ValueError, TypeError):
        return None


def fraicheur_des_vues(rapport: "dict | None", aujourdhui: str,
                       horizon_jours: int) -> dict:
    """L'âge des vues, et ce qu'il autorise à en faire.

    Une vue n'est pas fausse parce qu'elle a trois jours — c'est le régime
    normal de n'importe quelle table de recherche entre deux mises à jour
    d'analyste. Elle devient indéfendable quand son âge dépasse l'horizon
    qu'elle annonçait : une prévision à 30 jours consultée le 45ᵉ jour parle
    d'une fenêtre déjà refermée.
    """
    if not rapport or not rapport.get("date_analyse"):
        return {
            "vues": {
                "disponibles": False,
                "pourquoi": messages.VUES_JAMAIS_PRODUITES,
            },
            "avertissements": [],
        }

    datees_du = rapport["date_analyse"]
    age = (
        datetime.date.fromisoformat(aujourdhui)
        - datetime.date.fromisoformat(datees_du)
    ).days

    avertissements = []
    if age > horizon_jours:
        avertissements.append(
            f"The views are dated {datees_du}, so {age} days old — beyond the "
            f"{horizon_jours}-day horizon they announced. Applying them to "
            "today's market takes them outside their own window. "
            + messages.VUES_HORS_HORIZON
        )
    elif age > 0:
        # La phrase répond aux trois questions qu'un lecteur se pose devant deux
        # dates différentes : pourquoi l'écart existe (deux horloges, deux
        # coûts), jusqu'à quand il est acceptable (l'horizon de la vue), et
        # comment le réduire (relancer la chaîne). L'ancienne version ne
        # répondait qu'à une question que personne ne posait — « pourquoi
        # l'affichez-vous ? » — et a été signalée comme incompréhensible.
        restants = max(0, horizon_jours - age)
        avertissements.append(
            f"Two clocks: prices are recomputed today (free), the agent views "
            f"are dated {datees_du} — {age} d ago — because each run of the "
            f"chain costs about 10 model calls. Meant to hold for "
            f"{horizon_jours} days, they stay inside their window for another "
            f"{restants} d. " + messages.VUES_A_RAFRAICHIR
        )

    # ⚠ Deux GÉNÉRATIONS de rapport coexistent, et ne pas lire les deux a
    # produit une panne exactement dans le style que ce dépôt pourchasse :
    # silencieuse. Les rapports récents de la chaîne (`run_agents`) ne portent
    # plus `ai_views` / `ai_confidences` mais `vues_consolidees`
    # ({ticker: {vue_pct, confiance, ...}}, en POINTS de pourcentage). Avec la
    # seule lecture historique, `valeurs` valait {} : le posterior du jour
    # n'était jamais calculé, aucun message nulle part — constaté en
    # production le 2026-08-10, personne ne l'avait vu parce que l'écran
    # tolère un posterior absent. L'échelle est ramenée en DÉCIMAL, celle que
    # `optimizer_node` attend (même conversion que `/api/recompute`).
    valeurs = dict(rapport.get("ai_views") or {})
    confiances = dict(rapport.get("ai_confidences") or {})
    if not valeurs:
        consolidees = rapport.get("vues_consolidees") or {}
        valeurs = {
            t: v["vue_pct"] / 100.0
            for t, v in consolidees.items()
            if isinstance(v, dict) and "vue_pct" in v
        }
        confiances = {
            t: v.get("confiance", 0.5)
            for t, v in consolidees.items()
            if isinstance(v, dict) and "vue_pct" in v
        }

    return {
        "vues": {
            "disponibles": True,
            "datees_du": datees_du,
            "age_jours": age,
            "horizon_annonce_jours": rapport.get("horizon_jours", horizon_jours),
            "hors_de_leur_horizon": age > horizon_jours,
            "mode": rapport.get("mode"),
            "modele": (rapport.get("fournisseurs") or {}).get("modele_vues"),
            "valeurs": valeurs,
            "confiances": confiances,
        },
        "avertissements": avertissements,
    }


def poids_dequilibre(market_caps: dict) -> dict:
    """Le portefeuille d'équilibre de Black-Litterman : les poids de marché.

    Ce n'est pas une approximation. Le prior Π du modèle est obtenu par
    OPTIMISATION INVERSE des poids de capitalisation : par construction, le
    portefeuille qui rend Π optimal est exactement la pondération par
    capitalisation. C'est donc le point de départ dont les vues font dévier.

    Le plafond USDT du projet est appliqué, puis on renormalise : sans lui, la
    comparaison opposerait deux portefeuilles soumis à des contraintes
    différentes, et l'écart mesuré parlerait de la contrainte autant que des
    vues.
    """
    import backend.black_litterman as bl

    total = sum(market_caps.values())
    if total <= 0:
        return {t: 0.0 for t in market_caps}
    poids = {t: c / total for t, c in market_caps.items()}

    plafond = poids.get(bl.USDT_TICKER, 0.0)
    if plafond > bl.USDT_MAX_WEIGHT:
        excedent = plafond - bl.USDT_MAX_WEIGHT
        poids[bl.USDT_TICKER] = bl.USDT_MAX_WEIGHT
        autres = {t: p for t, p in poids.items() if t != bl.USDT_TICKER}
        somme_autres = sum(autres.values())
        if somme_autres > 0:
            for t in autres:
                poids[t] += excedent * autres[t] / somme_autres
    return arrondir_a_somme_un(poids)


def arrondir_a_somme_un(poids: dict, decimales: int = 5) -> dict:
    """Arrondit sans perdre le total, par la méthode des plus forts restes.

    Arrondir chaque ligne indépendamment fait dériver la somme de quelques
    unités du dernier chiffre — constaté : 100,001 % sur cinq actifs. C'est la
    même faute que les centimes de `repartir_capital`, sur une autre grandeur,
    et elle se voit tout autant : un total qui ne tombe pas juste discrédite
    l'écran entier sur lequel il s'affiche.

    Même convention que `recommendation.repartir_capital`, délibérément : deux
    façons d'arrondir dans le même projet finissent par produire deux tableaux
    qui ne se recoupent pas.
    """
    unite = 10 ** decimales
    cibles = {t: float(p) * unite for t, p in poids.items()}
    bas = {t: int(v) for t, v in cibles.items()}
    manquant = unite - sum(bas.values())

    # Ordre déterministe : reste décroissant, puis ticker, pour que deux
    # exécutions attribuent la même unité au même actif.
    ordre = sorted(cibles, key=lambda t: (-(cibles[t] - bas[t]), t))
    for i in range(max(manquant, 0)):
        bas[ordre[i % len(ordre)]] += 1

    return {t: v / unite for t, v in bas.items()}


def part_du_chemin(diagnostics: dict) -> float:
    """Fraction du trajet prior → vue parcourue par le posterior.

    Mesurée GLOBALEMENT, en projection L2 sur tous les actifs, jamais actif par
    actif : Black-Litterman est multivarié, une vue sur un actif déplace les
    autres par la covariance, et le ratio par actif atteint des valeurs
    absurdes — 1809 % constaté sur les données réelles du projet.

    Même définition que `confidence_sensitivity.part_du_chemin_vers_la_vue`, et
    un test exige que les deux coïncident.
    """
    par_actif = (diagnostics or {}).get("per_asset") or {}
    if not par_actif:
        return float("nan")
    ecart_total = [b["view"] - b["prior"] for b in par_actif.values()]
    ecart_parcouru = [b["posterior"] - b["prior"] for b in par_actif.values()]
    norme_carree = sum(x * x for x in ecart_total)
    if norme_carree < 1e-24:
        return float("nan")
    produit = sum(a * b for a, b in zip(ecart_parcouru, ecart_total, strict=True))
    return float(produit / norme_carree)


def version_du_moteur() -> str:
    """L'identifiant sous lequel une allocation est REJOUABLE.

    Il entre dans `portfolio_versions.engine_version` et n'a qu'un travail :
    permettre de dire, des mois plus tard, « ce portefeuille a été calculé
    avec CE moteur ». Une allocation sauvegardée sans lui dit ce que
    l'utilisateur a vu, jamais avec quoi il a été calculé.

    ⚠️ **Il ne portait que τ et le plafond de confiance, et la MESURE dit que
    ce n'étaient pas les bons.** Le balayage d'hyperparamètres (expérience 16,
    `docs/research/sensibilite-hyperparametres.md`) classe leur influence sur le
    net cumulé :

        USDT_MAX_WEIGHT       26,74 pts   ← le plus conséquent du système
        LLM_CONFIDENCE_SCALE  12,71 pts
        δ (aversion au risque) 9,11 pts
        τ                      3,37 pts   ← le seul qui était épinglé
        ddof                   0,14 pt

    Le plafond du refuge déplace donc HUIT FOIS plus que τ, et il pouvait
    changer sans que l'identifiant bouge d'un caractère : deux allocations
    produites par des moteurs matériellement différents auraient porté la même
    étiquette. Sur une table append-only dont l'argument est la
    reproductibilité, c'est le pire endroit où se tromper de paramètre.

    La fenêtre d'estimation y entre aussi : elle ne figure pas au balayage, mais
    elle décide de la covariance sur laquelle tout repose, et l'audit la
    signale comme paramètre non sourcé.

    ⚠️ **Tous LUS depuis le moteur, jamais recopiés.** Deux déclarations de la
    même valeur finissent par diverger, et celle qui mentirait ici est celle
    qu'on croirait sur parole en relisant un portefeuille six mois plus tard.

    ⚠️ Les lignes DÉJÀ écrites gardent leur ancien identifiant, et c'est
    correct : il décrit le moteur qui a produit CETTE ligne. Réécrire les
    anciennes étiquettes ferait exactement ce que l'append-only interdit.
    """
    from .. import black_litterman as bl
    return (f"bl-v2/usdtmax={bl.USDT_MAX_WEIGHT:g}"
            f"/scale={bl.LLM_CONFIDENCE_SCALE:g}"
            f"/delta={bl.RISK_AVERSION_DELTA:g}"
            f"/tau={bl.TAU_BLACK_LITTERMAN:g}"
            f"/cmax={bl.CONFIANCE_MAX:g}"
            f"/lookback={bl.BACKTEST_LOOKBACK_DAYS:g}")
