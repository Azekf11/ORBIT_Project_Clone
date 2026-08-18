"""La règle d'arbitrage de l'agent mère, appliquée par le code.

L'agent mère est le seul point du système où un modèle de langage touche à
un chiffre qui finira dans l'allocation. Sa latitude doit donc être une
propriété du code, pas une consigne dans un prompt : un prompt se
« négocie », un `min(max(...))` ne se négocie pas.

Ces tests vérifient qu'aucune sortie de modèle, même absurde, ne peut
produire une vue que le spécialiste n'aurait pas pu produire lui-même.

Aucun appel de modèle : `consolidate_views` est une fonction pure.
"""

import unittest

from backend.agents.chief_agent import SEUIL_VUE_NULLE_PTS, consolidate_views
from backend.agents.schemas import ArbitrageActif, AssetAgentReport, ChiefDecision


def _rapport(ticker: str, vue: float, confiance: float = 0.7) -> AssetAgentReport:
    return AssetAgentReport(
        ticker=ticker,
        agent=f"agent_{ticker[:3].lower()}",
        specialite="test",
        vue_moyenne_pct=vue,
        dispersion_pct=1.0,
        confiance=confiance,
        signal_majoritaire="neutre",
        raisonnement="—",
        risque_principal="—",
        echantillons_pct=[vue],
        n_echantillons_reussis=1,
        provider="test",
        modele="test",
    )


def _decision(arbitrages) -> ChiefDecision:
    return ChiefDecision(
        lecture_globale="—",
        arbitrages=[
            ArbitrageActif(ticker=t, vue_retenue_pct=v, confiance_retenue=c, justification="—")
            for t, v, c in arbitrages
        ],
        desaccords_notables=[],
        niveau_de_conviction="moyen",
    )


class TestAttenuationAutorisee(unittest.TestCase):

    def test_une_attenuation_partielle_passe_telle_quelle(self):
        vues = consolidate_views(
            decision=_decision([("BTC-USD", 2.0, 0.5)]),
            reports=[_rapport("BTC-USD", 4.0)],
        )
        self.assertAlmostEqual(vues["BTC-USD"]["vue_pct"], 2.0, places=6)
        self.assertAlmostEqual(vues["BTC-USD"]["attenuation"], 0.5, places=6)

    def test_une_attenuation_totale_est_autorisee(self):
        """Ramener une vue à zéro, c'est dire « je n'y crois pas ».

        C'est légitime et ça va vers le prior de marché — direction toujours
        défendable pour qui n'a pas vu le détail des données.
        """
        vues = consolidate_views(
            decision=_decision([("SOL-USD", 0.0, 0.2)]),
            reports=[_rapport("SOL-USD", 50.0)],
        )
        self.assertAlmostEqual(vues["SOL-USD"]["vue_pct"], 0.0, places=6)
        self.assertAlmostEqual(vues["SOL-USD"]["attenuation"], 0.0, places=6)

    def test_conserver_la_vue_du_specialiste_est_autorise(self):
        vues = consolidate_views(
            decision=_decision([("ETH-USD", -6.0, 0.7)]),
            reports=[_rapport("ETH-USD", -6.0)],
        )
        self.assertAlmostEqual(vues["ETH-USD"]["vue_pct"], -6.0, places=6)
        self.assertAlmostEqual(vues["ETH-USD"]["attenuation"], 1.0, places=6)

    def test_latenuation_marche_aussi_sur_une_vue_negative(self):
        """−6 % atténué de moitié fait −3 %, pas +3 %."""
        vues = consolidate_views(
            decision=_decision([("ETH-USD", -3.0, 0.6)]),
            reports=[_rapport("ETH-USD", -6.0)],
        )
        self.assertAlmostEqual(vues["ETH-USD"]["vue_pct"], -3.0, places=6)
        self.assertAlmostEqual(vues["ETH-USD"]["attenuation"], 0.5, places=6)


class TestCeQuiEstInterdit(unittest.TestCase):

    def test_amplifier_un_specialiste_est_refuse(self):
        vues = consolidate_views(
            decision=_decision([("BTC-USD", 14.0, 0.9)]),
            reports=[_rapport("BTC-USD", 4.0)],
        )
        self.assertAlmostEqual(vues["BTC-USD"]["vue_pct"], 4.0, places=6)
        self.assertAlmostEqual(vues["BTC-USD"]["attenuation"], 1.0, places=6)
        self.assertIn("amplification", vues["BTC-USD"]["source"])

    def test_inverser_le_signe_est_refuse(self):
        """Le cas le plus grave : une opinion inverse formée sans les données."""
        vues = consolidate_views(
            decision=_decision([("BTC-USD", -6.0, 0.8)]),
            reports=[_rapport("BTC-USD", 4.0)],
        )
        self.assertAlmostEqual(vues["BTC-USD"]["vue_pct"], 0.0, places=6)
        self.assertIn("inversion", vues["BTC-USD"]["source"])

    def test_inverser_le_signe_dune_vue_negative_est_refuse(self):
        vues = consolidate_views(
            decision=_decision([("ETH-USD", 5.0, 0.8)]),
            reports=[_rapport("ETH-USD", -6.0)],
        )
        self.assertAlmostEqual(vues["ETH-USD"]["vue_pct"], 0.0, places=6)

    def test_une_vue_delirante_ne_peut_pas_passer(self):
        """Le scénario qui justifie tout ce module : un modèle qui déraille."""
        for delire in (999.0, -999.0, 1e9):
            vues = consolidate_views(
                decision=_decision([("BTC-USD", delire, 1.0)]),
                reports=[_rapport("BTC-USD", 4.0)],
            )
            vue = vues["BTC-USD"]["vue_pct"]
            self.assertGreaterEqual(vue, 0.0)
            self.assertLessEqual(vue, 4.0)

    def test_la_confiance_ne_peut_que_baisser(self):
        """Elle vient d'une dispersion mesurée ; l'agent mère n'a rien mesuré."""
        vues = consolidate_views(
            decision=_decision([("BTC-USD", 3.0, 0.99)]),
            reports=[_rapport("BTC-USD", 4.0, confiance=0.55)],
        )
        self.assertAlmostEqual(vues["BTC-USD"]["confiance"], 0.55, places=4)

    def test_la_confiance_peut_baisser(self):
        vues = consolidate_views(
            decision=_decision([("BTC-USD", 3.0, 0.20)]),
            reports=[_rapport("BTC-USD", 4.0, confiance=0.55)],
        )
        self.assertAlmostEqual(vues["BTC-USD"]["confiance"], 0.20, places=4)

    def test_la_confiance_reste_dans_lintervalle_didzorek(self):
        vues = consolidate_views(
            decision=_decision([("BTC-USD", 3.0, 0.0)]),
            reports=[_rapport("BTC-USD", 4.0, confiance=0.5)],
        )
        self.assertGreaterEqual(vues["BTC-USD"]["confiance"], 0.01)
        self.assertLessEqual(vues["BTC-USD"]["confiance"], 1.0)


class TestStablecoin(unittest.TestCase):
    """La garantie qui remplace une consigne de prompt."""

    def test_une_vue_quasi_nulle_est_intouchable(self):
        vues = consolidate_views(
            decision=_decision([("USDT-USD", 3.0, 0.9)]),
            reports=[_rapport("USDT-USD", 0.1)],
        )
        self.assertAlmostEqual(vues["USDT-USD"]["vue_pct"], 0.1, places=6)
        self.assertIn("quasi nulle", vues["USDT-USD"]["source"])

    def test_le_seuil_est_symetrique(self):
        for vue in (SEUIL_VUE_NULLE_PTS * 0.9, -SEUIL_VUE_NULLE_PTS * 0.9):
            vues = consolidate_views(
                decision=_decision([("USDT-USD", 10.0, 0.9)]),
                reports=[_rapport("USDT-USD", vue)],
            )
            self.assertAlmostEqual(vues["USDT-USD"]["vue_pct"], round(vue, 3), places=6)

    def test_au_dela_du_seuil_latenuation_reprend_ses_droits(self):
        vue_specialiste = SEUIL_VUE_NULLE_PTS * 2
        vues = consolidate_views(
            decision=_decision([("XRP-USD", vue_specialiste / 2, 0.5)]),
            reports=[_rapport("XRP-USD", vue_specialiste)],
        )
        self.assertAlmostEqual(vues["XRP-USD"]["attenuation"], 0.5, places=6)


class TestRepliEtTracabilite(unittest.TestCase):

    def test_un_actif_oublie_retombe_sur_son_specialiste(self):
        """Jamais de valeur inventée pour combler un trou."""
        vues = consolidate_views(
            decision=_decision([("BTC-USD", 3.0, 0.6)]),
            reports=[_rapport("BTC-USD", 4.0), _rapport("XRP-USD", -2.0, confiance=0.4)],
        )
        self.assertAlmostEqual(vues["XRP-USD"]["vue_pct"], -2.0, places=6)
        self.assertAlmostEqual(vues["XRP-USD"]["confiance"], 0.4, places=4)
        self.assertIn("non arbitré", vues["XRP-USD"]["source"])

    def test_la_proposition_du_modele_est_conservee_a_cote_du_resultat(self):
        """Sans elle, on ne saurait pas ce que le code a empêché."""
        vues = consolidate_views(
            decision=_decision([("BTC-USD", -6.0, 0.8)]),
            reports=[_rapport("BTC-USD", 4.0)],
        )
        entree = vues["BTC-USD"]
        self.assertAlmostEqual(entree["vue_proposee_pct"], -6.0, places=6)
        self.assertAlmostEqual(entree["vue_specialiste_pct"], 4.0, places=6)
        self.assertAlmostEqual(entree["vue_pct"], 0.0, places=6)

    def test_chaque_entree_porte_sa_source(self):
        vues = consolidate_views(
            decision=_decision([("BTC-USD", 2.0, 0.5), ("ETH-USD", 99.0, 0.9)]),
            reports=[_rapport("BTC-USD", 4.0), _rapport("ETH-USD", 3.0), _rapport("SOL-USD", 8.0)],
        )
        for ticker, entree in vues.items():
            self.assertTrue(entree["source"], ticker)

    def test_tous_les_actifs_rapportes_sont_presents_en_sortie(self):
        tickers = ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "USDT-USD"]
        vues = consolidate_views(
            decision=_decision([("BTC-USD", 1.0, 0.5)]),
            reports=[_rapport(t, 3.0) for t in tickers],
        )
        self.assertEqual(set(vues), set(tickers))


class TestInvariantGlobal(unittest.TestCase):
    """La propriété qui résume tout le module."""

    def test_la_vue_finale_est_toujours_entre_zero_et_celle_du_specialiste(self):
        cas = [
            (4.0, 2.0), (4.0, -6.0), (4.0, 14.0), (4.0, 0.0), (4.0, 4.0),
            (-6.0, -3.0), (-6.0, 5.0), (-6.0, -20.0), (-6.0, 0.0),
            (50.0, 0.0), (0.2, 9.0), (-0.2, -9.0),
        ]
        for specialiste, propose in cas:
            vues = consolidate_views(
                decision=_decision([("BTC-USD", propose, 0.5)]),
                reports=[_rapport("BTC-USD", specialiste)],
            )
            finale = vues["BTC-USD"]["vue_pct"]
            bas, haut = sorted((0.0, specialiste))
            self.assertGreaterEqual(
                finale, bas - 1e-6,
                f"spécialiste {specialiste}, proposé {propose} -> {finale}",
            )
            self.assertLessEqual(
                finale, haut + 1e-6,
                f"spécialiste {specialiste}, proposé {propose} -> {finale}",
            )


if __name__ == "__main__":
    unittest.main()
