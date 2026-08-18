"""Le marché du jour, et le modèle rejoué dessus.

Ces deux routes CALCULENT : elles vont chercher des prix réels et font tourner
l'optimiseur. Aucune ne consomme de quota — Black-Litterman est une
mathématique sur des données publiques, et payer le prior d'équilibre en appels
de modèle interdirait de le rafraîchir.
"""

import datetime

from fastapi import APIRouter, Query

from ...noyau.config import TICKERS
from .. import etat
from ..modeles import CorpsRecompute
from ..reponses import (
    ReponseJSON,
    erreur,
    erreur_actionnable,
    journaliser_panne,
)

router = APIRouter(prefix="/api", tags=["marché"])


@router.get("/today", summary="L'état du marché à la date du jour, 0 appel de modèle")
def aujourdhui(
    horizon: int = Query(
        30, ge=1, le=365,
        description="Horizon du modèle, en jours. C'est l'échelle à laquelle "
                    "les vues et le prior sont exprimés."),
    lookback: int = Query(
        etat.LOOKBACK_JOURS, ge=30, le=1825,
        description="Profondeur d'historique pour l'ESTIMATION. Le plancher "
                    "n'est pas décoratif : Ledoit-Wolf sur moins de 30 points "
                    "produit une covariance dont on ne peut rien tirer, et "
                    "l'erreur remonterait de pypfopt sous une forme "
                    "incompréhensible pour l'appelant."),
):
    """C'est ce qui fait la différence entre une démonstration figée et un outil.

    Relancé demain, le serveur repart des prix de demain, sans toucher à quoi
    que ce soit d'autre. Le prior d'équilibre, la covariance et les poids de
    marché sont des mathématiques sur des données publiques — rien n'oblige à
    les payer en quota.

    Ce qu'elle ne fait **pas**, et c'est délibéré : régénérer les vues. Une vue
    coûte un appel de modèle ; en déclencher un à chaque chargement de page
    épuiserait le quota en une matinée. Les vues stockées sont donc réutilisées
    telles quelles, avec leur ÂGE en évidence et un avertissement dès qu'elles
    sortent de l'horizon qu'elles annonçaient.
    """
    try:
        resultat = etat.etat_du_jour(horizon, lookback)

        # Le posterior avec les vues stockées : le portefeuille que le modèle
        # tiendrait aujourd'hui si on lui redonnait les mêmes opinions. Il est
        # calculé ICI plutôt que côté client parce que c'est le même optimiseur
        # que partout ailleurs — recalculer des poids en JavaScript donnerait
        # une approximation qui contredirait les chiffres publiés.
        vues = resultat["vues"]
        if vues.get("disponibles") and vues.get("valeurs"):
            resultat = dict(resultat)
            resultat["posterior"] = _posterior_du_jour(resultat, horizon, lookback)

        return ReponseJSON(resultat)
    except Exception as exc:  # noqa: BLE001 — toute erreur doit revenir au client
        journaliser_panne(exc)
        return erreur(erreur_actionnable(exc), 500)


def _posterior_du_jour(resultat: dict, horizon: int, lookback: int) -> dict:
    """Black-Litterman sur le marché d'aujourd'hui, avec les vues stockées.

    Renvoie un bloc `{"erreur": ...}` plutôt que de faire échouer toute la
    route : l'état de marché reste utile même si le posterior ne se calcule
    pas, et c'est justement le cas où l'utilisateur a besoin de voir les prix
    du jour.
    """
    import backend.black_litterman as bl

    vues = resultat["vues"]
    try:
        debut = (
            datetime.date.fromisoformat(resultat["date_du_jour"])
            - datetime.timedelta(days=lookback)
        ).isoformat()
        # ⚠️ **Le même frame de prix que l'état du jour**, pas une seconde
        # collecte. Deux appels identiques à cette route rendaient des
        # posteriors différents (~1e-8 en relatif) : la dernière bougie
        # bougeait entre les deux allers réseau. Sur un produit dont
        # l'argument est la reproductibilité, c'est un défaut de fond — et
        # accessoirement une collecte de prix en trop par requête.
        prix = etat.prix_memoises(
            resultat["tickers"], resultat["date_du_jour"], debut
        )
        calcul = bl.optimizer_node({
            "price_history": prix,
            "market_caps": {t: b["market_cap"] for t, b in resultat["marche"].items()},
            "ai_views": dict(vues["valeurs"]),
            "ai_confidences": dict(vues["confiances"]),
            "prediction_horizon_days": horizon,
        })
        if calcul.get("error"):
            return {"erreur": calcul["error"]}
        return {
            "allocation": calcul["final_weights"],
            "bl_diagnostics": calcul["bl_diagnostics"],
            "part_du_chemin_vers_la_vue": etat.part_du_chemin(calcul["bl_diagnostics"]),
            # Répété ici pour que le bloc reste lisible seul : un posterior sans
            # l'âge des vues qui l'ont produit est exactement le genre de
            # chiffre qui circule ensuite sans son contexte.
            "vues_datees_du": vues["datees_du"],
            "age_des_vues_jours": vues["age_jours"],
        }
    except Exception as exc:  # noqa: BLE001
        return {"erreur": f"{type(exc).__name__}: {exc}"}


@router.get("/history", summary="La fenêtre d'estimation, prix par prix — 0 appel de modèle")
def historique():
    """La série de prix RÉELLE derrière chaque chiffre du marché.

    Elle existe pour une seule raison : un graphique. Le site produit affiche
    des courbes de prix, et la règle du projet — aucune donnée inventée —
    interdit de les dessiner depuis autre chose que ce que le modèle a
    réellement vu. Cette route sert donc la fenêtre d'ESTIMATION exacte
    (`market_snapshot`, la même que `/api/today` et `/api/recommend`), déjà en
    cache après le premier appel du jour — le second appel ne coûte rien.

    Ce qu'elle n'est PAS : un flux de cotation. Pas de 24 h, pas d'intraday —
    le backend ne calcule ni l'un ni l'autre, et en servir ici donnerait au
    site des chiffres qu'aucun test ne confronte à une source.
    """
    try:
        prix, _caps, horizon = etat.market_snapshot()
        dates = [
            d.date().isoformat() if hasattr(d, "date") else str(d)
            for d in prix.index
        ]
        # Un trou de cotation devient `null`, jamais un zéro : un prix à 0
        # tracerait un krach qui n'a pas eu lieu, et `ReponseJSON` refuse les
        # NaN (à raison — les trois clients JSON les rejettent en bloc).
        series = {
            str(t): [float(v) if v == v else None for v in prix[t].tolist()]
            for t in prix.columns
        }
        return ReponseJSON({
            "fenetre": {"debut": dates[0], "fin": dates[-1], "jours": len(dates)},
            "horizon_jours": horizon,
            "tickers": list(series),
            "dates": dates,
            "prix": series,
        })
    except Exception as exc:  # noqa: BLE001 — toute erreur doit revenir au client
        journaliser_panne(exc)
        return erreur(erreur_actionnable(exc), 500)


@router.post("/recompute", summary="Rejouer Black-Litterman avec des vues à la main")
def recalculer(corps: CorpsRecompute):
    """Ce qui rend l'ajustement des vues honnête dans l'interface.

    Le posterior et les poids renvoyés sortent du **même optimiseur** que le
    reste du projet, pas d'une approximation faite côté client. Aucun modèle de
    langage n'est appelé — on ne touche qu'à la partie mathématique, celle qui
    est justement déterministe.

    `ai_confidence_weight` est le curseur du dashboard : une seule valeur
    appliquée à tous les actifs, qui prime sur `confidences`. C'est ce qui rend
    l'interaction lisible — un geste, un paramètre, et on voit le portefeuille
    passer de l'équilibre de marché à l'opinion du modèle.
    """
    try:
        if not corps.views_pct:
            return erreur("views_pct is missing or empty.", 400)

        # ⚠ Black-Litterman est ici posé sur TOUS les actifs à la fois :
        # `optimiseur.py` construit `viewdict = {t: ai_views[t] for t in
        # ordered_tickers}` à partir des colonnes de prix, donc un ticker sans
        # vue lève un `KeyError` NU. Sans ce contrôle, une requête à quatre
        # actifs sur cinq recevait un 500 dont le message entier était
        # `'USDT-USD'` — un code d'erreur qui accuse le serveur pour une faute
        # de requête, et une chaîne qui ne dit ni ce qui manque ni où.
        #
        # Le contrôle est posé AVANT `market_snapshot()` : la vérification est
        # gratuite et hors ligne, alors que l'instantané part chercher des prix
        # sur le réseau. Échouer avant de payer le réseau, et pouvoir le tester
        # sans lui.
        manquants = [t for t in TICKERS if t not in corps.views_pct]
        if manquants:
            return erreur(
                "views_pct must carry a view for every asset — Black-Litterman "
                "is solved on all of them at once, so a missing one has no "
                f"neutral value. Missing: {', '.join(manquants)}. "
                f"Expected: {', '.join(TICKERS)}.", 400)
        inconnus = [t for t in corps.views_pct if t not in TICKERS]
        if inconnus:
            return erreur(
                f"views_pct carries unknown assets: {', '.join(inconnus)}. "
                f"Expected: {', '.join(TICKERS)}.", 400)

        curseur = corps.ai_confidence_weight

        prices, market_caps, horizon = etat.market_snapshot()

        from ... import black_litterman as bl  # import différé : voir etat.py

        state = {
            "price_history": prices,
            "market_caps": market_caps,
            "ai_views": {t: v / 100.0 for t, v in corps.views_pct.items()},
            # Confiance par défaut volontairement MOYENNE (0.5) plutôt que
            # haute : une vue posée à la main n'a pas été mesurée sur une
            # dispersion, on ne peut donc pas lui prêter la confiance d'une vue
            # d'agent.
            "ai_confidences": {
                t: (curseur if curseur is not None
                    else float(corps.confidences.get(t, 0.5)))
                for t in corps.views_pct
            },
            "prediction_horizon_days": horizon,
        }
        resultat = bl.optimizer_node(state)
        if resultat.get("error"):
            return erreur(resultat["error"], 500)

        diagnostics = resultat["bl_diagnostics"]
        return ReponseJSON({
            "allocation": resultat["final_weights"],
            # Le portefeuille d'ÉQUILIBRE : celui qu'on détiendrait sans aucune
            # vue. Black-Litterman le définit par construction — le prior Π
            # vient de l'optimisation inverse des poids de capitalisation, donc
            # l'équilibre EST la pondération par capitalisation. L'exposer
            # permet au graphique comparatif de montrer ce que l'IA a réellement
            # déplacé, plutôt qu'une allocation dont on ne voit pas l'origine.
            "allocation_equilibre": etat.poids_dequilibre(market_caps),
            "bl_diagnostics": diagnostics,
            # Le nombre qui résume l'interaction en un chiffre : quelle part du
            # chemin entre l'équilibre de marché et la vue du modèle le
            # posterior a-t-il parcourue. 4 % à confiance basse, plus de 90 %
            # dans le régime réellement observé.
            "part_du_chemin_vers_la_vue": etat.part_du_chemin(diagnostics),
            "ai_confidence_weight": curseur,
        })
    except Exception as exc:  # noqa: BLE001 — toute erreur doit revenir au client
        journaliser_panne(exc)
        return erreur(erreur_actionnable(exc), 500)
