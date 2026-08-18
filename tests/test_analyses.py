"""Les deux analyses de fin de projet, épinglées elles aussi.

La calibration de confiance et la sensibilité aux frais produisent des
conclusions citées dans `README.md`. Ce sont des résultats négatifs — donc
précisément ceux qu'on serait tenté de rouvrir plus tard « au cas où ». Les
épingler évite qu'une piste fermée se rouvre sur une impression.

Ces tests relancent réellement les analyses (quelques secondes, hors ligne)
au lieu de relire leur JSON : c'est le calcul qu'on protège, pas le fichier.
"""

import unittest

from backend import confidence_calibration as calib
from backend import fee_sensitivity as frais


class TestCalibrationDeConfiance(unittest.TestCase):
    """La confiance mesure la timidité de la vue, pas sa fiabilité."""

    @classmethod
    def setUpClass(cls):
        cls.observations = calib.charger_observations()
        cls.hors_stable = [o for o in cls.observations if o["actif"] != calib.STABLECOIN]
        cls.info = calib.information_residuelle(cls.hors_stable)

    def test_echantillon_complet(self):
        self.assertEqual(len(self.observations), 155)   # 31 périodes × 5 actifs
        self.assertEqual(len(self.hors_stable), 124)

    def test_usdt_fabrique_a_lui_seul_la_correlation_groupee(self):
        """Le piège à ne jamais reproduire dans le rapport.

        Groupé, ρ vaut −0,565 et paraît très significatif. Hors USDT il
        s'effondre. Si un jour ces deux valeurs se rapprochent, c'est que les
        données ont changé et que l'avertissement de README.md doit être
        relu.
        """
        import numpy as np

        groupe = calib.correlations(
            np.array([o["confiance"] for o in self.observations]),
            np.array([o["erreur"] for o in self.observations]),
        )
        hors = calib.correlations(
            np.array([o["confiance"] for o in self.hors_stable]),
            np.array([o["erreur"] for o in self.hors_stable]),
        )
        self.assertLess(groupe["spearman_rho"], -0.5)
        self.assertLess(groupe["spearman_p"], 0.001)

        self.assertGreater(hors["spearman_rho"], -0.25)
        self.assertGreater(
            hors["spearman_p"], 0.05,
            "Hors USDT, la corrélation confiance/erreur redevient significative : "
            "la conclusion « non calibrée » de README.md serait à revoir.",
        )

    def test_la_confiance_suit_lampleur_de_la_vue(self):
        """Le mécanisme qui explique tout : sûr = prédit petit.

        Deux liens à vérifier ensemble — le modèle est confiant quand il
        annonce peu, et ce qu'il annonce beaucoup est plus faux. C'est la
        conjonction des deux qui fabrique une fausse calibration.
        """
        confusion = calib.confusion_confiance_volatilite(self.hors_stable)
        self.assertLess(
            confusion["vs_ampleur_vue"]["spearman_rho"], -0.30,
            "La confiance ne suit plus l'ampleur de la vue : l'explication "
            "mécanique retenue dans README.md ne tient plus.",
        )
        self.assertGreater(self.info["ampleur_vue_vs_erreur"]["spearman_rho"], 0.15)
        self.assertLess(self.info["ampleur_vue_vs_erreur"]["spearman_p"], 0.05)

    def test_rien_ne_survit_au_controle_par_lampleur(self):
        """LE résultat : ρ partiel ≈ 0, largement non significatif."""
        partiel = self.info["confiance_vs_erreur_hors_ampleur_vue"]
        self.assertLess(abs(partiel["rho_partiel"]), 0.10)
        self.assertGreater(
            partiel["p"], 0.10,
            "La confiance retrouve de l'information une fois |vue| neutralisée : "
            "la piste fermée dans README.md se rouvrirait.",
        )

    def test_lavantage_sur_la_naive_est_le_plus_grand_quand_la_confiance_est_basse(self):
        """L'IA sert le plus là où elle se dit la moins sûre."""
        tranches = calib.buckets_par_confiance(self.hors_stable)
        self.assertEqual(len(tranches), 3)
        self.assertGreater(
            tranches[0]["avantage_naive"], tranches[-1]["avantage_naive"],
            "L'avantage sur l'extrapolation naïve croît avec la confiance : "
            "la confiance deviendrait utile, contrairement à ce que dit README.md.",
        )

    def test_le_test_de_permutation_reste_non_concluant(self):
        permutation = calib.test_permutation(self.hors_stable)
        self.assertGreater(
            permutation["p_value_unilateral"], 0.05,
            "La confiance porterait désormais une information de timing.",
        )
        # La distribution nulle n'est PAS centrée sur zéro : c'est l'effet de
        # composition entre actifs, et c'est bien pour ça que la corrélation
        # brute ne pouvait pas servir de preuve.
        self.assertLess(permutation["rho_null_moyen"], 0.0)


class TestSensibiliteAuxFrais(unittest.TestCase):
    """L'IA n'est première que si échanger ne coûte rien."""

    @classmethod
    def setUpClass(cls):
        cls.details, cls.resultats, cls.tickers = frais.charger_periodes()

    def test_le_rejeu_reproduit_les_chiffres_publies(self):
        """Le garde-fou du script lui-même : il lève sinon."""
        frais.controler_reproduction(self.details, self.resultats, self.tickers)

    def test_sans_frais_lia_est_premiere(self):
        metriques = frais.rejouer(self.details, self.tickers, 0.0)
        self.assertEqual(frais.classement(metriques)[0], "ia")

    def test_la_fenetre_de_premiere_place_est_derisoire(self):
        """0,008 % — sous le coût d'exécution de n'importe quel acteur."""
        seuil = frais.bascule(self.details, self.tickers, "ia", "btc_hold", {})
        self.assertIsNotNone(seuil)
        self.assertLess(
            seuil, 0.0002,
            "La fenêtre où l'IA est première dépasse 2 points de base : la "
            "conclusion de README.md (« première seulement si c'est gratuit ») "
            "serait à réécrire.",
        )

    def test_le_classement_est_stable_sur_toute_la_plage_realiste(self):
        """De Binance taker (0,10 %) à Kraken taker (0,26 %), l'IA reste 3e.

        C'est ce qui rend la conclusion publiée défendable : elle ne dépend
        pas d'un barème choisi avec chance.
        """
        for taux in (0.0010, 0.0015, 0.0020, 0.0026):
            metriques = frais.rejouer(self.details, self.tickers, taux)
            ordre = frais.classement(metriques)
            self.assertEqual(
                ordre[:3], ["btc_hold", "risk_parity", "ia"],
                f"Classement modifié à {taux:.2%}.",
            )

    def test_le_rebalancement_partiel_finit_par_payer(self):
        """La réfutation du turnover vaut à 0,15 %, pas dans l'absolu."""
        seuil = frais.bascule(self.details, self.tickers, "ia_partial", "ia", {})
        self.assertIsNotNone(seuil)
        self.assertGreater(seuil, frais.TAUX_PUBLIE)
        self.assertLess(seuil, 0.005)

    def test_seule_la_somme_frais_glissement_compte(self):
        """Le modèle n'a qu'un levier, pas deux — à ne pas laisser croire."""
        a = frais.rejouer(self.details, self.tickers, 0.0015)
        b = frais.rejouer(self.details, self.tickers, 0.0010 + 0.0005)
        for nom in a:
            self.assertAlmostEqual(
                a[nom]["cumulative_return"], b[nom]["cumulative_return"], places=12
            )


if __name__ == "__main__":
    unittest.main()
