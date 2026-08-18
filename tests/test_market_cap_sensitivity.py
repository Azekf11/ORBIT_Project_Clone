"""La sensibilité du prior à l'approximation de capitalisation.

Le cœur de cette analyse est un fait mathématique : les poids de marché sont
des ratios, donc multiplier toutes les capitalisations ne change rien. Tout
le raisonnement repose dessus — si l'invariance était fausse, la conclusion
« l'approximation est bénigne » tomberait avec elle.

C'est donc la première chose testée, et elle l'est **exactement**, pas à une
tolérance près.
"""

import unittest

import numpy as np
import pandas as pd

from backend import market_cap_sensitivity as mcs

TICKERS = ["BTC-USD", "ETH-USD", "SOL-USD", "USDT-USD"]


def _covariance(vols=(0.14, 0.18, 0.20, 0.04), correlation=0.8):
    r = np.full((len(TICKERS), len(TICKERS)), correlation)
    np.fill_diagonal(r, 1.0)
    # Le stablecoin ne corrèle pas avec le reste.
    r[-1, :] = 0.0
    r[:, -1] = 0.0
    r[-1, -1] = 1.0
    d = np.diag(vols)
    return pd.DataFrame(d @ r @ d, index=TICKERS, columns=TICKERS)


CAPS = {"BTC-USD": 1.26e12, "ETH-USD": 2.26e11, "SOL-USD": 4.2e10, "USDT-USD": 1.8e11}
VUES = {"BTC-USD": 0.038, "ETH-USD": 0.05, "SOL-USD": -0.045, "USDT-USD": 0.001}
CONFIANCES = {"BTC-USD": 0.95, "ETH-USD": 0.90, "SOL-USD": 0.98, "USDT-USD": 1.0}


class TestInvarianceDechelle(unittest.TestCase):
    """Le fait mathématique sur lequel repose toute l'analyse."""

    @classmethod
    def setUpClass(cls):
        cls.cov = _covariance()
        cls.base = mcs.allocation_pour(CAPS, cls.cov, VUES, CONFIANCES, 2.5)

    def test_multiplier_toutes_les_caps_ne_change_rien(self):
        for facteur in (0.001, 0.5, 2.0, 1000.0):
            caps = {t: c * facteur for t, c in CAPS.items()}
            poids = mcs.allocation_pour(caps, self.cov, VUES, CONFIANCES, 2.5)
            self.assertLess(
                mcs.ecart_allocation(self.base, poids), 1e-9,
                f"facteur {facteur} : les poids de marché sont des ratios, "
                "une mise à l'échelle uniforme doit être sans effet.",
            )

    def test_changer_un_seul_actif_a_bien_un_effet(self):
        """Contrôle inverse : sinon le test précédent passerait sur un
        moteur qui ignore purement et simplement les capitalisations."""
        caps = dict(CAPS)
        caps["BTC-USD"] *= 0.3
        poids = mcs.allocation_pour(caps, self.cov, VUES, CONFIANCES, 2.5)
        self.assertGreater(mcs.ecart_allocation(self.base, poids), 1e-6)


class TestChaineBlackLitterman(unittest.TestCase):
    """La chaîne rejouée doit être celle du projet, contraintes comprises."""

    @classmethod
    def setUpClass(cls):
        cls.cov = _covariance()
        cls.poids = mcs.allocation_pour(CAPS, cls.cov, VUES, CONFIANCES, 2.5)

    def test_les_poids_somment_a_un(self):
        # `clean_weights()` de PyPortfolioOpt arrondit à 5 décimales : c'est
        # la même raison qui fait que les poids stockés dans
        # backtest_progress.json somment à 1 ± 1e-5. Exiger mieux ferait
        # échouer un calcul parfaitement sain.
        self.assertAlmostEqual(sum(self.poids.values()), 1.0, delta=1e-4)

    def test_aucun_poids_negatif(self):
        for t, w in self.poids.items():
            self.assertGreaterEqual(w, -1e-9, t)

    def test_le_plafond_usdt_du_projet_est_reproduit(self):
        """Sans lui, un actif à volatilité quasi nulle écrase l'allocation et
        la sensibilité mesurée ne parlerait plus du prior."""
        self.assertLessEqual(self.poids["USDT-USD"], mcs.USDT_MAX_WEIGHT + 1e-6)

    def test_une_vue_tres_confiante_oriente_le_posterior(self):
        """Contrôle de bon sens : le moteur réagit bien aux vues."""
        haussier = mcs.allocation_pour(
            CAPS, self.cov, {**VUES, "SOL-USD": 0.30}, {**CONFIANCES, "SOL-USD": 0.99}, 2.5
        )
        baissier = mcs.allocation_pour(
            CAPS, self.cov, {**VUES, "SOL-USD": -0.30}, {**CONFIANCES, "SOL-USD": 0.99}, 2.5
        )
        self.assertGreater(haussier["SOL-USD"], baissier["SOL-USD"])


class TestEcartAllocation(unittest.TestCase):
    """La métrique doit se lire « fraction du portefeuille arbitrée autrement »."""

    def test_deux_allocations_identiques_donnent_zero(self):
        a = {"BTC-USD": 0.6, "ETH-USD": 0.4}
        self.assertAlmostEqual(mcs.ecart_allocation(a, dict(a)), 0.0, places=12)

    def test_un_transfert_nest_compte_quune_fois(self):
        """Déplacer 10 points de BTC vers ETH doit donner 0,10 et non 0,20."""
        a = {"BTC-USD": 0.6, "ETH-USD": 0.4}
        b = {"BTC-USD": 0.5, "ETH-USD": 0.5}
        self.assertAlmostEqual(mcs.ecart_allocation(a, b), 0.10, places=12)

    def test_deux_allocations_disjointes_donnent_un(self):
        a = {"BTC-USD": 1.0, "ETH-USD": 0.0}
        b = {"BTC-USD": 0.0, "ETH-USD": 1.0}
        self.assertAlmostEqual(mcs.ecart_allocation(a, b), 1.0, places=12)

    def test_la_metrique_est_symetrique(self):
        a = {"BTC-USD": 0.7, "ETH-USD": 0.3}
        b = {"BTC-USD": 0.2, "ETH-USD": 0.8}
        self.assertAlmostEqual(mcs.ecart_allocation(a, b), mcs.ecart_allocation(b, a), places=12)

    def test_un_actif_absent_dun_cote_est_traite_comme_nul(self):
        a = {"BTC-USD": 1.0}
        b = {"BTC-USD": 0.5, "ETH-USD": 0.5}
        self.assertAlmostEqual(mcs.ecart_allocation(a, b), 0.5, places=12)


class TestSensibiliteALaConfiance(unittest.TestCase):
    """Le contrôle qui empêche de sur-conclure.

    Black-Litterman mélange prior et vues selon la confiance. Mesurer la
    sensibilité au prior uniquement à confiance élevée montrerait seulement
    que ces vues-là écrasent le prior, pas que le prior est sans importance.
    """

    def test_le_prior_compte_davantage_quand_la_confiance_baisse(self):
        cov = _covariance()
        base_haute = mcs.allocation_pour(CAPS, cov, VUES, CONFIANCES, 2.5)
        base_basse = mcs.allocation_pour(
            CAPS, cov, VUES, {t: 0.05 for t in CONFIANCES}, 2.5
        )

        caps_perturbees = {**CAPS, "BTC-USD": CAPS["BTC-USD"] * 0.6}
        ecart_haute = mcs.ecart_allocation(
            base_haute, mcs.allocation_pour(caps_perturbees, cov, VUES, CONFIANCES, 2.5)
        )
        ecart_basse = mcs.ecart_allocation(
            base_basse,
            mcs.allocation_pour(caps_perturbees, cov, VUES, {t: 0.05 for t in CONFIANCES}, 2.5),
        )
        self.assertGreater(
            ecart_basse, ecart_haute,
            "À confiance faible, le posterior s'appuie davantage sur le prior : "
            "l'approximation de capitalisation doit y peser plus, pas moins.",
        )


class TestSurLesDonneesDuDepot(unittest.TestCase):
    """L'analyse doit tourner sur les vrais fichiers, pas seulement en labo."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.contexte = mcs.charger_contexte()
        except mcs.ContexteIndisponible as exc:
            raise unittest.SkipTest(str(exc)) from None

    def test_le_contexte_est_complet(self):
        for cle in ("caps", "volatilites", "vues", "confiances", "correlations", "delta"):
            self.assertIn(cle, self.contexte)
        self.assertGreaterEqual(self.contexte["n_periodes_correlation"], 10)

    def test_la_covariance_reconstituee_est_valide(self):
        cov = mcs.covariance_reconstituee(
            self.contexte["volatilites"], self.contexte["correlations"]
        )
        # Symétrique, et diagonale égale aux variances annoncées.
        np.testing.assert_allclose(cov.values, cov.values.T, rtol=1e-12)
        for t, vol in self.contexte["volatilites"].items():
            self.assertAlmostEqual(cov.loc[t, t], vol ** 2, places=10)

    def test_linvariance_dechelle_tient_sur_les_vraies_donnees(self):
        cov = mcs.covariance_reconstituee(
            self.contexte["volatilites"], self.contexte["correlations"]
        )
        controle = mcs.controle_invariance_echelle(self.contexte, cov)
        self.assertTrue(
            controle["invariance_verifiee"],
            "L'invariance d'échelle est le socle de toute l'analyse : "
            "si elle tombe, chercher l'erreur dans la chaîne BL.",
        )


if __name__ == "__main__":
    unittest.main()
