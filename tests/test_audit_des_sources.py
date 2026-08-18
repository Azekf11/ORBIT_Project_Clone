"""L'audit des sources — priorité n°6, testé HORS LIGNE.

Note complète :
[`docs/research/audit-des-sources.md`](../docs/research/audit-des-sources.md).

⚠️ **Le module lui-même exige le réseau** ; ces tests ne l'appellent jamais.
La suite du dépôt est hors ligne par principe, et un test qui téléchargerait
six mois de cotations serait à la fois lent et faux le jour où Binance tousse.
Ce qui est testé ici est ce qui peut l'être sans réseau, et c'est l'essentiel :
la dérivation de la fenêtre, l'appariement des citations, et la carte des
sources.
"""

import unittest

from backend import audit_des_sources as aud


class TestLaFenetreEstCELLEdeLaCollecte(unittest.TestCase):
    """Une fenêtre décalée produirait des indicateurs plausibles et FAUX."""

    def test_la_fenetre_part_du_rebalancement_moins_le_lookback(self):
        periode = {"rebalance_date": "2024-01-01", "lookback_days": 180}
        self.assertEqual(
            aud.fenetre_de_la_periode(periode), ("2023-07-05", "2024-01-01")
        )

    def test_la_fenetre_ne_depasse_JAMAIS_la_date_de_rebalancement(self):
        """La borne haute EST la date d'analyse — sinon c'est une fuite du futur."""
        for lookback in (30, 90, 180, 365):
            periode = {"rebalance_date": "2025-06-15", "lookback_days": lookback}
            debut, fin = aud.fenetre_de_la_periode(periode)
            self.assertEqual(fin, "2025-06-15")
            self.assertLess(debut, fin)


class TestLeSeuilDePreuve(unittest.TestCase):
    """Calibré par la mesure, et il doit rester dans le fossé."""

    def test_le_seuil_separe_la_bonne_fenetre_dun_decalage_dun_jour(self):
        """Les deux régimes MESURÉS encadrent le seuil.

        Bonne fenêtre : 1,45e-05. Décalage d'un jour : 2,01e-02. Le seuil doit
        tomber strictement entre les deux, avec de la marge des deux côtés —
        sinon il classe mal l'un ou l'autre.
        """
        pire_bonne_fenetre = 1.45e-05
        meilleur_decalage = 9.04e-03  # le décalage le MOINS visible (5 jours)
        self.assertGreater(aud.SEUIL_PREUVE, pire_bonne_fenetre * 10)
        self.assertLess(aud.SEUIL_PREUVE, meilleur_decalage)


class TestLApariementDesCitations(unittest.TestCase):
    """Ni sur-affirmer le trou, ni le masquer."""

    PERIODE = {
        "vues_par_specialiste": {
            "BTC-USD": {
                "vue_pct": 1.667,
                "echantillons_pct": [1.0, 2.0, 2.0],
                "raisonnement": (
                    "Rendement attendu de 2% vu la tendance 30 jours de "
                    "+11.99% et la volatilité annualisée de 38.89%."
                ),
            }
        }
    }
    INDICATEURS = {"perf_30j_pct": 11.99, "volatilite_annualisee_pct": 38.89}

    def test_une_entree_recalculee_est_RETROUVEE(self):
        v = aud.verifier_les_citations(self.PERIODE, "BTC-USD", self.INDICATEURS)
        noms = {x["indicateur"] for x in v["retrouvees"]}
        self.assertIn("perf_30j_pct", noms)
        self.assertIn("volatilite_annualisee_pct", noms)

    def test_une_sortie_de_lagent_est_RETROUVEE_aussi(self):
        """« 2 % » est l'un de ses échantillons : le classer orphelin
        gonflerait le trou que l'audit mesure."""
        v = aud.verifier_les_citations(self.PERIODE, "BTC-USD", self.INDICATEURS)
        self.assertNotIn(2.0, v["orphelines"])

    def test_un_nombre_INCONNU_reste_orphelin(self):
        """Le témoin inverse : sans lui, tout apparier passerait les tests
        précédents sans rien mesurer."""
        periode = {
            "vues_par_specialiste": {
                "BTC-USD": {
                    "vue_pct": 1.0,
                    "echantillons_pct": [1.0],
                    "raisonnement": "Un mouvement de ±77.7% est attendu.",
                }
            }
        }
        v = aud.verifier_les_citations(periode, "BTC-USD", self.INDICATEURS)
        self.assertIn(77.7, v["orphelines"])

    def test_la_force_relative_compte_comme_une_ENTREE(self):
        """Elle entre dans l'invite : l'omettre créerait de faux orphelins."""
        periode = {
            "vues_par_specialiste": {
                "BTC-USD": {
                    "vue_pct": 1.0,
                    "echantillons_pct": [1.0],
                    "raisonnement": "La surperformance à 30 j vaut +12.50%.",
                }
            }
        }
        v = aud.verifier_les_citations(
            periode, "BTC-USD", self.INDICATEURS,
            {"surperformance_30j_vs_btc_pts": 12.50},
        )
        self.assertEqual(v["orphelines"], [])


class TestLaCarteDesSources(unittest.TestCase):
    """Le résultat principal de l'audit doit être une DONNÉE, pas un commentaire."""

    def test_chaque_source_porte_un_etat_connu(self):
        for s in aud.CARTE_DES_SOURCES:
            with self.subTest(source=s["source"]):
                self.assertIn(s["etat"], ("RECONSTRUCTIBLE", "APPROXIMÉ", "PERDU"))
                self.assertTrue(s["preuve"])

    def test_les_RSS_sont_la_SEULE_source_perdue(self):
        """Et c'est ce qui rend le verdict fort : elle est désactivée en
        backtest, donc rien de ce que l'agent a vu n'est perdu."""
        perdues = [s for s in aud.CARTE_DES_SOURCES if s["etat"] == "PERDU"]
        self.assertEqual(len(perdues), 1)
        self.assertIn("RSS", perdues[0]["source"])
        # ⚠️ Le fait PORTEUR, et une mutation a survécu sans lui : toute la
        # conclusion de l'audit — « pour les 31 périodes publiées, rien de ce
        # que l'agent a vu n'est perdu » — repose sur la DÉSACTIVATION des RSS
        # en backtest. Une carte qui perdrait cette mention laisserait croire
        # à un trou qui n'affecte pas le résultat publié.
        note = perdues[0]["note"].lower()
        self.assertIn("backtest", note)
        self.assertIn("désactiv", note)

    def test_le_module_najoute_aucun_appel_de_modele(self):
        """Il reconstruit des ENTRÉES ; rejouer les vues serait une autre
        expérience, avec un autre tirage."""
        import inspect
        import re

        source = inspect.getsource(aud)
        sans_commentaires = "\n".join(
            ligne for ligne in source.splitlines()
            if not ligne.lstrip().startswith("#")
        )
        for motif in (r"\bcall_structured\b", r"\bChatGroq\b",
                      r"\bChatGoogleGenerativeAI\b", r"\bexecuter_chaine\b"):
            with self.subTest(motif=motif):
                self.assertIsNone(re.search(motif, sans_commentaires))


if __name__ == "__main__":
    unittest.main()
