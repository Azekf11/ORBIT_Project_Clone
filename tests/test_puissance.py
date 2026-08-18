"""La puissance du plan expérimental — expérience 13.

Ce que ces tests protègent n'est pas une formule : c'est **une décision**. Le
MDE mesuré ici dit si la collecte du bras C peut trancher quoi que ce soit,
donc s'il faut dépenser deux à trois jours de quota Groq. Un calcul qui
dériverait sans qu'on le voie ferait prendre la mauvaise décision, et le
quota, lui, ne se rembourse pas.

Trois familles de contrôles :

1. **l'arithmétique**, sur des séries construites dont la réponse se calcule à
   la main — un MDE ne se vérifie pas en le relisant ;
2. **le sens de la correction d'autocorrélation.** Elle doit toujours
   AUGMENTER le seuil quand les périodes se ressemblent, jamais le baisser.
   Une correction qui se tromperait de sens rendrait le dispositif plus
   confiant qu'il ne peut l'être, ce qui est l'exact contraire de son but ;
3. **les chiffres publiés**, épinglés comme le reste du projet.

Aucun réseau, aucun appel de modèle.
"""

import json
import os
import unittest

import numpy as np

from backend import power_analysis as pa

PROJET = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestArithmetiqueDuMDE(unittest.TestCase):
    """Des séries dont la réponse est connue d'avance."""

    def test_le_mde_suit_la_formule_a_la_main(self):
        """MDE = 2,8 × écart-type / √n, sur la différence appariée en log."""
        rng = np.random.default_rng(4)
        n = 40
        a = rng.normal(0.01, 0.05, n)
        b = rng.normal(0.01, 0.05, n)

        resultat = pa.analyser_duel(a, b)
        difference = np.log1p(a) - np.log1p(b)
        attendu = 2.8 * difference.std(ddof=1) / np.sqrt(n)

        self.assertAlmostEqual(
            resultat["effet_minimal_detectable_par_periode"], attendu, places=12
        )

    def test_deux_series_identiques_ont_un_ecart_nul_et_un_mde_nul(self):
        serie = np.array([0.01, -0.02, 0.05, 0.0, -0.01])
        resultat = pa.analyser_duel(serie, serie)
        self.assertAlmostEqual(resultat["ecart_observe_log_par_periode"], 0.0)
        self.assertAlmostEqual(resultat["effet_minimal_detectable_par_periode"], 0.0)

    def test_le_mde_decroit_en_racine_de_n(self):
        """Quadrupler l'échantillon divise le seuil par deux. C'est ce qui
        rend la question « combien de périodes faudrait-il ? » calculable."""
        rng = np.random.default_rng(9)
        base = rng.normal(0.0, 0.04, 4000)
        court = pa.analyser_duel(base[:100], np.zeros(100))
        long = pa.analyser_duel(base[:400], np.zeros(400))
        rapport = (court["effet_minimal_detectable_par_periode"]
                   / long["effet_minimal_detectable_par_periode"])
        self.assertAlmostEqual(rapport, 2.0, delta=0.25)

    def test_les_periodes_requises_inversent_bien_le_mde(self):
        """Si le calcul est cohérent, demander à détecter exactement le MDE
        doit redonner l'effectif dont on dispose."""
        rng = np.random.default_rng(11)
        n = 60
        a, b = rng.normal(0, 0.03, n), rng.normal(0, 0.03, n)
        resultat = pa.analyser_duel(a, b)
        mde = resultat["effet_minimal_detectable_par_periode"]
        ecart_type = resultat["ecart_type_difference_log"]
        requis = pa._periodes_requises(ecart_type, mde, rho=0.0)
        self.assertAlmostEqual(requis["naif"], n, delta=1)


class TestCorrectionDautocorrelation(unittest.TestCase):
    """Le sens de la correction, et rien d'autre : c'est là qu'une erreur
    passerait inaperçue tout en inversant la conclusion."""

    def test_des_periodes_correlees_reduisent_la_taille_efficace(self):
        self.assertLess(pa.taille_efficace(31, 0.5), 31)
        self.assertAlmostEqual(pa.taille_efficace(31, 0.0), 31.0)

    def test_une_autocorrelation_negative_ne_donne_jamais_plus_de_puissance(self):
        """Sur 31 points, un ρ₁ négatif est au moins autant du bruit
        d'estimation qu'un effet réel. S'en servir pour s'accorder plus de
        puissance qu'on n'en a serait l'erreur inverse de celle qu'on corrige.
        """
        self.assertLessEqual(pa.taille_efficace(31, -0.4), 31.0)
        self.assertLessEqual(pa.taille_efficace(31, -0.9), 31.0)

    def test_la_correction_augmente_toujours_le_seuil(self):
        """Sur les 36 duels réels : jamais un MDE corrigé sous le MDE naïf."""
        rapport = pa.analyser()
        for cle, duel in rapport["duels"].items():
            with self.subTest(duel=cle):
                self.assertGreaterEqual(
                    duel["effet_minimal_detectable_corrige"],
                    duel["effet_minimal_detectable_par_periode"] - 1e-12,
                    "La correction a rendu le dispositif plus confiant : "
                    "c'est l'exact contraire de son rôle.",
                )

    def test_une_serie_fortement_autocorrelee_est_penalisee(self):
        """Construction explicite : une marche lente, très autocorrélée."""
        n = 200
        lente = np.cumsum(np.full(n, 0.001)) + 0.001 * np.arange(n)
        plate = np.zeros(n)
        resultat = pa.analyser_duel(lente, plate)
        self.assertGreater(resultat["autocorrelation_rang_1"], 0.5)
        self.assertGreater(resultat["inflation_due_a_lautocorrelation"], 1.5)


class TestCeQueLaMesureADit(unittest.TestCase):
    """Les chiffres publiés de l'expérience 13, épinglés.

    Ils décident d'une dépense de quota et d'une phrase du rapport : ils ont
    la même raison d'être gelés que le reste.
    """

    @classmethod
    def setUpClass(cls):
        cls.rapport = pa.analyser()

    def test_le_duel_publie_nest_pas_decidable(self):
        """Le résultat le plus important, reformulé : « le dispositif ne
        pouvait pas détecter un effet de cette taille », et non « aucun effet
        n'a été trouvé »."""
        duel = self.rapport["duel_publie"]
        self.assertFalse(duel["observe_depasse_le_seuil"])
        self.assertGreater(duel["rapport_mde_sur_observe"], 10)
        self.assertAlmostEqual(
            duel["effet_minimal_detectable_corrige"], 0.0195, delta=0.001
        )

    def test_aucun_des_36_duels_nest_decidable(self):
        """La phrase qui remet tout le reste à sa place — y compris les écarts
        cumulés spectaculaires."""
        bilan = self.rapport["duels_decidables"]
        self.assertEqual(bilan["n_duels_examines"], 36)
        self.assertEqual(
            bilan["n_decidables"], 0,
            f"Des duels sont devenus décidables : {bilan['liste']}. "
            "Si c'est réel, c'est un résultat majeur et il faut le publier ; "
            "si c'est une régression du calcul, elle inverse une conclusion.",
        )
        self.assertFalse(bilan["ecart_le_plus_large"]["decidable"])

    def test_le_proxy_de_lablation_reste_sous_le_seuil_engage(self):
        """Le préenregistrement engage la décision : au-delà de 2 % par
        période, la collecte du bras C ne doit pas être lancée dans l'espoir
        d'un verdict."""
        verdict = self.rapport["verdict_ablation"]
        self.assertTrue(verdict["peut_trancher"])
        self.assertAlmostEqual(
            verdict["mde_attendu_par_periode"], 0.0119, delta=0.001
        )
        self.assertEqual(verdict["seuil_engage"], 0.02)

    def test_le_proxy_est_annonce_comme_un_proxy(self):
        """`ia` contre `ia_partial` n'est PAS le bras C. Le rapport doit le
        dire là où le chiffre est lu, pas seulement dans une note."""
        self.assertIn("PROXY", self.rapport["duel_proxy_ablation"]["avertissement"])

    def test_il_faut_plus_de_31_periodes_pour_un_effet_de_un_pourcent(self):
        """Ce qui situe l'ablation : à la limite de sa puissance, ni
        clairement suffisante ni absurde."""
        requis = self.rapport["duel_proxy_ablation"]["periodes_requises"]["0.010"]
        self.assertGreater(requis["corrige"], 31)
        self.assertLess(requis["corrige"], 100)

    def test_lechelle_est_annoncee_nette(self):
        """`period_details` ne stocke pas les rendements bruts période par
        période. Présenter l'un de ces chiffres comme un résultat brut serait
        la confusion que le projet combat partout ailleurs."""
        self.assertIn("NETS", self.rapport["echelle"])


class TestLeChiffreNestPlusAffirmeSansMesure(unittest.TestCase):
    """`ablation_agents.py` annonçait « ~1,1 % » sans qu'aucun script du dépôt
    ne le produise. Un chiffre affirmé dans un commentaire et jamais mesuré
    circule, rassure, et personne ne sait d'où il vient."""

    def test_le_harnais_cite_la_mesure_et_sa_provenance(self):
        with open(os.path.join(PROJET, "backend", "ablation_agents.py"), encoding="utf-8") as f:
            source = f.read()
        self.assertIn("power_analysis.py", source,
                      "Le harnais doit dire d'où vient son effet minimal détectable.")
        self.assertNotIn("~1,1 % par période", source)

    def test_la_sortie_json_existe_et_porte_son_verdict(self):
        chemin = os.path.join(PROJET, "power_analysis.json")
        self.assertTrue(os.path.exists(chemin), "Lance `python3 power_analysis.py`.")
        with open(chemin, encoding="utf-8") as f:
            rapport = json.load(f)
        self.assertIn("verdict_ablation", rapport)
        self.assertIn("duels_decidables", rapport)


if __name__ == "__main__":
    unittest.main()
