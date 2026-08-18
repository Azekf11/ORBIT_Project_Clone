"""Les paramètres libres du projet, épinglés à leur valeur auditée.

`docs/research/audit-des-parametres.md` classe chaque paramètre par
provenance : fixé a priori, arbitraire mais jamais réglé, ou choisi après
avoir vu les résultats. C'est le document qui répond à la question « avez-vous
optimisé sur votre jeu de test ».

Un document de ce genre pourrit en silence : on change une constante, on
oublie la page, et l'audit devient un mensonge. Ces tests l'en empêchent —
changer une valeur fait échouer la suite et oblige à rouvrir la page.

Ils ne vérifient donc PAS que les valeurs sont bonnes : ils vérifient qu'elles
sont celles qui ont été auditées.
"""

import unittest

from backend import black_litterman as bl
from backend import robustness_analysis as ra


class TestParametresAPriori(unittest.TestCase):
    """Fixés sans regarder les résultats. Les modifier change la méthode."""

    def test_aversion_au_risque(self):
        self.assertAlmostEqual(bl.RISK_AVERSION_DELTA, 2.5, places=12)

    def test_taux_sans_risque(self):
        self.assertAlmostEqual(bl.CRYPTO_RISK_FREE_RATE, 0.0, places=12)

    def test_jours_par_an(self):
        """365 et non 252 : les cryptos cotent 7j/7."""
        self.assertEqual(bl.CRYPTO_DAYS_PER_YEAR, 365)

    def test_plafond_usdt(self):
        """Raison structurelle : un actif à volatilité quasi nulle ressemble à
        un repas gratuit pour un optimiseur moyenne-variance."""
        self.assertAlmostEqual(bl.USDT_MAX_WEIGHT, 0.30, places=12)

    def test_fenetre_et_horizon(self):
        self.assertEqual(bl.BACKTEST_LOOKBACK_DAYS, 180)
        self.assertEqual(bl.BACKTEST_REBALANCE_FREQUENCY_DAYS, 30)

    def test_echantillonnage_llm(self):
        self.assertEqual(bl.N_LLM_SAMPLES, 10)
        self.assertAlmostEqual(bl.LLM_SAMPLING_TEMPERATURE, 0.7, places=12)

    def test_bareme_de_frais(self):
        """0,15 % tout compris. La sensibilité a montré le classement stable
        de 0,05 % à 0,29 % — le choix ne porte donc pas la conclusion."""
        self.assertAlmostEqual(bl.TRANSACTION_FEE_RATE, 0.0010, places=12)
        self.assertAlmostEqual(bl.SLIPPAGE_RATE, 0.0005, places=12)


class TestParametreArbitraireAssume(unittest.TestCase):

    def test_echelle_de_confiance(self):
        """« Choix arbitraire mais documenté », jamais balayé.

        La calibration a montré que le nombre produit est non informatif, ce
        qui réduit l'enjeu — mais le bouton reste libre et doit rester visible.
        """
        self.assertAlmostEqual(bl.LLM_CONFIDENCE_SCALE, 5.0, places=12)


class TestParametresChoisisApresCoup(unittest.TestCase):
    """Les seuls paramètres du projet fixés en regardant les résultats.

    Aucun n'entre dans la stratégie publiée. C'est ce qui rend la situation
    tenable — et c'est exactement ce qu'il faut écrire dans le rapport plutôt
    que de le passer sous silence.
    """

    def test_lambda_du_rebalancement_partiel(self):
        self.assertAlmostEqual(bl.PARTIAL_REBALANCE_LAMBDA, 0.5, places=12)

    def test_ia_partial_nest_pas_la_strategie_publiee(self):
        """Ce qui neutralise le choix a posteriori de λ.

        `ia_partial` est un témoin du compromis turnover/frais. Si elle
        devenait la stratégie mise en avant, le λ choisi après observation
        contaminerait le résultat publié.
        """
        import json
        import os

        if not os.path.exists("backtest_results.json"):
            self.skipTest("backtest_results.json absent.")
        with open("backtest_results.json") as f:
            resultats = json.load(f)

        metriques = resultats["metrics_by_strategy"]
        classement = sorted(metriques, key=lambda n: -metriques[n]["cumulative_return"])
        self.assertNotEqual(
            classement[0], "ia_partial",
            "ia_partial est en tête du classement net : son λ ayant été choisi "
            "après observation, elle ne peut pas porter le résultat publié.",
        )
        self.assertEqual(
            resultats["strategy_labels"]["ia_partial"], "IA — rebalancement partiel",
            "Le libellé doit rester celui d'une variante, pas d'une stratégie "
            "principale.",
        )

    def test_seuils_de_regime(self):
        """Choisis a posteriori, mais testés contre leur propre arbitraire."""
        self.assertAlmostEqual(ra.SEUIL_HAUSSIER, 0.10, places=12)
        self.assertAlmostEqual(ra.SEUIL_BAISSIER, -0.10, places=12)
        self.assertEqual(ra.N_MIN_PAR_REGIME, 5)

    def test_les_seuils_sont_symetriques(self):
        """Un seuil haussier différent du baissier serait un degré de liberté
        de plus, et donc une occasion de plus de choisir ce qui arrange."""
        self.assertAlmostEqual(ra.SEUIL_HAUSSIER, -ra.SEUIL_BAISSIER, places=12)


class TestReproductibilite(unittest.TestCase):
    """Un chiffre cité dans un rapport doit se retrouver à l'identique."""

    def test_les_graines_aleatoires_sont_fixees(self):
        import backend.confidence_calibration as calib

        self.assertIsInstance(ra.SEED, int)
        self.assertIsInstance(calib.SEED, int)

    def test_le_nombre_de_tirages_est_suffisant(self):
        """Un p-value au millième exige au moins quelques milliers de tirages."""
        self.assertGreaterEqual(ra.N_BOOTSTRAP, 1000)
        self.assertGreaterEqual(calib_permutations(), 1000)


def calib_permutations() -> int:
    import backend.confidence_calibration as calib

    return calib.N_PERMUTATIONS


if __name__ == "__main__":
    unittest.main()
