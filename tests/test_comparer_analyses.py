"""Le comparateur d'analyses : `cmp` répond oui/non, lui chiffre l'écart.

**Le mode de défaillance visé n'est pas une erreur**, c'est une conclusion
fausse tirée d'un contrôle mal posé. Deux façons de se tromper, et le projet
a rencontré la première pour de vrai :

- déclarer une divergence là où il n'y a qu'un horodatage — le fichier
  ressort « modifié » sur un rejeu parfaitement identique, et on cherche un
  bug qui n'existe pas ;
- noyer un VERDICT retourné (`depasse_le_seuil` passant de `false` à `true`)
  dans les décimales, parce qu'en Python `isinstance(True, int)` vaut `True`
  et qu'un booléen traité comme un nombre donne un écart de 1,0 anodin.

Aucun réseau, aucun git : les entrées sont des dictionnaires.
"""

import unittest

from backend import comparer_analyses as cmpa


class TestLHorodatageEstIgnore(unittest.TestCase):
    """Le contrôle « le fichier n'apparaît pas dans git status » est FAUX, et
    il a été proposé une fois dans ce projet avant d'être corrigé : chaque
    rapport porte `genere_le`, donc il diffère toujours."""

    def test_seul_lhorodatage_change_donne_identique(self):
        a = {"genere_le": "2026-08-06 03:57:56", "net": 0.3813}
        b = {"genere_le": "2026-08-06 04:41:02", "net": 0.3813}
        self.assertTrue(cmpa.comparer(a, b)["identique"])

    def test_la_liste_des_champs_ignores_reste_courte(self):
        """Chaque ajout est un champ qu'on cesse de surveiller."""
        self.assertLessEqual(len(cmpa.CHAMPS_IGNORES), 3)


class TestUnVerdictQuiChangeNestPasDuBruit(unittest.TestCase):

    def test_un_booleen_inverse_est_signale_a_part(self):
        """`depasse_le_seuil` qui bascule renverse une conclusion. Compté
        comme un écart numérique de 1,0, il passerait pour du bruit dans un
        rapport qui en contient des milliers."""
        a = {"duel": {"depasse_le_seuil": False, "ecart": 0.21}}
        b = {"duel": {"depasse_le_seuil": True, "ecart": 0.21}}
        rapport = cmpa.comparer(a, b)
        self.assertFalse(rapport["identique"])
        self.assertEqual(rapport["ecart_absolu_max"], 0.0,
                         "Le booléen a été compté comme un nombre.")
        self.assertEqual(len(rapport["divergences_non_numeriques"]), 1)
        self.assertEqual(rapport["divergences_non_numeriques"][0]["champ"],
                         ".duel.depasse_le_seuil")

    def test_une_chaine_qui_change_est_signalee(self):
        a = {"verdict": "conforme"}
        b = {"verdict": "non_conforme"}
        self.assertEqual(
            len(cmpa.comparer(a, b)["divergences_non_numeriques"]), 1)


class TestLEcartEstLOCALISE(unittest.TestCase):
    """Un écart sans le nom du champ oblige à rouvrir le fichier à la main."""

    def test_le_champ_le_plus_ecarte_est_nomme(self):
        a = {"bras": {"C": {"net": 0.3813, "turnover": 0.626}}}
        b = {"bras": {"C": {"net": 0.3813, "turnover": 0.700}}}
        rapport = cmpa.comparer(a, b)
        self.assertEqual(rapport["champ_le_plus_ecarte"], ".bras.C.turnover")
        self.assertAlmostEqual(rapport["ecart_absolu_max"], 0.074)

    def test_lecart_relatif_distingue_le_bruit_flottant(self):
        """Le point de tout le module : 1e-16 sur un rendement n'est pas
        « différent », c'est identique à la précision où on le cite."""
        a = {"net": 0.38134567890123456}
        b = {"net": 0.38134567890123460}
        rapport = cmpa.comparer(a, b)
        self.assertFalse(rapport["identique"])
        self.assertLess(rapport["ecart_relatif_max"], 1e-9)

    def test_une_structure_differente_est_dite_telle_quelle(self):
        """Un champ ajouté ou retiré n'est pas un écart de valeur : le dire
        autrement enverrait chercher une divergence numérique inexistante."""
        rapport = cmpa.comparer({"a": 1}, {"a": 1, "b": 2})
        self.assertIn("structure_differente", rapport)
        self.assertFalse(rapport["identique"])


class TestListesEtImbrication(unittest.TestCase):

    def test_les_listes_sont_indexees_dans_le_chemin(self):
        a = {"periodes": [{"net": 0.1}, {"net": 0.2}]}
        b = {"periodes": [{"net": 0.1}, {"net": 0.5}]}
        self.assertEqual(cmpa.comparer(a, b)["champ_le_plus_ecarte"],
                         ".periodes[1].net")

    def test_toutes_les_feuilles_sont_comptees(self):
        a = {"x": {"y": [1, 2, 3]}, "z": "texte"}
        self.assertEqual(cmpa.comparer(a, a)["n_valeurs"], 4)


if __name__ == "__main__":
    unittest.main()
