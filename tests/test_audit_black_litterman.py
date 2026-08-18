"""Les paramètres de Black-Litterman : ce qu'ils valent, et ce qu'ils font.

**Écrit après un audit mathématique du 2026-08-06**, dont le but était de
débusquer les défauts de bibliothèque hérités sans être choisis. Trois des
quatre soupçons se sont révélés infondés ; le quatrième est réel et se
mesure ici.

Chaque test épingle un FAIT MESURÉ sur le vrai chemin de code, pas une
intention. Aucun réseau, aucun appel de modèle : les prix sont construits.
"""

import unittest

import numpy as np
import pandas as pd
from pypfopt.black_litterman import BlackLittermanModel
from pypfopt.efficient_frontier import EfficientFrontier

from backend.noyau.config import (
    CONFIANCE_MAX,
    CRYPTO_RISK_FREE_RATE,
    LLM_CONFIDENCE_SCALE,
    TAU_BLACK_LITTERMAN,
    USDT_MAX_WEIGHT,
)
from backend.noyau.optimiseur import prior_de_marche

HORIZON = 30


def _marche(graine=7, n=400):
    """Un marché synthétique à cinq actifs, dont un stablecoin."""
    rng = np.random.default_rng(graine)
    index = pd.date_range("2025-01-01", periods=n, freq="D")
    prix = pd.DataFrame(
        {
            "BTC-USD": 100 * np.cumprod(1 + rng.normal(0.0015, 0.030, n)),
            "ETH-USD": 100 * np.cumprod(1 + rng.normal(0.0010, 0.040, n)),
            "SOL-USD": 100 * np.cumprod(1 + rng.normal(0.0010, 0.055, n)),
            "XRP-USD": 100 * np.cumprod(1 + rng.normal(0.0005, 0.045, n)),
            "USDT-USD": np.full(n, 1.0),
        },
        index=index,
    )
    caps = {"BTC-USD": 1.3e12, "ETH-USD": 4e11, "SOL-USD": 8e10,
            "XRP-USD": 1.2e11, "USDT-USD": 1.4e11}
    return prix, caps


def _poids(cov, pi, vues, confiances, tau=TAU_BLACK_LITTERMAN):
    bornes = [(0, USDT_MAX_WEIGHT) if t == "USDT-USD" else (0, 1)
              for t in cov.columns]
    bl = BlackLittermanModel(cov, pi=pi, absolute_views=vues, omega="idzorek",
                             view_confidences=confiances, tau=tau)
    ef = EfficientFrontier(bl.bl_returns(), bl.bl_cov(), weight_bounds=bornes)
    ef.max_sharpe(risk_free_rate=CRYPTO_RISK_FREE_RATE)
    return bl, np.array([ef.clean_weights()[t] for t in cov.columns])


class TestTau(unittest.TestCase):
    """τ est ÉCRIT, et l'audit a établi qu'il est presque inerte ici."""

    @classmethod
    def setUpClass(cls):
        prix, caps = _marche()
        cls.cov, cls.pi = prior_de_marche(prix, caps, horizon_days=HORIZON)
        cls.vues = {"BTC-USD": .02, "ETH-USD": .015, "SOL-USD": .025,
                    "XRP-USD": .05, "USDT-USD": .005}
        cls.conf = [.90, .85, .80, .70, .95]

    def test_tau_est_explicite_et_non_herite_du_defaut(self):
        """PyPortfolioOpt applique 0.05 quand on ne dit rien. Même valeur ici,
        mais ÉCRITE : un défaut de bibliothèque n'est pas un choix."""
        import inspect

        defaut = inspect.signature(
            BlackLittermanModel.__init__).parameters["tau"].default
        self.assertEqual(TAU_BLACK_LITTERMAN, defaut,
                         "Changer τ déplace les poids — c'est une expérience "
                         "à préenregistrer, pas un ajustement.")

        source = inspect.getsource(
            __import__("backend.noyau.optimiseur", fromlist=["x"]))
        self.assertIn("tau=TAU_BLACK_LITTERMAN", source,
                      "τ doit être PASSÉ au modèle, pas seulement déclaré.")

    def test_tau_sannule_dans_la_moyenne_posterior(self):
        """Le fait contre-intuitif de l'audit.

        Avec `omega="idzorek"`, Ω = τ·α·PΣPᵀ : les deux termes du posterior —
        (τΣ)⁻¹ et Ω⁻¹ — s'échelonnent en 1/τ, donc τ disparaît. Conséquence
        pratique : **l'arbitrage prior ↔ vue ne se pilote PAS par τ dans ce
        projet, il se pilote par la confiance.** C'est ce qui donne son sens à
        `confidence_sensitivity.py`.
        """
        reference = None
        for tau in (0.01, 0.05, 0.25, 1.0):
            bl = BlackLittermanModel(self.cov, pi=self.pi,
                                     absolute_views=self.vues, omega="idzorek",
                                     view_confidences=self.conf, tau=tau)
            posterior = bl.bl_returns().to_numpy()
            if reference is None:
                reference = posterior
            with self.subTest(tau=tau):
                np.testing.assert_allclose(posterior, reference, atol=1e-12)

    def test_tau_survit_en_revanche_dans_la_covariance_posterior(self):
        """La nuance qui empêche de conclure « τ ne sert à rien ».

        `bl_cov()` en dépend, et l'optimiseur le consomme. À τ = 0,05 l'écart
        reste sous 0,5 pt ; à τ = 1 il atteint plusieurs points. Fixer τ bas
        et explicitement est donc une protection réelle.
        """
        _, base = _poids(self.cov, self.pi, self.vues, self.conf, tau=0.05)
        _, loin = _poids(self.cov, self.pi, self.vues, self.conf, tau=1.0)
        ecart = float(np.abs(loin - base).max())
        self.assertGreater(ecart, 0.005,
                           "Si τ n'atteignait plus du tout les poids, ce test "
                           "ne protégerait plus rien — vérifier bl_cov().")
        self.assertLess(ecart, 0.10)


class TestDivergenceIdzorek(unittest.TestCase):
    """À confiance = 1, Ω = 0 et le prior de marché est ÉCRASÉ.

    C'est le seul vrai défaut trouvé par l'audit, et il se produit sur des
    données réelles : `confiance = 1/(1+5·dispersion)` vaut exactement 1,000
    quand les N réponses du modèle sont identiques. Constaté sur `USDT-USD`
    dans la campagne publiée, et sur `BTC-USD` / `XRP-USD` dans le bras C.

    Voir `experiments/preenregistrements/14-plafond-de-confiance.md`.
    """

    @classmethod
    def setUpClass(cls):
        prix, caps = _marche()
        cls.cov, cls.pi = prior_de_marche(prix, caps, horizon_days=HORIZON)
        cls.vues = {"BTC-USD": .02, "ETH-USD": .015, "SOL-USD": .025,
                    "XRP-USD": .05, "USDT-USD": .005}

    def test_une_dispersion_nulle_produit_une_confiance_de_UN(self):
        """La source du problème, dans les DEUX chaînes de production."""
        from backend.agents.market_agents import _confidence_from_dispersion
        from backend.noyau.vues import _confidence_from_std

        self.assertEqual(_confidence_from_std(0.0), CONFIANCE_MAX)
        self.assertEqual(_confidence_from_dispersion(0.0), CONFIANCE_MAX)

    def test_a_confiance_un_omega_est_nul_et_le_prior_disparait(self):
        """Le mécanisme, mesuré : le posterior devient la vue, exactement."""
        conf = [1.0, .85, .80, .70, .95]
        bl, _ = _poids(self.cov, self.pi, self.vues, conf)
        self.assertEqual(float(np.diag(bl.omega)[0]), 0.0,
                         "α = (1−c)/c vaut 0 à c = 1 : Ω s'annule.")
        self.assertAlmostEqual(bl.bl_returns()["BTC-USD"],
                               self.vues["BTC-USD"], places=9,
                               msg="Le posterior doit coller EXACTEMENT à la "
                                   "vue : c'est ça, écraser le prior.")
        # Et le prior disait autre chose — sinon il n'y aurait rien à écraser.
        self.assertGreater(abs(self.pi["BTC-USD"] - self.vues["BTC-USD"]), 0.01)

    def test_le_plafond_supprimerait_la_divergence(self):
        """Le correctif préenregistré, vérifié sans être activé.

        On ne teste pas `CONFIANCE_MAX` à sa valeur courante — il vaut 1.0
        pendant la campagne du bras C, délibérément. On teste que la VALEUR
        VISÉE ferait ce qu'on en attend : Ω strictement positif, prior
        conservé.
        """
        conf = [0.95, .85, .80, .70, .95]
        bl, _ = _poids(self.cov, self.pi, self.vues, conf)
        self.assertGreater(float(np.diag(bl.omega)[0]), 0.0)
        self.assertNotAlmostEqual(bl.bl_returns()["BTC-USD"],
                                  self.vues["BTC-USD"], places=4)

    def test_le_plafond_est_ACTIF_et_son_verdict_est_consigne(self):
        """**Activé le 2026-08-06, après la campagne, comme préenregistré.**

        La version précédente de ce test exigeait `CONFIANCE_MAX == 1.0` et
        demandait de consigner le verdict AVANT de la changer. C'est ce qui a
        été fait : les quatre prédictions de l'expérience 14 tiennent (écart
        de poids médian 0,000 pt, maximal 2,635 pt, effet net +0,38 pt, USDT
        sous 0,1 pt), et la fiche porte son verdict.

        Le contrôle bascule donc dans l'autre sens, et il garde la même
        propriété : **la constante et sa justification écrite ne peuvent pas
        diverger.** Un plafond ramené à 1.0 sans toucher à la fiche, ou une
        autre valeur choisie en silence, fait échouer ce test.
        """
        import os

        self.assertEqual(CONFIANCE_MAX, 0.95,
                         "Le plafond a changé de valeur : consigner la raison "
                         "dans le préenregistrement 14 AVANT de changer ce "
                         "test.")
        racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        prereg = os.path.join(racine, "experiments", "preenregistrements",
                              "14-plafond-de-confiance.md")
        self.assertTrue(os.path.exists(prereg))
        with open(prereg, encoding="utf-8") as f:
            texte = f.read()
        self.assertIn("VERDICT", texte,
                      "Le plafond est actif mais la fiche ne porte aucun "
                      "verdict : la constante redevient un choix non justifié.")
        self.assertIn("bras C", texte)
        # Le plafond ne vaut JAMAIS rétroactivement : les chiffres publiés ne
        # bougent pas. Le dire dans la fiche est ce qui empêche une session
        # future de « rejouer proprement » le backtest sous la nouvelle règle.
        self.assertIn("rien de rétroactif", texte.lower().replace("**", ""))

    def test_le_plafond_mord_reellement_sur_une_confiance_de_1(self):
        """Le plafond serait inutile s'il n'était pas APPLIQUÉ là où la
        confiance se calcule. Trois réponses identiques donnent une dispersion
        nulle, donc une confiance de 1,000 — c'est-à-dire Ω = 0 et le prior
        intégralement écrasé. C'est le cas que l'expérience 14 visait, et il
        s'est produit trois fois dans la campagne du bras C."""
        from backend.noyau.vues import _confidence_from_std

        # Dispersion nulle = N réponses identiques. Sans plafond, la formule
        # 1/(1+5·σ) rend exactement 1,000.
        self.assertAlmostEqual(_confidence_from_std(0.0), CONFIANCE_MAX,
                               msg="Une dispersion nulle passe encore à 1,000 : "
                                   "le plafond n'est pas appliqué au calcul.")
        self.assertLess(_confidence_from_std(0.0), 1.0)
        # Et il ne touche à RIEN d'autre : une dispersion ordinaire garde sa
        # valeur, sinon le plafond deviendrait un facteur d'échelle déguisé.
        self.assertLess(_confidence_from_std(0.05), CONFIANCE_MAX)


class TestCeQuiEtaitDejaCorrect(unittest.TestCase):
    """Les trois soupçons de l'audit qui se sont révélés infondés.

    Ils sont épinglés quand même : c'est précisément parce qu'ils sont
    corrects aujourd'hui qu'une régression y passerait inaperçue.
    """

    def test_la_covariance_est_regularisee_ledoit_wolf(self):
        """Pas de covariance empirique brute : elle devient singulière sur un
        marché aussi corrélé que la crypto."""
        import inspect

        from backend.noyau import optimiseur

        source = inspect.getsource(optimiseur.prior_de_marche)
        self.assertIn("CovarianceShrinkage", source)
        self.assertIn("ledoit_wolf", source)
        self.assertNotIn("sample_cov", source)

    def test_omega_vient_didzorek_pas_dune_inversion_naive(self):
        import inspect

        from backend.noyau import optimiseur

        source = inspect.getsource(optimiseur)
        self.assertIn('omega="idzorek"', source)
        self.assertIn("view_confidences", source)

    def test_le_taux_sans_risque_est_zero_et_partout_le_meme(self):
        """Pas un 0.02 hérité en douce. Et surtout : LA MÊME valeur pour le
        prior implicite et pour max_sharpe — deux taux différents casseraient
        la cohérence du modèle."""
        from backend.noyau import metriques

        self.assertEqual(CRYPTO_RISK_FREE_RATE, 0.0)
        self.assertIs(metriques.CRYPTO_RISK_FREE_RATE, CRYPTO_RISK_FREE_RATE)

    def test_le_docstring_du_sharpe_dit_ce_que_le_taux_nul_implique(self):
        """Un Sharpe à taux nul n'est pas un Sharpe à taux réel : l'agent
        macro récupère FEDFUNDS à 4-5 % sur la période. Le classement est
        intact, l'ordre de grandeur absolu ne l'est pas — et ça doit être
        écrit là où quelqu'un le lira."""
        from backend.noyau.metriques import compute_performance_metrics

        doc = compute_performance_metrics.__doc__ or ""
        self.assertIn("taux réel", doc)
        # Le docstring avait été corrompu par un découpage antérieur : un bloc
        # de constante s'était inséré au milieu d'une phrase.
        self.assertNotIn("CRYPTO_DAYS_PER_YEAR = 365", doc)

    def test_lechelle_de_confiance_reste_a_sa_valeur_auditee(self):
        self.assertEqual(LLM_CONFIDENCE_SCALE, 5.0)


if __name__ == "__main__":
    unittest.main()
