"""L'analyse de robustesse statistique.

Ce module produit le chiffre le plus dérangeant du projet : la probabilité
que l'avantage de l'IA soit réel. Un bootstrap mal construit donnerait des
intervalles faussement étroits et transformerait un résultat nul en
découverte — l'erreur exactement inverse de celle qu'on cherche à éviter.

Les tests portent donc d'abord sur la CONSTRUCTION du rééchantillonnage :
tirage conjoint entre stratégies, statistiques invariantes à l'ordre,
reproductibilité.
"""

import json
import math
import os
import unittest

import numpy as np

from backend import robustness_analysis as ra

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _series(graine=1, n=31, k=4):
    """Quatre stratégies corrélées, comme dans le vrai backtest."""
    rng = np.random.default_rng(graine)
    commun = rng.normal(0.01, 0.15, n)          # le marché, vu par toutes
    return {
        f"s{i}": commun * (0.8 + 0.15 * i) + rng.normal(0, 0.03, n)
        for i in range(k)
    }


class TestInvarianceALordre(unittest.TestCase):
    """La justification du bootstrap : on ne rééchantillonne que ce qui le supporte."""

    def test_le_rendement_cumule_ne_depend_pas_de_lordre(self):
        """C'est ce qui autorise à mélanger les périodes.

        Le cumulé est un produit, donc commutatif. Si ce test tombait, tout
        le bootstrap serait invalide.
        """
        rng = np.random.default_rng(0)
        serie = rng.normal(0.01, 0.15, 31)
        melangee = rng.permutation(serie)
        self.assertAlmostEqual(
            float(np.prod(1 + serie)), float(np.prod(1 + melangee)), places=12
        )

    def test_le_max_drawdown_depend_de_lordre(self):
        """Contrôle inverse : c'est pour ça qu'il est EXCLU du bootstrap.

        Sans ce test, on pourrait croire l'exclusion superflue.
        """
        import backend.black_litterman as bl

        # Il faut DEUX baisses pour que l'ordre change quelque chose : avec
        # une seule, le creux se mesure toujours depuis le même sommet et les
        # deux permutations donnent le même drawdown par coïncidence.
        #   [-0.2, -0.2, +0.5] : 1 -> 0,80 -> 0,64 -> 0,96   creux 0,64 => -36 %
        #   [-0.2, +0.5, -0.2] : 1 -> 0,80 -> 1,20 -> 0,96   creux 0,96 => -20 %
        enchainees = bl.compute_performance_metrics([-0.2, -0.2, 0.5], 12.0)["max_drawdown"]
        separees = bl.compute_performance_metrics([-0.2, 0.5, -0.2], 12.0)["max_drawdown"]

        self.assertAlmostEqual(enchainees, -0.36, places=9)
        self.assertAlmostEqual(separees, -0.20, places=9)
        self.assertNotAlmostEqual(enchainees, separees, places=6)


class TestBootstrap(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.series = _series()

    def test_le_resultat_est_reproductible(self):
        """Un chiffre cité dans un rapport doit se retrouver à l'identique."""
        a = ra.bootstrap(self.series, n_tirages=500)
        b = ra.bootstrap(self.series, n_tirages=500)
        for nom in self.series:
            self.assertEqual(
                a["par_strategie"][nom]["ic95_bas"], b["par_strategie"][nom]["ic95_bas"]
            )
            self.assertEqual(
                a["par_strategie"][nom]["probabilite_rang_1"],
                b["par_strategie"][nom]["probabilite_rang_1"],
            )

    def test_les_probabilites_de_rang_1_somment_a_un(self):
        """Une seule stratégie peut être première dans chaque tirage."""
        r = ra.bootstrap(self.series, n_tirages=2000)
        total = sum(b["probabilite_rang_1"] for b in r["par_strategie"].values())
        self.assertAlmostEqual(total, 1.0, places=6)

    def test_le_rang_observe_correspond_au_classement_reel(self):
        r = ra.bootstrap(self.series, n_tirages=200)
        observes = {n: b["observe"] for n, b in r["par_strategie"].items()}
        attendu = {n: i + 1 for i, n in enumerate(sorted(observes, key=lambda k: -observes[k]))}
        for nom, bloc in r["par_strategie"].items():
            self.assertEqual(bloc["rang_observe"], attendu[nom], nom)

    def test_lintervalle_encadre_la_mediane_bootstrap(self):
        r = ra.bootstrap(self.series, n_tirages=2000)
        for nom, b in r["par_strategie"].items():
            self.assertLessEqual(b["ic95_bas"], b["median_bootstrap"], nom)
            self.assertLessEqual(b["median_bootstrap"], b["ic95_haut"], nom)


class TestTirageConjoint(unittest.TestCase):
    """La propriété la plus importante, et la plus facile à rater.

    Si chaque stratégie était rééchantillonnée indépendamment, la corrélation
    entre elles disparaîtrait et l'intervalle sur leur ÉCART s'effondrerait —
    on conclurait à une différence significative là où il n'y en a pas.
    """

    def test_une_strategie_contre_elle_meme_donne_un_ecart_exactement_nul(self):
        """Le test qui prouve le tirage conjoint.

        Avec des tirages indépendants, comparer une série à sa copie
        produirait un écart bruité et un intervalle non dégénéré. Avec un
        tirage conjoint, l'écart est nul à chaque tirage.
        """
        series = _series()
        series["copie"] = series["s0"].copy()
        d = ra.duel(series, "s0", "copie", n_tirages=1000)

        self.assertAlmostEqual(d["ecart_observe"], 0.0, places=12)
        self.assertAlmostEqual(d["avantage_log_par_periode"], 0.0, places=12)
        self.assertAlmostEqual(d["avantage_log_ic95_bas"], 0.0, places=12)
        self.assertAlmostEqual(d["avantage_log_ic95_haut"], 0.0, places=12)

    def test_un_avantage_constant_est_detecte_comme_significatif(self):
        """Contrôle inverse : le test précédent ne doit pas passer sur tout.

        Une stratégie qui bat l'autre de 2 points À CHAQUE période est un
        avantage réel — l'intervalle ne doit pas contenir zéro, sinon la
        méthode ne détecterait jamais rien.
        """
        series = _series()
        series["meilleure"] = (1 + series["s0"]) * 1.02 - 1
        d = ra.duel(series, "meilleure", "s0", n_tirages=2000)

        self.assertGreater(d["probabilite_a_bat_b"], 0.999)
        self.assertFalse(d["zero_dans_ic95_log"])
        self.assertAlmostEqual(d["avantage_log_par_periode"], np.log(1.02), places=9)

    def test_lecart_en_log_est_plus_serre_que_lecart_cumule(self):
        """La raison d'avoir ajouté la lecture en log.

        Sur des rendements composés, la variance de marché se MULTIPLIE dans
        le cumulé au lieu de s'annuler, même en tirage apparié. En log elle
        s'annule réellement, et l'intervalle mesure enfin l'avantage propre.
        """
        series = _series()
        d = ra.duel(series, "s0", "s3", n_tirages=2000)
        largeur_cumul = d["ecart_ic95_haut"] - d["ecart_ic95_bas"]
        largeur_log = d["avantage_log_ic95_haut"] - d["avantage_log_ic95_bas"]
        self.assertLess(largeur_log, largeur_cumul)

    def test_le_sens_du_duel_sinverse_proprement(self):
        series = _series()
        ab = ra.duel(series, "s0", "s1", n_tirages=1000)
        ba = ra.duel(series, "s1", "s0", n_tirages=1000)
        self.assertAlmostEqual(
            ab["avantage_log_par_periode"], -ba["avantage_log_par_periode"], places=12
        )
        self.assertAlmostEqual(
            ab["probabilite_a_bat_b"] + ba["probabilite_a_bat_b"], 1.0, delta=0.02
        )


class TestRegimes(unittest.TestCase):

    def _details(self, rendements_btc):
        return [
            {"rebalance_date": f"2024-{i + 1:02d}-01",
             "actual_returns": {"BTC-USD": r}}
            for i, r in enumerate(rendements_btc)
        ]

    def test_le_classement_suit_les_seuils(self):
        details = self._details([0.25, -0.30, 0.02, 0.11, -0.11, 0.10, -0.10])
        regimes = ra.classer_regimes(details)
        # Les seuils sont STRICTS : +10 % pile reste latéral.
        self.assertEqual(
            regimes,
            ["haussier", "baissier", "lateral", "haussier", "baissier", "lateral", "lateral"],
        )

    def test_toutes_les_periodes_sont_classees(self):
        series = _series(n=7)
        details = self._details([0.25, -0.30, 0.02, 0.11, -0.11, 0.10, -0.10])
        analyse = ra.analyse_par_regime(
            {**series, "ia": series["s0"]}, ra.classer_regimes(details)
        )
        self.assertEqual(sum(b["n_periodes"] for b in analyse.values()), 7)

    def test_le_rang_de_lia_est_coherent_avec_les_moyennes(self):
        series = _series(n=10)
        series["ia"] = series.pop("s0")
        details = self._details([0.2] * 5 + [-0.2] * 5)
        analyse = ra.analyse_par_regime(series, ra.classer_regimes(details))
        for regime, bloc in analyse.items():
            moyennes = bloc["rendement_moyen_par_periode"]
            attendu = sorted(moyennes, key=lambda k: -moyennes[k]).index("ia") + 1
            self.assertEqual(bloc["rang_ia"], attendu, regime)


class TestSurLesDonneesPubliees(unittest.TestCase):
    """Le garde-fou : les séries reconstituées doivent coller au publié."""

    def test_lanalyse_tourne_et_reproduit_les_chiffres(self):
        import json
        import os

        import backend.black_litterman as bl

        if not os.path.exists(ra.RESULTS_FILE):
            self.skipTest("backtest_results.json absent.")
        with open(ra.RESULTS_FILE) as f:
            resultats = json.load(f)

        details = sorted(resultats["period_details"], key=lambda d: d["rebalance_date"])
        tickers = resultats.get("tickers", bl.TICKERS)
        taux = bl.TRANSACTION_FEE_RATE + bl.SLIPPAGE_RATE

        bruts, nets = ra.series_par_periode(details, tickers, taux)
        # Lève ModeleDivergent si les séries ne reproduisent pas le publié.
        ra.controler(nets, bruts, resultats["metrics_by_strategy"])

        self.assertEqual(len(nets["ia"]), 31)
        self.assertEqual(len(bruts["ia"]), 31)



class TestJackknife(unittest.TestCase):
    """De combien de périodes la conclusion dépend-elle ?

    Le bootstrap le dit déjà — P(IA devant BTC) = 50,6 % — mais un lecteur
    non statisticien entend mieux « retirer une période sur douze inverse la
    conclusion ». Les deux disent la même chose ; la seconde se retient.

    Sur les données publiées, 12 périodes sur 31 inversent le signe à elles
    seules. Et la plus influente est une période où l'IA PERD lourdement : la
    retirer ferait passer l'avantage de +0,001 à +0,131. L'écart publié est
    donc le résidu de grosses périodes qui se compensent, dans les deux sens.
    """

    def test_deux_series_identiques_donnent_un_ecart_nul(self):
        serie = np.array([0.05, -0.03, 0.02, 0.10, -0.06])
        j = ra.jackknife({"a": serie, "b": serie}, "a", "b")
        self.assertAlmostEqual(j["ecart_log_cumule"], 0.0, places=12)

    def test_un_ecart_franc_et_regulier_est_declare_robuste(self):
        """Si chaque période va dans le même sens, aucun retrait ne peut
        inverser le total."""
        a = np.array([0.05] * 20)
        b = np.array([0.01] * 20)
        j = ra.jackknife({"a": a, "b": b}, "a", "b")
        self.assertEqual(j["n_periodes_qui_inversent_le_signe"], 0)
        self.assertIn("robuste", j["verdict"])

    def test_un_ecart_porte_par_une_seule_periode_est_declare_fragile(self):
        """Le cas réel : dix-neuf périodes neutres, une seule qui décide."""
        a = np.array([0.0] * 19 + [0.30])
        b = np.array([0.0] * 19 + [0.00])
        j = ra.jackknife({"a": a, "b": b}, "a", "b")
        self.assertGreaterEqual(j["n_periodes_qui_inversent_le_signe"], 1)
        self.assertIn("non concluant", j["verdict"])
        self.assertAlmostEqual(j["ecart_sans_la_plus_influente"], 0.0, places=12)

    def test_la_periode_la_plus_influente_est_bien_identifiee(self):
        a = np.array([0.01, 0.50, 0.01, 0.01])
        b = np.zeros(4)
        j = ra.jackknife({"a": a, "b": b}, "a", "b")
        self.assertEqual(j["indices_les_plus_influents"][0], 1)

    def test_des_series_de_longueurs_differentes_sont_refusees_par_leur_NOM(self):
        """Le jackknife est APPARIÉ : des longueurs différentes n'ont pas de sens.

        Vérifier qu'une exception est levée ne prouve rien — numpy en lève une
        de toute façon sur la soustraction, mais elle parle de « shapes » et
        ne nomme ni les séries ni leurs tailles. Sur huit bras comparés deux à
        deux, ça oblige à retrouver le coupable à la main. C'est le MESSAGE
        qui compte, pas l'échec.
        """
        with self.assertRaises(ValueError) as ctx:
            ra.jackknife({"court": np.zeros(20), "long": np.zeros(31)}, "long", "court")
        message = str(ctx.exception)
        self.assertIn("long", message)
        self.assertIn("court", message)
        self.assertIn("31", message)
        self.assertIn("20", message)

    def test_il_est_invariant_a_lordre_des_periodes(self):
        """Comme le cumul dont il dérive — contrairement au max drawdown, que
        le bootstrap exclut pour cette raison exacte."""
        rng = np.random.default_rng(7)
        a, b = rng.normal(0.01, 0.05, 31), rng.normal(0.01, 0.05, 31)
        ordre = rng.permutation(31)
        direct = ra.jackknife({"a": a, "b": b}, "a", "b")
        melange = ra.jackknife({"a": a[ordre], "b": b[ordre]}, "a", "b")
        self.assertAlmostEqual(direct["ecart_log_cumule"],
                               melange["ecart_log_cumule"], places=12)
        self.assertEqual(direct["n_periodes_qui_inversent_le_signe"],
                         melange["n_periodes_qui_inversent_le_signe"])


class TestJackknifePublie(unittest.TestCase):
    """Le chiffre du rapport, épinglé comme les autres.

    S'il change, c'est que la campagne publiée a bougé — et il faut alors
    mettre à jour le rapport, pas le test.
    """

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(RACINE, "robustness_analysis.json")) as f:
            cls.sortie = json.load(f)

    def test_le_jackknife_est_publie(self):
        self.assertIn("jackknife", self.sortie)

    def test_douze_periodes_sur_trente_et_une_inversent_le_signe(self):
        j = self.sortie["jackknife"]["ia_brut vs btc_hold_brut"]
        self.assertEqual(j["n_periodes"], 31)
        self.assertEqual(j["n_periodes_qui_inversent_le_signe"], 12)

    def test_le_verdict_est_non_concluant(self):
        for cle, j in self.sortie["jackknife"].items():
            with self.subTest(duel=cle):
                self.assertIn("non concluant", j["verdict"])

    def test_retirer_la_plus_influente_change_le_signe_du_brut(self):
        """La période la plus influente est une période où l'IA PERD :
        la retirer AMÉLIORE l'écart. C'est ce qui rend le résultat publié
        aussi fragile dans un sens que dans l'autre."""
        j = self.sortie["jackknife"]["ia_brut vs btc_hold_brut"]
        self.assertGreater(j["ecart_log_cumule"], 0)
        self.assertGreater(j["ecart_sans_la_plus_influente"], 0.10)


class TestLeWebRejoueLeJackknifeSansSeTromperDeDuel(unittest.TestCase):
    """La scène du bootstrap recalcule le jackknife dans le navigateur.

    `robustness_analysis.json` ne conserve aucun tirage brut, donc le nuage de
    10 000 points ne peut pas être dessiné sans fabriquer de la donnée. Le
    jackknife, lui, se recalcule exactement depuis les rendements publiés —
    et c'est ce que fait `bootstrap-scene.tsx`.

    Deux choses sont épinglées ici, et la seconde est le vrai risque :

      1. la formule du front reproduit celle de Python au flottant près ;
      2. **elle porte sur le duel NET**, parce que `period_details.returns`
         est net de frais. Afficher ce chiffre sous l'étiquette « brut » ferait
         cohabiter deux duels sous un même nombre — exactement la faute que le
         projet traque depuis les 21 périodes partielles.
    """

    @classmethod
    def setUpClass(cls):
        racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(racine, "backtest_results.json")) as f:
            cls.backtest = json.load(f)
        with open(os.path.join(racine, "robustness_analysis.json")) as f:
            cls.robustesse = json.load(f)
        with open(os.path.join(
            racine, "frontend", "src", "components", "scroll", "bootstrap-scene.tsx"
        )) as f:
            cls.js = f.read()

    def _contributions(self):
        """La formule du front, réécrite à l'identique."""
        return [
            math.log(1 + p["returns"]["ia"]) - math.log(1 + p["returns"]["btc_hold"])
            for p in self.backtest["period_details"]
        ]

    def test_la_somme_reproduit_lecart_cumule_NET(self):
        publie = self.robustesse["jackknife"]["ia_net vs btc_hold_net"]
        self.assertAlmostEqual(
            sum(self._contributions()), publie["ecart_log_cumule"], places=9,
            msg="Le front n'obtiendrait plus l'écart publié : la formule ou la "
                "source des rendements a changé.",
        )

    def test_le_compte_des_inversions_reproduit_le_duel_net(self):
        contributions = self._contributions()
        total = sum(contributions)
        inversions = sum(1 for c in contributions if (total - c > 0) != (total > 0))
        publie = self.robustesse["jackknife"]["ia_net vs btc_hold_net"]
        self.assertEqual(inversions, publie["n_periodes_qui_inversent_le_signe"])

    def test_le_duel_net_et_le_duel_brut_ne_donnent_PAS_le_meme_compte(self):
        """Le contrôle qui donne son sens à l'étiquetage : si les deux duels
        coïncidaient, confondre les étiquettes serait sans conséquence et le
        test précédent ne protégerait rien."""
        net = self.robustesse["jackknife"]["ia_net vs btc_hold_net"]
        brut = self.robustesse["jackknife"]["ia_brut vs btc_hold_brut"]
        self.assertNotEqual(
            net["n_periodes_qui_inversent_le_signe"],
            brut["n_periodes_qui_inversent_le_signe"],
        )

    def test_la_scene_etiquette_explicitement_les_deux_duels(self):
        # Les deux étiquettes, traduites avec la scène : le duel recalculé
        # dans le navigateur est NET, le chiffre publié à côté est BRUT, et
        # les confondre est très exactement la faute que ce test existe pour
        # attraper.
        self.assertIn("net of fees", self.js)
        self.assertIn("on gross return", self.js)
        # La formule elle-même, pour qu'un changement de convention côté front
        # fasse échouer ici plutôt que de dériver en silence.
        self.assertIn("Math.log(1 + p.returns.ia)", self.js)
        self.assertIn("Math.log(1 + p.returns.btc_hold)", self.js)


if __name__ == "__main__":
    unittest.main()
