"""Les subtilités du moteur quantitatif, celles qu'une réécriture raterait.

Ces fonctions sont courtes et paraissent évidentes. Chacune contient
pourtant une décision qui a coûté du temps et qui, si elle disparaissait,
changerait les chiffres publiés sans lever la moindre erreur. C'est
exactement le genre de régression qu'aucune relecture ne rattrape.

Un test par subtilité, avec le pourquoi en commentaire.
"""

import math
import unittest

from backend import black_litterman as bl

TICKERS = ["BTC-USD", "ETH-USD"]


class TestDeriveDesPoids(unittest.TestCase):
    """`drift_weights` : ce que devient un portefeuille qu'on ne touche pas."""

    def test_les_poids_derives_somment_a_un(self):
        derives = bl.drift_weights(
            {"BTC-USD": 0.5, "ETH-USD": 0.5},
            {"BTC-USD": 1.0, "ETH-USD": -0.2},
            TICKERS,
        )
        self.assertAlmostEqual(sum(derives.values()), 1.0, places=12)

    def test_un_actif_qui_monte_voit_sa_part_grossir(self):
        # C'est toute la raison d'être de la fonction : sans transaction, la
        # part d'un actif qui double passe de 50 % à 66,7 %.
        derives = bl.drift_weights(
            {"BTC-USD": 0.5, "ETH-USD": 0.5},
            {"BTC-USD": 1.0, "ETH-USD": 0.0},
            TICKERS,
        )
        self.assertAlmostEqual(derives["BTC-USD"], 2 / 3, places=12)
        self.assertAlmostEqual(derives["ETH-USD"], 1 / 3, places=12)

    def test_portefeuille_aneanti_renvoie_les_poids_intacts(self):
        # Division par zéro évitée : un portefeuille de valeur nulle n'a pas
        # de poids relatifs définis, on renvoie l'existant plutôt que NaN.
        derives = bl.drift_weights(
            {"BTC-USD": 0.5, "ETH-USD": 0.5},
            {"BTC-USD": -1.0, "ETH-USD": -1.0},
            TICKERS,
        )
        self.assertEqual(derives, {"BTC-USD": 0.5, "ETH-USD": 0.5})


class TestTurnover(unittest.TestCase):
    """`compute_turnover` : le volume RÉELLEMENT échangé."""

    def test_premiere_constitution_achete_tout(self):
        turnover = bl.compute_turnover(None, {"BTC-USD": 0.6, "ETH-USD": 0.4}, {}, TICKERS)
        self.assertAlmostEqual(turnover, 1.0, places=12)

    def test_un_portefeuille_laisse_intact_ne_coute_rien(self):
        # LE test qui compte. Le turnover se mesure contre les poids DÉRIVÉS,
        # jamais contre la cible précédente. Un portefeuille qu'on laisse
        # tranquille n'échange rien, même si ses poids ont bougé tout seuls.
        precedents = {"BTC-USD": 0.5, "ETH-USD": 0.5}
        realises = {"BTC-USD": 1.0, "ETH-USD": 0.0}
        derives = bl.drift_weights(precedents, realises, TICKERS)

        turnover = bl.compute_turnover(precedents, derives, realises, TICKERS)

        self.assertAlmostEqual(turnover, 0.0, places=12)
        # Contrôle de sensibilité : si la fonction comparait à la cible
        # précédente au lieu des poids dérivés, elle facturerait 33 % de
        # turnover pour zéro transaction. Le test ci-dessus doit échouer
        # bruyamment dans ce cas — on vérifie ici que l'écart est bien réel,
        # donc que le test a du mordant.
        naif = sum(abs(derives[t] - precedents[t]) for t in TICKERS)
        self.assertAlmostEqual(naif, 1 / 3, places=12)

    def test_bascule_complete_echange_deux_fois_le_notionnel(self):
        # Vendre tout A pour acheter tout B fait bouger 100 % en sortie et
        # 100 % en entrée : le notionnel échangé vaut 2, pas 1.
        turnover = bl.compute_turnover(
            {"BTC-USD": 1.0, "ETH-USD": 0.0},
            {"BTC-USD": 0.0, "ETH-USD": 1.0},
            {"BTC-USD": 0.0, "ETH-USD": 0.0},
            TICKERS,
        )
        self.assertAlmostEqual(turnover, 2.0, places=12)


class TestMetriquesDePerformance(unittest.TestCase):
    """`compute_performance_metrics` : le chemin de richesse."""

    def test_une_perte_des_la_premiere_periode_est_visible(self):
        # Subtilité documentée dans le code : la richesse initiale (1.0) doit
        # figurer en tête du chemin. Sans elle, le premier point serait à la
        # fois pic et creux, et une perte d'entrée deviendrait invisible du
        # max drawdown — un biais qui dépend de la POSITION des pertes, donc
        # capable d'inverser un classement entre stratégies.
        m = bl.compute_performance_metrics([-0.5, 1.0], periods_per_year=12.0)

        self.assertAlmostEqual(m["max_drawdown"], -0.5, places=12)
        # Le cumulé revient exactement à zéro : -50 % puis +100 %.
        self.assertAlmostEqual(m["cumulative_return"], 0.0, places=12)

    def test_rendement_cumule_est_un_produit_pas_une_somme(self):
        m = bl.compute_performance_metrics([0.1, 0.1], periods_per_year=12.0)
        self.assertAlmostEqual(m["cumulative_return"], 0.21, places=12)

    def test_serie_monotone_croissante_na_pas_de_drawdown(self):
        m = bl.compute_performance_metrics([0.05, 0.05, 0.05], periods_per_year=12.0)
        self.assertAlmostEqual(m["max_drawdown"], 0.0, places=12)

    def test_volatilite_indefinie_sur_une_seule_periode(self):
        # Un seul point ne définit pas d'écart-type. On veut un NaN explicite
        # plutôt qu'un zéro qui donnerait un Sharpe infini.
        m = bl.compute_performance_metrics([0.1], periods_per_year=12.0)
        self.assertTrue(math.isnan(m["annualized_volatility"]))


class TestRebalancementPartiel(unittest.TestCase):
    """`compute_partial_rebalance_weights` : la stratégie témoin `ia_partial`."""

    def test_premiere_periode_va_directement_a_la_cible(self):
        cible = {"BTC-USD": 0.7, "ETH-USD": 0.3}
        poids = bl.compute_partial_rebalance_weights(None, cible, {}, TICKERS, lam=0.5)
        self.assertEqual(poids, cible)

    def test_lambda_un_equivaut_au_rebalancement_complet(self):
        cible = {"BTC-USD": 0.7, "ETH-USD": 0.3}
        poids = bl.compute_partial_rebalance_weights(
            {"BTC-USD": 0.5, "ETH-USD": 0.5}, cible,
            {"BTC-USD": 0.0, "ETH-USD": 0.0}, TICKERS, lam=1.0,
        )
        for t in TICKERS:
            self.assertAlmostEqual(poids[t], cible[t], places=12)

    def test_lambda_zero_laisse_le_portefeuille_deriver(self):
        precedents = {"BTC-USD": 0.5, "ETH-USD": 0.5}
        realises = {"BTC-USD": 1.0, "ETH-USD": 0.0}
        poids = bl.compute_partial_rebalance_weights(
            precedents, {"BTC-USD": 0.7, "ETH-USD": 0.3}, realises, TICKERS, lam=0.0,
        )
        derives = bl.drift_weights(precedents, realises, TICKERS)
        for t in TICKERS:
            self.assertAlmostEqual(poids[t], derives[t], places=12)

    def test_lambda_intermediaire_reste_entre_derive_et_cible(self):
        precedents = {"BTC-USD": 0.5, "ETH-USD": 0.5}
        realises = {"BTC-USD": 1.0, "ETH-USD": 0.0}
        cible = {"BTC-USD": 0.2, "ETH-USD": 0.8}
        derives = bl.drift_weights(precedents, realises, TICKERS)
        poids = bl.compute_partial_rebalance_weights(
            precedents, cible, realises, TICKERS, lam=0.5,
        )
        for t in TICKERS:
            bas, haut = sorted((derives[t], cible[t]))
            self.assertGreaterEqual(poids[t], bas - 1e-12)
            self.assertLessEqual(poids[t], haut + 1e-12)


if __name__ == "__main__":
    unittest.main()
