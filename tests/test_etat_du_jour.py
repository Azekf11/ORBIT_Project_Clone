"""L'outil doit repartir de la date du jour, pas de celle de sa dernière démo.

Le défaut que ces tests verrouillent était visible à l'œil nu et personne ne
le voyait : le site affichait `date_analyse` — le jour où la chaîne d'agents
avait tourné — comme si c'était l'état du marché. Quatre jours plus tard, il
montrait toujours le même prix du Bitcoin, sans que rien ne le signale. Toutes
les routes qui calculent (`/api/risk`, `/api/recompute`, `/api/recommend`)
héritaient de cette fenêtre figée par `_market_snapshot`.

Trois horloges cohabitent désormais, et **les confondre est la seule façon de
mentir sans écrire un chiffre faux** :

  1. le MARCHÉ, recalculé à chaque lancement ;
  2. les VUES, datées, dont l'âge fait partie de la donnée ;
  3. la RECHERCHE, gelée par principe.

Ces tests portent sur les deux premières. Le gel de la troisième est déjà
couvert par `test_resultats_publies.py`.

Aucun accès réseau : les deux fonctions de collecte sont remplacées, et une
assertion vérifie qu'elles l'ont bien été.
"""

import datetime
import json
import os
import unittest
from unittest import mock

import numpy as np
import pandas as pd

from backend import api
from backend import black_litterman as bl

# ⚠ Les fonctions exercées ici vivent dans `service.etat` ; `backend.api` n'en
# porte que des ALIAS DE LECTURE. Un `mock.patch.object(api, "_date_du_jour")`
# rebinderait l'alias sans rien changer pour le code qui appelle l'original —
# le test passerait alors en ne vérifiant rien, ce qui est pire que rouge.
from backend.service import etat as service_etat

TICKERS = ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "USDT-USD"]
AUJOURDHUI = "2026-08-03"


def _prix(n=200, graine=5, fin=AUJOURDHUI):
    """Historique synthétique se terminant à `fin`, comme le ferait Binance."""
    rng = np.random.default_rng(graine)
    rb = rng.normal(0.0012, 0.028, n)
    series = {
        "BTC-USD": rb,
        "ETH-USD": 1.25 * rb + rng.normal(0, 0.016, n),
        "SOL-USD": 1.7 * rb + rng.normal(0, 0.028, n),
        "XRP-USD": 0.9 * rb + rng.normal(0, 0.022, n),
        "USDT-USD": rng.normal(0, 0.0003, n),
    }
    index = pd.date_range(end=pd.Timestamp(fin), periods=n + 1, freq="D")
    return pd.DataFrame(
        {t: 100 * np.cumprod(np.concatenate([[1.0], 1 + r])) for t, r in series.items()},
        index=index,
    )


CAPS = {
    "BTC-USD": 1.2e12, "ETH-USD": 4.0e11, "SOL-USD": 8.0e10,
    "XRP-USD": 1.2e11, "USDT-USD": 1.4e11,
}

RAPPORT = {
    "date_analyse": "2026-07-30",
    "fenetre_debut": "2026-01-31",
    "horizon_jours": 30,
    "mode": "live",
    "tickers": TICKERS,
    "fournisseurs": {"modele_vues": "gemini-3-flash"},
    "ai_views": {t: v for t, v in zip(TICKERS, [0.04, 0.02, -0.01, 0.03, 0.0], strict=True)},
    "ai_confidences": {t: 0.9 for t in TICKERS},
}


class _MarcheHorsLigne:
    """Remplace les deux collectes réseau et retient ce qu'on leur a demandé.

    Retenir les arguments est le cœur du dispositif : le bug ne portait pas
    sur ce que la fonction calculait, mais sur la FENÊTRE qu'elle demandait.
    """

    def __init__(self, fin=AUJOURDHUI):
        self.appels_prix = []
        self.appels_caps = 0
        self.fin = fin

    def fetch_all_prices(self, tickers, start_date, end_date, strict=False):
        self.appels_prix.append((tuple(tickers), start_date, end_date, strict))
        return _prix(fin=self.fin)[list(tickers)]

    def fetch_market_caps_coingecko(self, tickers):
        self.appels_caps += 1
        return {t: CAPS[t] for t in tickers}


def _hors_ligne(marche, rapport=RAPPORT, aujourdhui=AUJOURDHUI):
    """Contexte : pas de réseau, une date fixée, un rapport d'agents au choix."""
    api._vider_les_caches()
    contextes = [
        mock.patch.object(bl, "fetch_all_prices", marche.fetch_all_prices),
        mock.patch.object(bl, "fetch_market_caps_coingecko",
                          marche.fetch_market_caps_coingecko),
        mock.patch.object(service_etat, "date_du_jour", lambda: aujourdhui),
        mock.patch.object(os.path, "exists", lambda p: rapport is not None),
        mock.patch("builtins.open", mock.mock_open(
            read_data=json.dumps(rapport or {}))),
    ]
    return contextes


class _BaseHorsLigne(unittest.TestCase):
    def etat(self, rapport=RAPPORT, aujourdhui=AUJOURDHUI, horizon=30, lookback=180):
        marche = _MarcheHorsLigne()
        with mock.patch.object(bl, "fetch_all_prices", marche.fetch_all_prices), \
             mock.patch.object(bl, "fetch_market_caps_coingecko",
                               marche.fetch_market_caps_coingecko), \
             mock.patch.object(service_etat, "date_du_jour", lambda: aujourdhui), \
             mock.patch.object(os.path, "exists", lambda p: rapport is not None), \
             mock.patch("builtins.open", mock.mock_open(
                 read_data=json.dumps(rapport or {}))):
            api._vider_les_caches()
            etat = api._etat_du_jour(horizon, lookback)
        return etat, marche


class TestLaFenetreSuitLeCalendrier(_BaseHorsLigne):
    """LE test de ce fichier. Le reste en découle."""

    def test_la_fenetre_se_termine_aujourdhui_pas_a_la_date_du_rapport(self):
        etat, marche = self.etat()
        _tickers, debut, fin, strict = marche.appels_prix[0]

        self.assertEqual(
            fin, AUJOURDHUI,
            "La fenêtre de prix se termine à la date du rapport d'agents : "
            "c'est exactement le défaut corrigé. Un outil relancé aujourd'hui "
            "doit repartir du marché d'aujourd'hui.",
        )
        self.assertNotEqual(fin, RAPPORT["date_analyse"])
        self.assertEqual(etat["date_du_jour"], AUJOURDHUI)
        self.assertTrue(strict, "Principe n°1 : une source absente doit lever.")

    def test_la_profondeur_demandee_est_bien_le_lookback(self):
        _etat, marche = self.etat(lookback=180)
        _t, debut, fin, _s = marche.appels_prix[0]
        ecart = (datetime.date.fromisoformat(fin)
                 - datetime.date.fromisoformat(debut)).days
        self.assertEqual(ecart, 180)

    def test_changer_de_jour_change_la_fenetre(self):
        """Le vrai critère d'un outil « vivant » : demain donne autre chose."""
        _e1, m1 = self.etat(aujourdhui="2026-08-03")
        _e2, m2 = self.etat(aujourdhui="2026-08-04")
        self.assertEqual(m1.appels_prix[0][2], "2026-08-03")
        self.assertEqual(m2.appels_prix[0][2], "2026-08-04")

    def test_aucun_appel_de_modele(self):
        """Le prior d'équilibre est une mathématique sur des données
        publiques. Le payer en quota interdirait de le rafraîchir."""
        etat, _m = self.etat()
        self.assertEqual(etat["appels_de_modele"], 0)


class TestLeCacheTientUneJournee(_BaseHorsLigne):
    """Sans cache, chaque rechargement de page rafalerait Binance et Kraken —
    ce dernier imposant 1,5 s entre requêtes."""

    def test_deux_appels_le_meme_jour_ne_collectent_quune_fois(self):
        marche = _MarcheHorsLigne()
        with mock.patch.object(bl, "fetch_all_prices", marche.fetch_all_prices), \
             mock.patch.object(bl, "fetch_market_caps_coingecko",
                               marche.fetch_market_caps_coingecko), \
             mock.patch.object(service_etat, "date_du_jour", lambda: AUJOURDHUI), \
             mock.patch.object(os.path, "exists", lambda p: True), \
             mock.patch("builtins.open", mock.mock_open(
                 read_data=json.dumps(RAPPORT))):
            api._vider_les_caches()
            a = api._etat_du_jour(30, 180)
            b = api._etat_du_jour(30, 180)
        self.assertEqual(len(marche.appels_prix), 1)
        self.assertEqual(marche.appels_caps, 1)
        self.assertEqual(a["marche"], b["marche"])

    def test_le_cache_ne_retient_pas_la_veille(self):
        """Un cache qui garderait hier rendrait le rafraîchissement invisible,
        ce qui est précisément le bug d'origine sous une autre forme."""
        marche = _MarcheHorsLigne()
        with mock.patch.object(bl, "fetch_all_prices", marche.fetch_all_prices), \
             mock.patch.object(bl, "fetch_market_caps_coingecko",
                               marche.fetch_market_caps_coingecko), \
             mock.patch.object(os.path, "exists", lambda p: True), \
             mock.patch("builtins.open", mock.mock_open(
                 read_data=json.dumps(RAPPORT))):
            api._vider_les_caches()
            with mock.patch.object(service_etat, "date_du_jour", lambda: "2026-08-03"):
                api._etat_du_jour(30, 180)
            with mock.patch.object(service_etat, "date_du_jour", lambda: "2026-08-04"):
                api._etat_du_jour(30, 180)
            self.assertEqual(len(marche.appels_prix), 2)
            # Une seule journée reste en mémoire : sinon le cache enfle sans
            # borne sur un serveur laissé allumé.
            self.assertEqual(len(api._today_cache), 1)


class TestLageDesVuesEstUneDonnee(unittest.TestCase):
    """Une vue n'est pas fausse parce qu'elle a trois jours. Elle devient
    indéfendable quand son âge dépasse l'horizon qu'elle annonçait."""

    def test_lage_est_compte_en_jours_calendaires(self):
        bloc = api._fraicheur_des_vues(RAPPORT, "2026-08-03", 30)
        self.assertEqual(bloc["vues"]["age_jours"], 4)
        self.assertEqual(bloc["vues"]["datees_du"], "2026-07-30")
        self.assertFalse(bloc["vues"]["hors_de_leur_horizon"])

    def test_un_ecart_non_nul_est_toujours_signale(self):
        """Même quatre jours. L'écart est normal ; le taire ne l'est pas."""
        bloc = api._fraicheur_des_vues(RAPPORT, "2026-08-03", 30)
        self.assertTrue(bloc["avertissements"])
        self.assertIn("2026-07-30", bloc["avertissements"][0])

    def test_le_meme_jour_ne_declenche_aucun_avertissement(self):
        bloc = api._fraicheur_des_vues(RAPPORT, "2026-07-30", 30)
        self.assertEqual(bloc["vues"]["age_jours"], 0)
        self.assertEqual(bloc["avertissements"], [])

    def test_au_dela_de_lhorizon_la_vue_sort_de_sa_propre_fenetre(self):
        bloc = api._fraicheur_des_vues(RAPPORT, "2026-09-15", 30)
        self.assertEqual(bloc["vues"]["age_jours"], 47)
        self.assertTrue(bloc["vues"]["hors_de_leur_horizon"])
        self.assertIn("beyond the", bloc["avertissements"][0])

    def test_la_bascule_se_fait_exactement_a_lhorizon(self):
        """À J+30 la vue est encore dans sa fenêtre ; à J+31 elle en sort."""
        dedans = api._fraicheur_des_vues(RAPPORT, "2026-08-29", 30)
        dehors = api._fraicheur_des_vues(RAPPORT, "2026-08-30", 30)
        self.assertEqual(dedans["vues"]["age_jours"], 30)
        self.assertFalse(dedans["vues"]["hors_de_leur_horizon"])
        self.assertTrue(dehors["vues"]["hors_de_leur_horizon"])

    def test_sans_rapport_letat_reste_servi_et_dit_quoi_faire(self):
        """L'état de marché vaut d'être affiché même sans une seule vue :
        c'est le cas d'un dépôt fraîchement cloné.

        ⚠️ Ce test EXIGEAIT la clé `commande`, qui portait
        « python3 -m backend.agents.run_agents » jusqu'à l'écran. Il protégeait
        donc exactement le défaut signalé par l'auteur : une instruction de
        terminal servie à un visiteur. Il exige désormais l'inverse — une
        phrase produit, et aucune commande."""
        bloc = api._fraicheur_des_vues(None, "2026-08-03", 30)
        self.assertFalse(bloc["vues"]["disponibles"])
        self.assertNotIn("commande", bloc["vues"])
        pourquoi = bloc["vues"]["pourquoi"]
        self.assertNotIn("run_agents", pourquoi)
        self.assertNotIn("python3", pourquoi)
        # Elle doit tout de même ORIENTER : constater sans dire quoi faire
        # serait une impasse.
        self.assertIn("run the agent chain", pourquoi.lower())
        self.assertEqual(bloc["avertissements"], [])


class TestLaConventionDHorizonNaQuUnSeulEndroit(unittest.TestCase):
    """`prior_de_marche` est le point unique où l'échelle temporelle est
    décidée. Une seconde implémentation rouvrirait le défaut n°1 du projet à
    la première divergence."""

    def setUp(self):
        self.prix = _prix()

    def test_optimizer_node_et_prior_de_marche_donnent_le_meme_prior(self):
        cov, prior = bl.prior_de_marche(self.prix, CAPS, horizon_days=30)
        resultat = bl.optimizer_node({
            "price_history": self.prix,
            "market_caps": CAPS,
            "ai_views": {t: 0.02 for t in TICKERS},
            "ai_confidences": {t: 0.5 for t in TICKERS},
            "prediction_horizon_days": 30,
        })
        self.assertIsNone(resultat.get("error"), resultat.get("error"))
        par_actif = resultat["bl_diagnostics"]["per_asset"]
        for t in TICKERS:
            with self.subTest(ticker=t):
                self.assertAlmostEqual(par_actif[t]["prior"], float(prior[t]), places=12)
                self.assertAlmostEqual(
                    par_actif[t]["volatility"], float(cov.loc[t, t] ** 0.5), places=12)

    def test_la_covariance_est_calee_sur_lhorizon_et_non_annualisee(self):
        """C'est le défaut n°1 du projet, en une assertion.

        Ledoit-Wolf estime une covariance journalière puis la multiplie par
        `frequency` : passer 30 au lieu de 365 doit donc diviser toute la
        matrice par exactement 365/30.
        """
        cov30, _ = bl.prior_de_marche(self.prix, CAPS, horizon_days=30)
        cov365, _ = bl.prior_de_marche(self.prix, CAPS, horizon_days=365)
        for t in TICKERS:
            with self.subTest(ticker=t):
                self.assertAlmostEqual(
                    cov365.loc[t, t] * (30 / 365), cov30.loc[t, t], places=12)

    def test_sans_horizon_le_modele_reste_annualise_sur_365_jours(self):
        """Les cryptos cotent tous les jours : les 252 jours ouvrés des
        marchés actions n'ont pas de sens ici."""
        sans, _ = bl.prior_de_marche(self.prix, CAPS, horizon_days=None)
        an, _ = bl.prior_de_marche(self.prix, CAPS, horizon_days=365)
        for t in TICKERS:
            self.assertAlmostEqual(sans.loc[t, t], an.loc[t, t], places=12)


class TestLesRoutesDeCalculSuiventAussiLeCalendrier(unittest.TestCase):
    """`/api/risk`, `/api/recompute` et `/api/recommend` partagent une seule
    fenêtre, celle de `_market_snapshot`. Elle était figée à `date_analyse` :
    une recommandation produite aujourd'hui portait donc sur le marché du jour
    où la chaîne d'agents avait tourné. C'est la version la plus grave du
    défaut, parce qu'elle sort en euros."""

    def test_en_mode_live_la_fenetre_va_jusqua_aujourdhui(self):
        with mock.patch.object(service_etat, "date_du_jour", lambda: AUJOURDHUI):
            debut, fin = api._fenetre_de_calcul(RAPPORT)
        self.assertEqual(fin, AUJOURDHUI)
        self.assertNotEqual(fin, RAPPORT["date_analyse"])

    def test_la_profondeur_du_rapport_est_conservee_pas_sa_date_de_debut(self):
        """Garder `fenetre_debut` fixe en faisant avancer la fin allongerait
        l'historique d'estimation d'un jour par jour — donc changerait
        silencieusement un paramètre audité."""
        duree_rapport = (
            datetime.date.fromisoformat(RAPPORT["date_analyse"])
            - datetime.date.fromisoformat(RAPPORT["fenetre_debut"])
        ).days
        with mock.patch.object(service_etat, "date_du_jour", lambda: AUJOURDHUI):
            debut, fin = api._fenetre_de_calcul(RAPPORT)
        obtenue = (datetime.date.fromisoformat(fin)
                   - datetime.date.fromisoformat(debut)).days
        self.assertEqual(obtenue, duree_rapport)
        self.assertNotEqual(debut, RAPPORT["fenetre_debut"])

    def test_en_mode_backtest_la_fenetre_ne_bouge_pas(self):
        """Un rapport de backtest décrit une période passée qu'on rejoue. Y
        injecter le marché d'aujourd'hui n'aurait aucun sens."""
        rapport = dict(RAPPORT, mode="backtest")
        with mock.patch.object(service_etat, "date_du_jour", lambda: AUJOURDHUI):
            debut, fin = api._fenetre_de_calcul(rapport)
        self.assertEqual((debut, fin),
                         (rapport["fenetre_debut"], rapport["date_analyse"]))

    def _instantane(self, rapport=RAPPORT, aujourdhui=AUJOURDHUI):
        marche = _MarcheHorsLigne()
        with mock.patch.object(bl, "fetch_all_prices", marche.fetch_all_prices), \
             mock.patch.object(bl, "fetch_market_caps_coingecko",
                               marche.fetch_market_caps_coingecko), \
             mock.patch.object(service_etat, "date_du_jour", lambda: aujourdhui), \
             mock.patch.object(os.path, "exists", lambda p: True), \
             mock.patch("builtins.open", mock.mock_open(
                 read_data=json.dumps(rapport))):
            api._vider_les_caches()
            api._market_snapshot()
        return marche

    def test_market_snapshot_demande_bien_la_fenetre_glissante(self):
        """Le test précédent vérifie la fenêtre ; celui-ci vérifie qu'elle est
        EMPLOYÉE. Sans lui, refiger `_market_snapshot` sur `date_analyse`
        repasserait sans qu'aucun test ne bronche — constaté en validant ce
        fichier par mutation."""
        marche = self._instantane()
        _tickers, _debut, fin, strict = marche.appels_prix[0]
        self.assertEqual(fin, AUJOURDHUI)
        self.assertNotEqual(fin, RAPPORT["date_analyse"])
        self.assertTrue(strict)

    def test_linstantane_ne_garde_quune_fenetre_en_memoire(self):
        """En mode live la clé change chaque jour : sans vidage, un serveur
        laissé allumé accumule un instantané complet par journée écoulée."""
        marche = _MarcheHorsLigne()
        with mock.patch.object(bl, "fetch_all_prices", marche.fetch_all_prices), \
             mock.patch.object(bl, "fetch_market_caps_coingecko",
                               marche.fetch_market_caps_coingecko), \
             mock.patch.object(os.path, "exists", lambda p: True), \
             mock.patch("builtins.open", mock.mock_open(
                 read_data=json.dumps(RAPPORT))):
            api._vider_les_caches()
            for jour in ("2026-08-03", "2026-08-04", "2026-08-05"):
                with mock.patch.object(service_etat, "date_du_jour", lambda j=jour: j):
                    api._market_snapshot()
            self.assertEqual(len(marche.appels_prix), 3)
            self.assertEqual(len(api._snapshot_cache), 1)

    def test_le_meme_jour_ne_recollecte_pas(self):
        marche = _MarcheHorsLigne()
        with mock.patch.object(bl, "fetch_all_prices", marche.fetch_all_prices), \
             mock.patch.object(bl, "fetch_market_caps_coingecko",
                               marche.fetch_market_caps_coingecko), \
             mock.patch.object(service_etat, "date_du_jour", lambda: AUJOURDHUI), \
             mock.patch.object(os.path, "exists", lambda p: True), \
             mock.patch("builtins.open", mock.mock_open(
                 read_data=json.dumps(RAPPORT))):
            api._vider_les_caches()
            api._market_snapshot()
            api._market_snapshot()
        self.assertEqual(len(marche.appels_prix), 1)

    def test_la_fenetre_avance_avec_le_calendrier(self):
        with mock.patch.object(service_etat, "date_du_jour", lambda: "2026-08-03"):
            hier = api._fenetre_de_calcul(RAPPORT)
        with mock.patch.object(service_etat, "date_du_jour", lambda: "2026-08-04"):
            demain = api._fenetre_de_calcul(RAPPORT)
        self.assertEqual(hier[1], "2026-08-03")
        self.assertEqual(demain[1], "2026-08-04")
        self.assertNotEqual(hier[0], demain[0])


class TestLaRecommandationEstDateeDuJourOuElleEstProduite(unittest.TestCase):
    """Elle portait la date du rapport d'agents, et ce n'était pas qu'un
    affichage : `_identifiant` hache `creee_le`, donc deux recommandations
    produites des jours différents pour le même profil recevaient le même
    identifiant. Le suivi papier ouvrait alors une position datée d'un autre
    jour que ses propres prix."""

    def _recommandation(self, aujourdhui=AUJOURDHUI, rapport=RAPPORT):
        import backend.recommendation as reco
        marche = _MarcheHorsLigne()
        prix = _prix()
        with mock.patch.object(service_etat, "date_du_jour", lambda: aujourdhui):
            fraicheur = api._fraicheur_des_vues(
                rapport, aujourdhui, int(rapport["horizon_jours"]))["vues"]
            debut, fin = api._fenetre_de_calcul(rapport)
            return reco.construire(
                profil=reco.UserProfile(capital=5000.0, devise="EUR",
                                        profil_risque="modere", horizon_jours=180),
                poids_optimiseur={t: 1 / len(TICKERS) for t in TICKERS},
                hypotheses={
                    "marche_arrete_le": fin,
                    "vues_datees_du": fraicheur.get("datees_du"),
                    "age_des_vues_jours": fraicheur.get("age_jours"),
                    "vues_hors_de_leur_horizon": fraicheur.get("hors_de_leur_horizon"),
                },
                creee_le=aujourdhui,
                prices=prix,
            ), marche

    def test_elle_est_datee_daujourdhui_pas_du_rapport(self):
        rec, _m = self._recommandation()
        self.assertEqual(rec.creee_le, AUJOURDHUI)
        self.assertNotEqual(rec.creee_le, RAPPORT["date_analyse"])

    def test_deux_jours_donnent_deux_identifiants(self):
        """Le contrôle qui montre que ce n'était pas cosmétique."""
        hier, _ = self._recommandation(aujourdhui="2026-08-03")
        demain, _ = self._recommandation(aujourdhui="2026-08-04")
        self.assertNotEqual(hier.identifiant, demain.identifiant)

    def test_elle_porte_lage_des_vues_dans_ses_hypotheses(self):
        """Une recommandation d'aujourd'hui appuyée sur des vues d'il y a six
        semaines doit être discernable d'une recommandation fraîche."""
        rec, _m = self._recommandation()
        self.assertEqual(rec.hypotheses["vues_datees_du"], "2026-07-30")
        self.assertEqual(rec.hypotheses["age_des_vues_jours"], 4)
        self.assertEqual(rec.hypotheses["marche_arrete_le"], AUJOURDHUI)

    def test_des_vues_perimees_declenchent_le_drapeau(self):
        rec, _m = self._recommandation(aujourdhui="2026-09-20")
        self.assertTrue(rec.hypotheses["vues_hors_de_leur_horizon"])


class TestLaRouteDeRecommandationDateBienSaSortie(unittest.TestCase):
    """Le même contrôle, mais à travers la ROUTE — le chemin réel.

    Les tests précédents construisent une recommandation eux-mêmes : ils
    vérifient donc l'ingrédient, pas son emploi. Constaté en validant ce
    fichier par mutation — refiger `creee_le` sur le rapport d'agents passait
    sans qu'aucun test ne bronche.

    Depuis la bascule vers FastAPI, la route est une fonction ordinaire qui
    prend un modèle validé et rend une réponse : plus de faux handler à
    fabriquer, plus de `rfile` ni de `Content-Length` à simuler. C'est le seul
    endroit du projet où le changement de transport SIMPLIFIE un test au lieu
    de le déplacer.
    """

    def _appeler(self, aujourdhui=AUJOURDHUI, rapport=None):
        import json as _json

        from backend.service.modeles import CorpsRecommandation
        from backend.service.routes import produit

        rapport = dict(rapport or RAPPORT)
        rapport["allocation"] = {t: 1 / len(TICKERS) for t in TICKERS}
        corps = CorpsRecommandation(capital=5000, devise="EUR",
                                    profil_risque="modere", horizon_jours=180)
        with mock.patch.object(service_etat, "date_du_jour", lambda: aujourdhui), \
             mock.patch.object(service_etat, "market_snapshot",
                               lambda: (_prix(), dict(CAPS), 30)), \
             mock.patch.object(os.path, "exists", lambda p: True), \
             mock.patch("builtins.open", mock.mock_open(
                 read_data=json.dumps(rapport))):
            reponse = produit.recommander(corps)
        # `ReponseJSON` a déjà sérialisé son corps : on relit les OCTETS
        # réellement envoyés, pas le dictionnaire d'avant rendu. C'est la seule
        # lecture qui attrape un champ que la sérialisation perdrait.
        charge = _json.loads(bytes(reponse.body))
        self.assertEqual(reponse.status_code, 200, charge)
        self.assertNotIn("error", charge, charge.get("error", ""))
        return charge

    def test_la_route_date_la_recommandation_du_jour(self):
        rec = self._appeler()
        self.assertEqual(rec["creee_le"], AUJOURDHUI)
        self.assertNotEqual(rec["creee_le"], RAPPORT["date_analyse"])
        self.assertNotEqual(rec["creee_le"], RAPPORT.get("genere_le"))

    def test_la_route_joint_lage_des_vues_aux_hypotheses(self):
        rec = self._appeler()
        self.assertEqual(rec["hypotheses"]["vues_datees_du"], "2026-07-30")
        self.assertEqual(rec["hypotheses"]["age_des_vues_jours"], 4)
        self.assertEqual(rec["hypotheses"]["marche_arrete_le"], AUJOURDHUI)

    def test_deux_jours_donnent_deux_identifiants_par_la_route(self):
        a = self._appeler(aujourdhui="2026-08-03")
        b = self._appeler(aujourdhui="2026-08-04")
        self.assertNotEqual(a["identifiant"], b["identifiant"])

    def test_des_vues_perimees_sont_dites_dans_lexplication(self):
        """Un drapeau dans les hypothèses ne suffit pas : personne ne les lit.
        La phrase doit remonter dans le texte que l'utilisateur voit."""
        rec = self._appeler(aujourdhui="2026-09-20")
        self.assertTrue(rec["hypotheses"]["vues_hors_de_leur_horizon"])
        self.assertTrue(
            any("past the" in ligne and "horizon they announced" in ligne
                for ligne in rec["explication"]),
            f"Aucune alerte dans l'explication : {rec['explication']}",
        )


class TestLarrondiNePerdPasLeTotal(unittest.TestCase):
    """Constaté en écrivant ces tests : les poids d'équilibre sommaient à
    100,001 %. Arrondir chaque ligne isolément fait dériver le total de
    quelques unités du dernier chiffre — la même faute que les centimes de
    `repartir_capital`, sur une autre grandeur."""

    def test_le_total_tombe_exactement_juste(self):
        # Trois tiers : le cas où l'arrondi indépendant perd toujours.
        poids = {"A": 1 / 3, "B": 1 / 3, "C": 1 / 3}
        arrondi = api._arrondir_a_somme_un(poids)
        self.assertEqual(sum(arrondi.values()), 1.0)

    def test_larrondi_naif_perdrait_bien_quelque_chose(self):
        """Sans ce contrôle, le test précédent pourrait passer par chance."""
        poids = {"A": 1 / 3, "B": 1 / 3, "C": 1 / 3}
        naif = sum(round(p, 5) for p in poids.values())
        self.assertNotEqual(naif, 1.0)

    def test_larrondi_est_deterministe(self):
        poids = {"BTC-USD": 0.4444449, "ETH-USD": 0.3333339, "SOL-USD": 0.2222212}
        self.assertEqual(api._arrondir_a_somme_un(poids),
                         api._arrondir_a_somme_un(dict(reversed(list(poids.items())))))

    def test_lunite_manquante_va_au_plus_fort_reste(self):
        """Ni au premier ticker, ni au plus gros poids : au reste le plus
        grand. C'est la convention de `repartir_capital`, et deux façons
        d'arrondir dans le même projet finissent par produire deux tableaux
        qui ne se recoupent pas."""
        poids = {"A": 0.500004, "B": 0.499996}
        arrondi = api._arrondir_a_somme_un(poids)
        self.assertEqual(sum(arrondi.values()), 1.0)
        self.assertEqual(arrondi["B"], 0.5)   # reste 0,6 -> reçoit l'unité
        self.assertEqual(arrondi["A"], 0.5)   # reste 0,4


class TestLeContenuServi(_BaseHorsLigne):
    """Ce que le front lit doit exister, et vouloir dire ce que son nom dit."""

    def test_les_poids_dequilibre_somment_a_un(self):
        etat, _m = self.etat()
        self.assertAlmostEqual(sum(etat["poids_equilibre"].values()), 1.0, places=9)

    def test_la_variation_sur_lhorizon_se_lit_sur_lhorizon(self):
        """30 jours, pas la fenêtre entière : c'est l'échelle à laquelle les
        vues sont exprimées, donc la seule directement comparable au prior."""
        etat, _m = self.etat(horizon=30)
        prix = _prix()
        for t in TICKERS:
            attendu = float(prix[t].iloc[-1] / prix[t].iloc[-31] - 1.0)
            with self.subTest(ticker=t):
                self.assertAlmostEqual(
                    etat["marche"][t]["variation_horizon"], attendu, places=12)

    def test_la_derniere_cotation_est_annoncee_telle_quelle(self):
        """La bougie du jour est en cours et une source peut avoir un jour de
        retard. On expose les deux dates plutôt que d'affirmer une fraîcheur
        qu'on n'a pas vérifiée."""
        marche = _MarcheHorsLigne(fin="2026-08-02")
        with mock.patch.object(bl, "fetch_all_prices", marche.fetch_all_prices), \
             mock.patch.object(bl, "fetch_market_caps_coingecko",
                               marche.fetch_market_caps_coingecko), \
             mock.patch.object(service_etat, "date_du_jour", lambda: AUJOURDHUI), \
             mock.patch.object(os.path, "exists", lambda p: True), \
             mock.patch("builtins.open", mock.mock_open(
                 read_data=json.dumps(RAPPORT))):
            api._vider_les_caches()
            etat = api._etat_du_jour(30, 180)
        self.assertEqual(etat["date_du_jour"], AUJOURDHUI)
        self.assertEqual(etat["derniere_cotation"], "2026-08-02")
        self.assertFalse(etat["cotation_du_jour_disponible"])



class TestLeCacheVoitUneNouvelleExecution(unittest.TestCase):
    """La QUATRIÈME confusion d'horloge, trouvée en REGARDANT la démo tourner.

    2026-08-11 : la chaîne publique finit sous les yeux du visiteur, écrit son
    nouveau rapport… et l'écran Overview continue d'afficher « Views · 5 d
    old » avec l'ancien posterior jusqu'au LENDEMAIN. Le cache du jour,
    indexé par la seule date, ne pouvait pas savoir que le rapport avait
    changé — aucun chiffre n'était faux, et l'écran mentait quand même.

    La clé porte désormais la SIGNATURE du rapport (mtime : change quand une
    exécution écrit, jamais autrement, et se lit sans réseau ni parsing). Le
    recalcul déclenché réutilise l'instantané de marché du jour, indexé par
    la date seule — les PRIX ne dépendent pas du rapport — donc rafraîchir le
    posterior après une course ne coûte aucun appel réseau.
    """

    def test_la_signature_change_quand_le_rapport_est_reecrit(self):
        import tempfile

        from backend.service import etat

        with tempfile.TemporaryDirectory() as d:
            chemin = os.path.join(d, "agents_report.json")
            with mock.patch.object(etat, "AGENTS_FILE", chemin):
                self.assertEqual(etat._signature_du_rapport(), 0.0,
                                 "Rapport absent : la signature doit être "
                                 "STABLE (0.0), pas une exception.")
                with open(chemin, "w", encoding="utf-8") as f:
                    json.dump({}, f)
                os.utime(chemin, (1_000_000_000, 1_000_000_000))
                avant = etat._signature_du_rapport()
                os.utime(chemin, (1_000_000_500, 1_000_000_500))
                self.assertNotEqual(etat._signature_du_rapport(), avant,
                                    "Une réécriture du rapport doit changer "
                                    "la signature — sinon le posterior reste "
                                    "figé jusqu'au lendemain.")

    def test_la_cle_du_cache_porte_la_signature(self):
        """Le fait protégé : la signature ENTRE dans la clé. Une signature
        calculée mais jamais consultée serait le mode de panne le plus
        discret — tout compile, et le cache re-ment."""
        import inspect

        from backend.service import etat

        source = inspect.getsource(etat.etat_du_jour)
        self.assertIn("_signature_du_rapport()", source)
        # Dans la CLÉ, pas ailleurs : la ligne qui construit `cle` la porte.
        ligne_cle = next(x for x in source.splitlines() if "cle = (" in x)
        self.assertIn("_signature_du_rapport()", ligne_cle)

    def test_linstantane_de_marche_reste_indexe_par_la_date_seule(self):
        """L'inverse serait un défaut : les PRIX ne dépendent pas du rapport,
        et re-payer Binance/Kraken après chaque course serait exactement la
        rafale de requêtes que le cache existe pour éviter."""
        import inspect

        from backend.service import etat

        source = inspect.getsource(etat.market_snapshot)
        self.assertNotIn("_signature_du_rapport", source)


class TestLesDetailsDuJournalSontEnAnglais(unittest.TestCase):
    """Le champ `detail` du journal atteint l'ÉCRAN de `/ai` — règle du
    dépôt : une chaîne est traduite si un utilisateur la LIT. Constaté en
    production le 2026-08-11 : « 181 jours de cotation », « 5 vues
    consolidées », « 5 poids » au milieu d'une page anglaise. Les `print` de
    console restent français : ils s'adressent à qui lit le code."""

    def test_aucun_detail_francais_dans_les_appels_au_journal(self):
        racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(racine, "backend", "agents", "graph.py"),
                  encoding="utf-8") as f:
            lignes = f.read().splitlines()
        appels = [x for x in lignes if "detail=" in x and "progress." in x]
        self.assertGreaterEqual(len(appels), 3)
        for ligne in appels:
            with self.subTest(ligne=ligne.strip()[:70]):
                for francais in ("jours de", "vues consolid", "poids\"",
                                 "aucun backtest"):
                    self.assertNotIn(francais, ligne)


if __name__ == "__main__":
    unittest.main()
