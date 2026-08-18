"""Le moteur de risque, testé sur des cas dont la réponse est connue d'avance.

Aucune donnée de marché ici, et c'est délibéré. Un test qui vérifierait
« la VaR de BTC vaut 5,2 % » ne testerait pas le code mais l'historique de
Bitcoin, et se mettrait à échouer à chaque recollecte. Les séries sont donc
**construites** pour que la bonne réponse soit calculable à la main ou
imposée par une propriété mathématique.

Ce n'est pas une entorse au principe « aucune donnée mockée » : ce principe
interdit d'inventer une donnée qui alimenterait un RÉSULTAT publié. Ici rien
n'est publié — on vérifie de l'arithmétique.
"""

import unittest

import numpy as np
import pandas as pd

from backend import risk


def _prix_depuis_rendements(rendements: dict, depart: float = 100.0) -> pd.DataFrame:
    """Construit une matrice de prix à partir de rendements imposés."""
    n = len(next(iter(rendements.values())))
    index = pd.date_range("2025-01-01", periods=n + 1, freq="D")
    colonnes = {}
    for ticker, r in rendements.items():
        colonnes[ticker] = depart * np.cumprod(np.concatenate([[1.0], 1 + np.asarray(r)]))
    return pd.DataFrame(colonnes, index=index)


def _marche_synthetique(n=500, graine=7, queue_epaisse=False):
    """BTC en marche aléatoire, ETH de bêta 1,3, USDT quasi plat."""
    rng = np.random.default_rng(graine)
    rb = rng.normal(0.001, 0.030, n)
    if queue_epaisse:
        # Quelques journées de krach : de quoi rendre la queue non gaussienne
        # sans toucher au corps de la distribution.
        for i in rng.choice(n, size=max(3, n // 60), replace=False):
            rb[i] = -0.28
    re = 1.3 * rb + rng.normal(0, 0.018, n)
    ru = rng.normal(0, 0.0003, n)
    return _prix_depuis_rendements({"BTC-USD": rb, "ETH-USD": re, "USDT-USD": ru})


POIDS = {"BTC-USD": 0.5, "ETH-USD": 0.3, "USDT-USD": 0.2}


class TestRendementsDePortefeuille(unittest.TestCase):

    def test_rebalancement_periodique_a_un_jour_equivaut_aux_poids_constants(self):
        """L'identité qui prouve que la simulation périodique est juste.

        Remettre les poids à leur cible CHAQUE jour, c'est par définition les
        maintenir constants. Les deux chemins de code doivent donner
        exactement la même série — au flottant près, pas « à peu près ».
        """
        prix = _marche_synthetique()
        constants = risk.portfolio_returns(prix, POIDS, "constant")
        periodique = risk.portfolio_returns(prix, POIDS, "periodic", horizon_days=1)
        np.testing.assert_allclose(periodique.values, constants.values, rtol=1e-12, atol=1e-14)

    def test_les_poids_sont_normalises(self):
        # Donner {2, 1} ou {0.667, 0.333} doit décrire le même portefeuille.
        prix = _marche_synthetique()
        a = risk.portfolio_returns(prix, {"BTC-USD": 2.0, "ETH-USD": 1.0}, "constant")
        b = risk.portfolio_returns(prix, {"BTC-USD": 2 / 3, "ETH-USD": 1 / 3}, "constant")
        np.testing.assert_allclose(a.values, b.values, rtol=1e-12)

    def test_un_actif_unique_rend_exactement_cet_actif(self):
        prix = _marche_synthetique()
        serie = risk.portfolio_returns(prix, {"BTC-USD": 1.0}, "constant")
        attendu = prix["BTC-USD"].pct_change().dropna()
        np.testing.assert_allclose(serie.values, attendu.values, rtol=1e-12)

    def test_historique_trop_court_leve(self):
        # Un quantile à 95 % sur 20 points repose sur un seul événement : mieux
        # vaut refuser que renvoyer un nombre qui ressemble à une mesure.
        prix = _prix_depuis_rendements({"BTC-USD": [0.01] * 20})
        with self.assertRaises(risk.DonneesInsuffisantes):
            risk.portfolio_returns(prix, {"BTC-USD": 1.0})


class TestPertesDeQueue(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.prix = _marche_synthetique()
        cls.rendements = risk.portfolio_returns(cls.prix, POIDS, "constant")

    def test_cvar_est_toujours_au_moins_egale_a_la_var(self):
        """Propriété structurelle : la moyenne de la queue est pire que son bord."""
        for niveau in (0.90, 0.95, 0.99):
            var = risk.historical_var(self.rendements, niveau)
            cvar = risk.historical_cvar(self.rendements, niveau)
            self.assertGreaterEqual(cvar, var - 1e-12, f"niveau {niveau}")

    def test_la_var_croit_avec_le_niveau_de_confiance(self):
        v95 = risk.historical_var(self.rendements, 0.95)
        v99 = risk.historical_var(self.rendements, 0.99)
        self.assertGreater(v99, v95)

    def test_la_cvar_est_sous_additive(self):
        """La raison de préférer la CVaR à la VaR.

        Une mesure cohérente ne peut pas punir la diversification : le risque
        d'un mélange ne dépasse jamais le mélange des risques. La VaR n'offre
        pas cette garantie, la CVaR si — et le code doit hériter de cette
        propriété, sinon il ne calcule pas ce qu'il prétend.
        """
        rb = risk.portfolio_returns(self.prix, {"BTC-USD": 1.0})
        re = risk.portfolio_returns(self.prix, {"ETH-USD": 1.0})
        melange = risk.portfolio_returns(self.prix, {"BTC-USD": 0.5, "ETH-USD": 0.5})

        cvar_melange = risk.historical_cvar(melange, 0.95)
        borne = 0.5 * risk.historical_cvar(rb, 0.95) + 0.5 * risk.historical_cvar(re, 0.95)
        self.assertLessEqual(cvar_melange, borne + 1e-9)

    def test_la_var_gaussienne_sous_estime_une_queue_epaisse(self):
        """Le contrôle qui justifie d'utiliser l'empirique plutôt qu'un modèle."""
        prix = _marche_synthetique(queue_epaisse=True)
        rendements = risk.portfolio_returns(prix, POIDS, "constant")
        historique = risk.historical_var(rendements, 0.99)
        gaussienne = risk.parametric_var(rendements, 0.99)
        self.assertGreater(
            historique, gaussienne,
            "Sur une distribution à queue épaisse, la VaR historique doit dépasser "
            "la gaussienne — sinon le diagnostic de queue du rapport est inopérant.",
        )

    def test_sur_des_donnees_gaussiennes_les_deux_var_se_rejoignent(self):
        """Symétrique du test précédent : pas de faux positif de queue épaisse."""
        prix = _marche_synthetique(queue_epaisse=False)
        rendements = risk.portfolio_returns(prix, POIDS, "constant")
        historique = risk.historical_var(rendements, 0.95)
        gaussienne = risk.parametric_var(rendements, 0.95)
        self.assertLess(abs(historique / gaussienne - 1), 0.20)

    def test_la_mise_a_lechelle_racine_du_temps(self):
        self.assertAlmostEqual(risk.scale_to_horizon(0.05, 4), 0.10, places=12)
        self.assertAlmostEqual(risk.scale_to_horizon(0.05, 1), 0.05, places=12)

    def test_var_empirique_a_lhorizon_renvoie_none_si_historique_trop_court(self):
        prix = _marche_synthetique(n=80)
        rendements = risk.portfolio_returns(prix, POIDS, "constant")
        self.assertIsNone(risk.empirical_horizon_var(rendements, horizon_days=30))


class TestStructure(unittest.TestCase):

    def test_concentration_de_poids_egaux(self):
        """n actifs équipondérés → exactement n actifs effectifs."""
        for n in (2, 4, 5):
            poids = {f"A{i}": 1.0 / n for i in range(n)}
            c = risk.concentration(poids)
            self.assertAlmostEqual(c["hhi"], 1.0 / n, places=12)
            self.assertAlmostEqual(c["nombre_effectif_actifs"], n, places=10)

    def test_concentration_calculee_a_la_main(self):
        # HHI = 0,8² + 0,2² = 0,68 ; effectif = 1/0,68 = 1,4706
        c = risk.concentration({"BTC-USD": 0.8, "ETH-USD": 0.2})
        self.assertAlmostEqual(c["hhi"], 0.68, places=12)
        self.assertAlmostEqual(c["nombre_effectif_actifs"], 1 / 0.68, places=10)
        self.assertEqual(c["actif_principal"], "BTC-USD")
        self.assertAlmostEqual(c["poids_max"], 0.8, places=12)

    def test_part_de_stablecoins(self):
        c = risk.concentration({"BTC-USD": 0.7, "USDT-USD": 0.3})
        self.assertAlmostEqual(c["part_stablecoins"], 0.3, places=12)

    def test_beta_exact_sur_un_actif_construit(self):
        """ETH construit comme exactement 2× les rendements de BTC → bêta 2."""
        rb = np.linspace(-0.05, 0.05, 200)
        prix = _prix_depuis_rendements({"BTC-USD": rb, "ETH-USD": 2 * rb})
        rendements = risk.portfolio_returns(prix, {"ETH-USD": 1.0})
        self.assertAlmostEqual(risk.beta_to(rendements, prix, "BTC-USD"), 2.0, places=6)

    def test_beta_dun_portefeuille_moitie_moitie(self):
        rb = np.linspace(-0.05, 0.05, 200)
        prix = _prix_depuis_rendements({"BTC-USD": rb, "ETH-USD": 3 * rb})
        rendements = risk.portfolio_returns(prix, {"BTC-USD": 0.5, "ETH-USD": 0.5})
        # Moitié de bêta 1, moitié de bêta 3 → 2. Vrai à la composition des
        # prix près, d'où la tolérance.
        self.assertAlmostEqual(risk.beta_to(rendements, prix, "BTC-USD"), 2.0, places=2)

    def test_correlation_parfaite_vaut_un(self):
        rb = np.linspace(-0.05, 0.05, 200)
        prix = _prix_depuis_rendements({"BTC-USD": rb, "ETH-USD": 2 * rb})
        c = risk.correlation_matrix(prix, ["BTC-USD", "ETH-USD"])
        self.assertAlmostEqual(c["paire_la_plus_correlee"]["correlation"], 1.0, places=8)

    def test_la_paire_la_plus_correlee_ignore_le_stablecoin(self):
        """Un stablecoin décorrèle mécaniquement — l'inclure masquerait le
        vrai défaut de diversification entre actifs risqués."""
        prix = _marche_synthetique()
        c = risk.correlation_matrix(prix, list(POIDS))
        self.assertNotIn("USDT-USD", c["paire_la_plus_correlee"]["actifs"])

    def test_une_perte_des_le_premier_jour_est_visible_du_drawdown(self):
        # Même subtilité que dans le backtest : la richesse initiale doit
        # figurer en tête du chemin.
        rendements = pd.Series([-0.5, 1.0])
        self.assertAlmostEqual(risk.max_drawdown(rendements), -0.5, places=12)

    def test_serie_croissante_na_pas_de_drawdown(self):
        self.assertAlmostEqual(risk.max_drawdown(pd.Series([0.01] * 50)), 0.0, places=12)


class TestStressTests(unittest.TestCase):

    def test_application_dun_scenario_est_une_somme_ponderee(self):
        impact = risk.apply_scenario(
            {"BTC-USD": 0.5, "ETH-USD": 0.3, "USDT-USD": 0.2},
            {"BTC-USD": -0.30, "ETH-USD": -0.40, "USDT-USD": 0.0},
        )
        self.assertAlmostEqual(impact, 0.5 * -0.30 + 0.3 * -0.40, places=12)

    def test_un_portefeuille_integralement_en_stablecoin_ne_bouge_pas(self):
        impact = risk.apply_scenario({"USDT-USD": 1.0}, {"BTC-USD": -0.5, "USDT-USD": 0.0})
        self.assertAlmostEqual(impact, 0.0, places=12)

    def test_le_stablecoin_ne_recoit_pas_le_choc_de_marche(self):
        """Un bêta mesuré pour USDT serait du bruit ; le forcer à zéro évite
        de faire bouger le refuge dans un scénario de krach."""
        prix = _marche_synthetique()
        scenarios = risk.stress_scenarios(prix, list(POIDS), horizon_days=30)
        krach = next(s for s in scenarios if s["nom"] == "BTC −50%")
        self.assertAlmostEqual(krach["chocs"]["USDT-USD"], 0.0, places=12)
        self.assertAlmostEqual(krach["chocs"]["BTC-USD"], -0.50, places=10)

    def test_parmi_les_scenarios_construits_seul_le_decrochage_secoue_le_stablecoin(self):
        """Distinction à tenir entre les deux familles de scénarios.

        Un scénario **construit** applique une hypothèse : le stablecoin y
        reste immobile, sauf dans celui qui teste précisément sa parité. Un
        scénario **historique** rejoue ce qui s'est produit, donc USDT y bouge
        de ce qu'il a réellement bougé ce jour-là — le contraire serait une
        falsification de l'observation.
        """
        prix = _marche_synthetique()
        scenarios = risk.stress_scenarios(prix, list(POIDS), horizon_days=30)

        construits = [s for s in scenarios if s["type"] != "historique"]
        secouent = [s["nom"] for s in construits if s["chocs"].get("USDT-USD", 0.0) != 0.0]
        self.assertEqual(secouent, ["USDT de-peg"])

        historique = next(s for s in scenarios if s["type"] == "historique")
        self.assertIn("USDT-USD", historique["chocs"],
                      "Le scénario historique doit rapporter le mouvement réel du "
                      "stablecoin, quel qu'il soit.")

    def test_le_choc_est_propage_par_les_betas_pas_choisi_a_la_main(self):
        # ETH construit à bêta 2 : un choc BTC de −30 % doit lui appliquer −60 %.
        rb = np.linspace(-0.05, 0.05, 300)
        prix = _prix_depuis_rendements({"BTC-USD": rb, "ETH-USD": 2 * rb})
        scenarios = risk.stress_scenarios(prix, ["BTC-USD", "ETH-USD"], horizon_days=30)
        krach = next(s for s in scenarios if s["nom"] == "BTC −30%")
        self.assertAlmostEqual(krach["chocs"]["ETH-USD"], -0.60, places=4)

    def test_le_scenario_historique_sest_reellement_produit(self):
        prix = _marche_synthetique()
        scenarios = risk.stress_scenarios(prix, list(POIDS), horizon_days=30)
        historique = next(s for s in scenarios if s["type"] == "historique")
        # Ses chocs doivent correspondre à une variation réellement observée
        # sur 30 jours, pas à un paramètre.
        fenetres = prix.pct_change(30).dropna()
        choc_btc = historique["chocs"]["BTC-USD"]
        self.assertAlmostEqual(choc_btc, float(fenetres["BTC-USD"].min()), places=10)


class TestAvertissements(unittest.TestCase):
    """Le rapport doit se critiquer lui-même.

    C'est la différence entre une mesure de risque et un argument de vente :
    un chiffre affiché sans sa limite d'interprétation sera lu comme une
    certitude.
    """

    def test_une_var_a_lhorizon_absurde_est_signalee(self):
        """Le défaut trouvé à l'écran : une VaR 99 % à 30 jours de −93 %.

        La mise à l'échelle en racine du temps explose sur une queue épaisse.
        Le chiffre n'a aucun sens pour un portefeuille au comptant sans
        levier — et la première version l'affichait sans la moindre réserve,
        parce qu'elle ne surveillait que la SOUS-estimation.
        """
        prix = _marche_synthetique(queue_epaisse=True)
        rapport = risk.risk_report(prix, POIDS, horizon_days=30)
        racine = rapport["pertes_de_queue"]["99"]["var_horizon_racine_t"]
        if racine > 0.90:
            self.assertTrue(
                any("makes no sense" in a for a in rapport["avertissements"]),
                f"VaR √t de {racine:.0%} affichée sans réserve : "
                f"{rapport['avertissements']}",
            )

    def test_une_sous_estimation_du_racine_de_t_est_signalee(self):
        rendements = pd.Series([0.01] * 200)
        tail = {"95": {"var_horizon_racine_t": 0.10, "var_horizon_empirique": 0.20,
                       "var_1j": 0.02, "cvar_1j": 0.03, "var_gaussienne_1j": 0.02}}
        messages = risk._avertissements(rendements, tail, 30)
        self.assertTrue(any("UNDER-estimates" in m for m in messages))

    def test_une_sur_estimation_du_racine_de_t_est_signalee(self):
        rendements = pd.Series([0.01] * 200)
        tail = {"95": {"var_horizon_racine_t": 0.40, "var_horizon_empirique": 0.10,
                       "var_1j": 0.02, "cvar_1j": 0.03, "var_gaussienne_1j": 0.02}}
        messages = risk._avertissements(rendements, tail, 30)
        self.assertTrue(any("OVER-estimates" in m for m in messages))

    def test_un_racine_de_t_fidele_ne_declenche_rien(self):
        """Symétrique : un avertissement qui sort toujours n'avertit de rien."""
        rendements = pd.Series([0.01] * 200)
        tail = {"95": {"var_horizon_racine_t": 0.20, "var_horizon_empirique": 0.21,
                       "var_1j": 0.02, "cvar_1j": 0.03, "var_gaussienne_1j": 0.02}}
        messages = risk._avertissements(rendements, tail, 30)
        self.assertFalse(any("estime" in m for m in messages), messages)


class TestCasLimites(unittest.TestCase):
    """Les portefeuilles dégénérés, qui doivent traverser sans casser.

    100 % BTC est un benchmark du projet, pas une curiosité : un moteur de
    risque qui lève sur ce cas serait inutilisable là où on en a le plus
    besoin.
    """

    @classmethod
    def setUpClass(cls):
        cls.prix = _marche_synthetique()

    def test_portefeuille_a_un_seul_actif(self):
        rapport = risk.risk_report(self.prix, {"BTC-USD": 1.0}, horizon_days=30)
        self.assertAlmostEqual(rapport["concentration"]["nombre_effectif_actifs"], 1.0, places=9)
        # Pas de corrélation interne, mais pas d'exception non plus.
        self.assertIsNone(rapport["correlations"]["paire_la_plus_correlee"])
        self.assertAlmostEqual(rapport["beta"]["valeur"], 1.0, places=6)

    def test_portefeuille_integralement_en_refuge(self):
        """Cas où la référence du stress testing n'est PAS détenue.

        On veut quand même savoir ce que fait ce portefeuille si BTC
        s'effondre — la réponse est « rien », et c'est une information.
        """
        rapport = risk.risk_report(self.prix, {"USDT-USD": 1.0}, horizon_days=30)
        krach = next(s for s in rapport["stress_tests"] if s["nom"] == "BTC −50%")
        self.assertAlmostEqual(krach["impact_portefeuille"], 0.0, places=9)
        self.assertLess(rapport["volatilite_annualisee"], 0.05)

    def test_un_actif_absent_des_prix_est_ignore_sans_bruit(self):
        poids = {"BTC-USD": 0.6, "DOGE-USD": 0.4}
        serie = risk.portfolio_returns(self.prix, poids, "constant")
        attendu = self.prix["BTC-USD"].pct_change().dropna()
        np.testing.assert_allclose(serie.values, attendu.values, rtol=1e-12)


class TestRapportComplet(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.prix = _marche_synthetique()
        cls.rapport = risk.risk_report(cls.prix, POIDS, horizon_days=30)

    def test_le_rapport_contient_tout_ce_que_lapi_expose(self):
        for cle in ("fenetre", "pertes_de_queue", "volatilite_annualisee",
                    "max_drawdown_fenetre", "beta", "concentration",
                    "correlations", "stress_tests", "avertissements"):
            self.assertIn(cle, self.rapport)

    def test_les_deux_niveaux_de_confiance_sont_rapportes(self):
        self.assertEqual(set(self.rapport["pertes_de_queue"]), {"95", "99"})

    def test_les_pertes_sont_exprimees_en_positif(self):
        """Une VaR négative se lirait comme un gain : convention à tenir."""
        for bloc in self.rapport["pertes_de_queue"].values():
            self.assertGreater(bloc["var_1j"], 0)
            self.assertGreater(bloc["cvar_1j"], 0)

    def test_les_scenarios_baissiers_font_perdre(self):
        impacts = {s["nom"]: s["impact_portefeuille"] for s in self.rapport["stress_tests"]}
        for nom in ("BTC −30%", "BTC −50%", "USDT de-peg"):
            self.assertLess(impacts[nom], 0, nom)
        self.assertGreater(impacts["BTC rebound +40%"], 0)
        # Un choc deux fois plus fort fait perdre deux fois plus : la
        # propagation est linéaire, elle doit le rester.
        self.assertAlmostEqual(impacts["BTC −50%"] / impacts["BTC −30%"], 50 / 30, places=6)

    def test_chaque_scenario_porte_sa_reserve(self):
        """Un scénario sans sa limite d'interprétation est un chiffre nu."""
        for s in self.rapport["stress_tests"]:
            self.assertTrue(s.get("note"), f"{s['nom']} sans note explicative.")


if __name__ == "__main__":
    unittest.main()
