"""La provenance des décisions — priorité n°1 de la revue.

Note complète :
[`docs/research/provenance-des-decisions.md`](../docs/research/provenance-des-decisions.md).

Ce que ces tests protègent, dans l'ordre d'importance :

1. **l'aval se rejoue EXACTEMENT** — sans ça, la trace serait une
   reconstruction plausible et non une preuve ;
2. **le traceur ne SUR-AFFIRME pas** le trou. Une première version comptait
   « 2 % » comme non reproductible alors que ce nombre EST l'un des trois
   échantillons stockés : le traceur gonflait le trou qu'il mesure ;
3. **les deux maillons amont restent déclarés PERDUS.** Le jour où la collecte
   les stockera, ces tests devront changer — c'est voulu, ils marquent l'état.
"""

import unittest

from backend import ablation_agents as ablation
from backend import provenance as prov


class _Campagne(unittest.TestCase):
    """Socle commun : la campagne du bras C, chargée une fois."""

    @classmethod
    def setUpClass(cls):
        cls.periodes = ablation.charger_bras_c()
        if not cls.periodes:
            raise unittest.SkipTest("campagne du bras C absente")
        resultats = ablation._charger(ablation.RESULTS_FILE, "Les résultats publiés")
        cls.tickers = list(resultats["tickers"])


class TestLAvalSeRejoueExactement(_Campagne):
    """La condition de validité de toute la trace."""

    def test_le_poids_se_reproduit_au_bit_pres(self):
        # Trois périodes suffisent à l'épingler ; `--couverture` fait les 31.
        for periode in (self.periodes[0], self.periodes[15], self.periodes[-1]):
            with self.subTest(date=periode["rebalance_date"]):
                ctrl = prov.verifier_la_chaine(periode, self.tickers)
                self.assertLess(
                    ctrl["ecart_max"], 1e-9,
                    "l'aval ne se reproduit pas : la trace serait une "
                    "reconstruction, pas une preuve.",
                )


class TestLaChaineNommeOuElleCasse(_Campagne):
    """Les maillons conservés et les maillons perdus, déclarés comme tels."""

    def setUp(self):
        self.maillons = prov.chaine_de_possession(
            self.periodes[0], "BTC-USD", self.tickers
        )

    def test_les_sept_premiers_maillons_sont_conserves(self):
        for m in self.maillons[:7]:
            with self.subTest(maillon=m["maillon"]):
                self.assertNotEqual(m["etat"], prov.PERDU)

    def test_les_deux_maillons_AMONT_sont_declares_perdus(self):
        """Entrées d'agent et prix : le trou doit rester VISIBLE.

        Si la collecte se met un jour à les stocker, ce test échouera — et
        c'est exactement ce qu'on veut : la note qui décrit le trou devra
        être corrigée en même temps.
        """
        for m in self.maillons[7:]:
            with self.subTest(maillon=m["maillon"]):
                self.assertEqual(m["etat"], prov.PERDU)


class TestLeTraceurNeSurAffirmePas(_Campagne):
    """Un traceur qui gonfle le trou qu'il mesure ne vaut rien."""

    def test_un_echantillon_stocke_compte_comme_REPRODUCTIBLE(self):
        """Le cas réel qui a fait corriger le module.

        Sur (2024-01-01, BTC) l'agent écrit « 2 % ». Ce n'est pas sa vue
        agrégée (1,667) mais bien l'un de ses échantillons `[1, 2, 2]` : il
        figure au dossier, donc il est vérifiable.
        """
        c = prov.citations_non_reproductibles(self.periodes[0], "BTC-USD")
        self.assertIn(2.0, c["citees"])
        self.assertNotIn(
            2.0, c["non_reproductibles"],
            "un nombre présent dans les échantillons stockés est compté comme "
            "non reproductible : le traceur exagère le trou.",
        )

    def test_une_entree_dagent_compte_comme_NON_reproductible(self):
        """Le témoin inverse : sans lui, tout classer « reproductible »
        passerait le test précédent sans rien mesurer."""
        c = prov.citations_non_reproductibles(self.periodes[0], "BTC-USD")
        self.assertTrue(
            c["non_reproductibles"],
            "aucune citation n'est classée non reproductible : le traceur ne "
            "mesure plus rien.",
        )

    def test_la_volatilite_du_dossier_est_ramenee_a_lechelle_ANNUELLE(self):
        """Comparer une σ à l'horizon avec une σ annualisée n'aurait aucun sens.

        Le dossier stocke σ sur l'horizon (30 j) ; l'agent cite de
        l'annualisé. Sans la conversion, la note comparerait deux grandeurs
        différentes et son constat serait un artefact d'unité.
        """
        c = prov.citations_non_reproductibles(self.periodes[0], "BTC-USD")
        pa = self.periodes[0]["bl_diagnostics"]["per_asset"]["BTC-USD"]
        horizon_pct = pa["volatility"] * 100
        self.assertGreater(
            c["volatilite_du_dossier_annualisee_pct"], horizon_pct * 2,
            "la volatilité n'a pas été annualisée : elle est comparée à "
            "l'échelle de l'horizon.",
        )


class TestLaCouverture(_Campagne):
    """Les chiffres que la note publie doivent venir du code."""

    def test_les_deux_maillons_amont_sont_a_zero_partout(self):
        cov = prov.couverture(self.periodes, self.tickers)
        self.assertEqual(cov["avec_entrees_dagent"], 0)
        self.assertEqual(cov["avec_prix_horodates"], 0)

    def test_tous_les_couples_portent_echantillons_et_raisonnement(self):
        cov = prov.couverture(self.periodes, self.tickers)
        self.assertEqual(cov["avec_echantillons_bruts"], cov["couples"])
        self.assertEqual(cov["avec_raisonnement"], cov["couples"])

    def test_laval_est_exact_sur_TOUTE_la_campagne(self):
        cov = prov.couverture(self.periodes, self.tickers)
        self.assertLess(cov["aval_rejoue_ecart_max"], 1e-9)

    def test_la_majorite_des_nombres_cites_nest_pas_verifiable(self):
        """Le constat central de la note, épinglé — sans figer sa valeur exacte.

        On exige la PROPRIÉTÉ (l'essentiel des citations échappe au dossier),
        pas le chiffre : celui-ci dépendrait du texte des raisonnements, qu'un
        rejeu de campagne changerait légitimement.
        """
        cov = prov.couverture(self.periodes, self.tickers)
        self.assertGreater(cov["nombres_cites_par_les_agents"], 0)
        part = (
            cov["dont_non_reproductibles_depuis_le_dossier"]
            / cov["nombres_cites_par_les_agents"]
        )
        self.assertGreater(part, 0.5)


if __name__ == "__main__":
    unittest.main()
