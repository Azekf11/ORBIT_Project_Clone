"""Intégrité de la campagne collectée.

`backtest_progress.json` porte plusieurs jours de quota LLM. Il n'est pas
régénérable à volonté, et une corruption discrète — une période dupliquée,
un poids négatif, un mélange v1/v2 — ne se verrait qu'au moment où les
chiffres du rapport deviendraient inexplicables.

Ces tests vérifient ce qu'on peut vérifier sans réseau : la structure, la
contiguïté, les bornes, et la signature de campagne.
"""

import json
import os
import unittest

PROGRESS_FILE = "backtest_progress.json"

TICKERS = ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "USDT-USD"]
N_PERIODES = 31

# Les poids sont stockés arrondis à 5 décimales : la somme ne peut pas être
# exacte au flottant près, et exiger mieux ferait échouer un fichier sain.
TOLERANCE_SOMME = 1e-4

# Plafond appliqué aux stratégies pour éviter qu'un portefeuille « prudent »
# ne devienne un fonds monétaire déguisé.
PLAFOND_USDT = 0.30


class TestCampagneCollectee(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        if not os.path.exists(PROGRESS_FILE):
            raise unittest.SkipTest(f"{PROGRESS_FILE} absent.")
        with open(PROGRESS_FILE) as f:
            cls.periodes = json.load(f)

    def test_campagne_complete(self):
        self.assertEqual(len(self.periodes), N_PERIODES)

    def test_signature_de_campagne_v2(self):
        """v2 stocke les confiances, le lookback et l'horizon ; v1 non.

        C'est ce qui distingue les deux campagnes dans le fichier lui-même.
        Sans ce test, un `cp` malheureux depuis `_archive/` remettrait v1 en
        production sans que rien ne le signale — et v1 diffère de v2 de
        13 points bruts sur la stratégie IA.
        """
        for p in self.periodes:
            for cle in ("ai_confidences", "lookback_days", "horizon_days"):
                self.assertIn(
                    cle, p,
                    f"Période {p['rebalance_date']} sans {cle} : c'est la "
                    "signature de la campagne v1, qui vient d'un modèle erroné.",
                )

    def test_fenetre_et_horizon_homogenes(self):
        # Mélanger des horizons rendrait les vues incomparables entre elles,
        # et le calage de Black-Litterman sur l'horizon perdrait son sens.
        self.assertEqual({p["lookback_days"] for p in self.periodes}, {180})
        self.assertEqual({p["horizon_days"] for p in self.periodes}, {30})

    def test_periodes_contigues_et_sans_doublon(self):
        dates = [p["rebalance_date"] for p in self.periodes]
        self.assertEqual(len(set(dates)), len(dates), "Période dupliquée.")

        triees = sorted(self.periodes, key=lambda p: p["rebalance_date"])
        for precedente, suivante in zip(triees, triees[1:], strict=False):  # décalage d'un cran, voulu
            self.assertEqual(
                precedente["next_date"], suivante["rebalance_date"],
                "Trou entre périodes : le cumulé et le max drawdown "
                "l'enjamberaient comme s'il n'existait pas.",
            )

    def test_poids_valides(self):
        for p in self.periodes:
            poids = p["weights"]
            self.assertEqual(set(poids), set(TICKERS), f"Actifs inattendus au {p['rebalance_date']}.")
            self.assertAlmostEqual(
                sum(poids.values()), 1.0, delta=TOLERANCE_SOMME,
                msg=f"Les poids du {p['rebalance_date']} ne somment pas à 1.",
            )
            for t, w in poids.items():
                self.assertGreaterEqual(w, 0.0, f"Poids négatif ({t}, {p['rebalance_date']}) : "
                                                "aucune vente à découvert n'est prévue.")

    def test_plafond_usdt_respecte(self):
        for p in self.periodes:
            self.assertLessEqual(
                p["weights"]["USDT-USD"], PLAFOND_USDT + TOLERANCE_SOMME,
                f"Plafond USDT dépassé au {p['rebalance_date']}.",
            )

    def test_confiances_dans_lintervalle_admissible(self):
        """confiance = 1/(1+5·dispersion) vit mathématiquement dans ]0, 1]."""
        for p in self.periodes:
            for t, c in p["ai_confidences"].items():
                self.assertGreater(c, 0.0, f"Confiance nulle ({t}, {p['rebalance_date']}).")
                self.assertLessEqual(c, 1.0, f"Confiance > 1 ({t}, {p['rebalance_date']}).")

    def test_vues_presentes_pour_tous_les_actifs(self):
        for p in self.periodes:
            self.assertEqual(set(p["ai_views"]), set(TICKERS))
            self.assertEqual(set(p["naive_views"]), set(TICKERS))
            self.assertEqual(set(p["ai_confidences"]), set(TICKERS))


if __name__ == "__main__":
    unittest.main()
