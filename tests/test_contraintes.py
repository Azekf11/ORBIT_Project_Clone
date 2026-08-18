"""Les contraintes de l'utilisateur : des BORNES, jamais une retouche.

Ce que ce fichier protège, dans l'ordre d'importance :

1. **La non-régression.** `enforce` est traversé par les chiffres publiés.
   Sans contraintes, son résultat doit être IDENTIQUE au flottant près à ce
   qu'il était — c'est la condition qui autorisait à y toucher.
2. **L'impossible est DÉCLARÉ.** « BTC ≥ 70 % et ≤ 20 % » lève avec ses
   conflits ; on ne choisit jamais silencieusement l'une des deux bornes.
3. **Le garde-fou n'est pas négociable.** Une contrainte utilisateur peut
   restreindre plus que le profil, jamais desserrer.

Aucun réseau, aucun appel de modèle.
"""

import unittest

from backend import risk_guard
from backend.contraintes import (
    ContraintesImpossibles,
    ContraintesUtilisateur,
    projeter,
)

# Une allocation de départ plausible, volontairement concentrée : c'est le cas
# où les bornes mordent réellement.
DEPART = {
    "BTC-USD": 0.55, "ETH-USD": 0.20, "SOL-USD": 0.10,
    "XRP-USD": 0.10, "USDT-USD": 0.05,
}


class TestLaNonRegression(unittest.TestCase):
    """⚠️ Le contrôle qui autorisait la modification de `risk_guard`."""

    def test_sans_contraintes_le_resultat_est_INCHANGE(self):
        for profil in risk_guard.PROFILS.values():
            with self.subTest(profil=profil.nom):
                sans = risk_guard.enforce(dict(DEPART), profil)
                nul = risk_guard.enforce(dict(DEPART), profil, contraintes=None)
                vide = risk_guard.enforce(dict(DEPART), profil,
                                          contraintes=ContraintesUtilisateur())
                for t in sans["poids_apres"]:
                    self.assertAlmostEqual(sans["poids_apres"][t],
                                           nul["poids_apres"][t], places=12)
                    self.assertAlmostEqual(sans["poids_apres"][t],
                                           vide["poids_apres"][t], places=12)
                # Et le JOURNAL ne gagne aucune ligne : une entrée
                # « contrainte » sur une requête sans contrainte ferait croire
                # à une correction qui n'a pas eu lieu.
                self.assertEqual(len(sans["journal"]), len(vide["journal"]))
                self.assertFalse(
                    any(e["action"] == "contrainte_utilisateur"
                        for e in vide["journal"]))


class TestLesBornesSontRESPECTEES(unittest.TestCase):
    def test_un_actif_exclu_tombe_a_zero_et_y_reste(self):
        """Exclu = plafond à ZÉRO, et l'actif reste dans le tableau : le
        lecteur doit voir que le système a bien pris sa demande en compte."""
        c = ContraintesUtilisateur(exclus=frozenset({"SOL-USD"}))
        r = risk_guard.enforce(dict(DEPART), risk_guard.PROFILS["modere"],
                               contraintes=c)
        self.assertIn("SOL-USD", r["poids_apres"])
        self.assertAlmostEqual(r["poids_apres"]["SOL-USD"], 0.0, places=9)
        self.assertAlmostEqual(sum(r["poids_apres"].values()), 1.0, places=9)

    def test_un_plafond_utilisateur_est_tenu(self):
        c = ContraintesUtilisateur(poids_max={"USDT-USD": 0.02})
        r = risk_guard.enforce(dict(DEPART), risk_guard.PROFILS["modere"],
                               contraintes=c)
        self.assertLessEqual(r["poids_apres"]["USDT-USD"], 0.02 + 1e-9)

    def test_un_plancher_utilisateur_est_tenu(self):
        c = ContraintesUtilisateur(poids_min={"ETH-USD": 0.30})
        r = risk_guard.enforce(dict(DEPART), risk_guard.PROFILS["modere"],
                               contraintes=c)
        self.assertGreaterEqual(r["poids_apres"]["ETH-USD"], 0.30 - 1e-9)
        self.assertAlmostEqual(sum(r["poids_apres"].values()), 1.0, places=9)

    def test_la_correction_est_JOURNALISEE(self):
        """Un poids doit toujours être attribuable — au modèle, au garde-fou,
        ou à l'utilisateur. Jamais indéterminé (principe n°6)."""
        c = ContraintesUtilisateur(exclus=frozenset({"XRP-USD"}))
        r = risk_guard.enforce(dict(DEPART), risk_guard.PROFILS["modere"],
                               contraintes=c)
        entrees = [e for e in r["journal"] if e["action"] == "contrainte_utilisateur"]
        self.assertEqual(len(entrees), 1)
        self.assertIn("XRP-USD", entrees[0]["actifs"])


class TestLeGardeFouNestPasNegociable(unittest.TestCase):
    """⚠️ Une préférence peut RESTREINDRE, jamais DESSERRER."""

    def test_un_plafond_utilisateur_plus_genereux_est_ignore(self):
        profil = risk_guard.PROFILS["modere"]  # 45 % par actif risqué
        c = ContraintesUtilisateur(poids_max={"BTC-USD": 0.95})
        r = risk_guard.enforce(dict(DEPART), profil, contraintes=c)
        self.assertLessEqual(r["poids_apres"]["BTC-USD"],
                             profil.poids_max_par_actif + 1e-9)

    def test_l_INTERSECTION_elle_meme_retient_la_borne_la_plus_stricte(self):
        """⚠️ Le contrôle sur les poids FINAUX ne suffit pas : le garde-fou
        replafonne en aval, donc une intersection cassée (`plafond =
        poids_max` au lieu de `min(...)`) reste invisible sur le résultat.
        Mesuré par mutation. On interroge donc la fusion elle-même — c'est
        elle qui porte la règle « la plus stricte gagne »."""
        profil = risk_guard.PROFILS["modere"]
        plafonds_profil = risk_guard._plafonds_par_actif(DEPART, profil)
        _, plafonds = ContraintesUtilisateur(
            poids_max={"BTC-USD": 0.95, "ETH-USD": 0.10}
        ).bornes_effectives(DEPART.keys(), plafonds_profil)
        # Plus généreux que le profil → le profil gagne.
        self.assertAlmostEqual(plafonds["BTC-USD"], profil.poids_max_par_actif,
                               places=12)
        # Plus strict que le profil → l'utilisateur gagne.
        self.assertAlmostEqual(plafonds["ETH-USD"], 0.10, places=12)

    def test_le_plafond_du_stablecoin_du_profil_tient_aussi(self):
        profil = risk_guard.PROFILS["modere"]  # refuge ≤ 30 %
        c = ContraintesUtilisateur(poids_min={"USDT-USD": 0.50})
        with self.assertRaises(ContraintesImpossibles) as capture:
            risk_guard.enforce(dict(DEPART), profil, contraintes=c)
        self.assertTrue(any("USDT" in m for m in capture.exception.conflits))


class TestLimpossibleEstDECLARE(unittest.TestCase):
    def test_min_superieur_a_max_sur_le_meme_actif(self):
        c = ContraintesUtilisateur(poids_min={"BTC-USD": 0.70},
                                   poids_max={"BTC-USD": 0.20})
        with self.assertRaises(ContraintesImpossibles) as capture:
            risk_guard.enforce(dict(DEPART), risk_guard.PROFILS["offensif"],
                               contraintes=c)
        self.assertTrue(any("BTC-USD" in m for m in capture.exception.conflits))

    def test_exclu_et_exige_en_meme_temps(self):
        c = ContraintesUtilisateur(exclus=frozenset({"BTC-USD"}),
                                   poids_min={"BTC-USD": 0.10})
        with self.assertRaises(ContraintesImpossibles):
            risk_guard.enforce(dict(DEPART), risk_guard.PROFILS["modere"],
                               contraintes=c)

    def test_les_minimums_depassent_le_portefeuille(self):
        c = ContraintesUtilisateur(
            poids_min={"BTC-USD": 0.40, "ETH-USD": 0.40, "SOL-USD": 0.40})
        with self.assertRaises(ContraintesImpossibles) as capture:
            risk_guard.enforce(dict(DEPART), risk_guard.PROFILS["offensif"],
                               contraintes=c)
        self.assertTrue(any("more than" in m for m in capture.exception.conflits))

    def test_tout_exclure_est_impossible_et_le_dit(self):
        c = ContraintesUtilisateur(exclus=frozenset(DEPART))
        with self.assertRaises(ContraintesImpossibles) as capture:
            risk_guard.enforce(dict(DEPART), risk_guard.PROFILS["modere"],
                               contraintes=c)
        # ⚠️ Le test cherchait « cannot fill » — un CONSTAT. Le message dit
        # désormais quoi FAIRE, parce que l'ancien était inexploitable :
        # l'auteur, ayant exclu tout sauf deux actifs, a conclu que ses
        # préférences étaient ignorées alors que le moteur les respectait au
        # point de refuser. On épingle donc les trois éléments qui rendent le
        # refus actionnable — le plafond, le minimum d'actifs, et le nombre
        # autorisé — plutôt qu'une tournure.
        message = " ".join(capture.exception.conflits)
        self.assertIn("per-asset limits", message)
        self.assertIn("at least", message)
        self.assertIn("you have allowed", message)

    def test_un_actif_inconnu_est_REFUSE_jamais_ignore(self):
        """Une contrainte silencieusement sans effet est pire qu'une erreur :
        l'utilisateur croit avoir exclu un actif qui reste dans ses poids."""
        c = ContraintesUtilisateur(exclus=frozenset({"DOGE-USD"}))
        with self.assertRaises(ContraintesImpossibles) as capture:
            risk_guard.enforce(dict(DEPART), risk_guard.PROFILS["modere"],
                               contraintes=c)
        self.assertTrue(any("DOGE-USD" in m for m in capture.exception.conflits))


class TestLaValidationDuCorpsDeRequete(unittest.TestCase):
    """Le corps vient du réseau : chaque valeur est suspecte."""

    def test_les_valeurs_non_finies_sont_refusees(self):
        for mauvaise in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(valeur=mauvaise):
                with self.assertRaises(ValueError):
                    ContraintesUtilisateur.depuis_dict(
                        {"poids_max": {"BTC-USD": mauvaise}})

    def test_une_part_hors_de_zero_un_est_refusee(self):
        for mauvaise in (-0.1, 1.5, 1e9):
            with self.subTest(valeur=mauvaise):
                with self.assertRaises(ValueError):
                    ContraintesUtilisateur.depuis_dict(
                        {"poids_min": {"BTC-USD": mauvaise}})

    def test_les_types_inattendus_sont_refuses(self):
        for corps in ({"exclus": "BTC-USD"}, {"poids_max": []},
                      {"poids_max": {"BTC-USD": "0.3"}},
                      {"poids_max": {"BTC-USD": True}}, "pas un objet"):
            with self.subTest(corps=corps):
                with self.assertRaises(ValueError):
                    ContraintesUtilisateur.depuis_dict(corps)

    def test_un_corps_absent_donne_des_contraintes_vides(self):
        for corps in (None, {}):
            self.assertTrue(ContraintesUtilisateur.depuis_dict(corps).est_vide())

    def test_la_forme_stockee_est_CANONIQUE(self):
        """Deux saisies équivalentes doivent produire le MÊME JSON, sinon
        comparer deux versions sauvegardées est impossible."""
        a = ContraintesUtilisateur.depuis_dict(
            {"exclus": ["SOL-USD", "BTC-USD"], "poids_max": {"XRP-USD": 0.1}})
        b = ContraintesUtilisateur.depuis_dict(
            {"exclus": ["BTC-USD", "SOL-USD"], "poids_max": {"XRP-USD": 0.1}})
        self.assertEqual(a.pour_journal(), b.pour_journal())


class TestLaProjection(unittest.TestCase):
    def test_la_somme_reste_a_un(self):
        planchers = {"A": 0.30, "B": 0.0, "C": 0.0}
        plafonds = {"A": 1.0, "B": 0.10, "C": 1.0}
        r = projeter({"A": 0.2, "B": 0.5, "C": 0.3}, planchers, plafonds)
        self.assertAlmostEqual(sum(r.values()), 1.0, places=9)
        self.assertGreaterEqual(r["A"], 0.30 - 1e-9)
        self.assertLessEqual(r["B"], 0.10 + 1e-9)

    def test_la_redistribution_garde_le_RAPPORT_du_modele(self):
        """⚠️ Redistribuer autrement qu'au prorata effacerait la conviction
        relative que Black-Litterman vient d'exprimer : le résultat ne serait
        plus une allocation du modèle sous contrainte, mais une moyenne.

        L'assertion porte sur le RAPPORT, pas sur l'ordre : une répartition
        au prorata des MARGES conserve l'ordre (B reste devant C) tout en
        écrasant l'écart — 3,00 devient 1,82. Ma première version comparait
        l'ordre et laissait donc survivre la mutation ; mesuré."""
        depart = {"A": 0.6, "B": 0.3, "C": 0.1}
        r = projeter(depart, {"A": 0.0, "B": 0.0, "C": 0.0},
                     {"A": 0.40, "B": 1.0, "C": 1.0})
        self.assertAlmostEqual(r["B"] / r["C"], depart["B"] / depart["C"],
                               places=9)
        self.assertAlmostEqual(r["A"], 0.40, places=9)
        self.assertAlmostEqual(sum(r.values()), 1.0, places=9)

    def test_une_allocation_deja_conforme_ne_bouge_pas(self):
        depart = {"A": 0.5, "B": 0.3, "C": 0.2}
        r = projeter(depart, {k: 0.0 for k in depart}, {k: 1.0 for k in depart})
        for t in depart:
            self.assertAlmostEqual(r[t], depart[t], places=9)


if __name__ == "__main__":
    unittest.main()
