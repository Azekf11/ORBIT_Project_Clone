"""Le Risk Guard — la dernière barrière, donc celle qui doit être incassable.

Ce module a une particularité : il MODIFIE une allocation. Un bug ici ne
produit pas une erreur visible, il produit un portefeuille légèrement faux
qui a l'air normal. Les tests visent donc d'abord les propriétés
structurelles — somme des poids, idempotence, respect des bornes — plutôt
que des valeurs particulières.

La propriété la plus importante testée ici est l'**idempotence** : corriger
une allocation déjà corrigée ne doit plus rien changer. C'est la définition
d'une projection sur l'ensemble admissible, et c'est ce qui garantit que le
garde-fou converge au lieu d'osciller.
"""

import unittest

import numpy as np
import pandas as pd

from backend import risk
from backend import risk_guard as rg

TICKERS = ["BTC-USD", "ETH-USD", "SOL-USD", "USDT-USD"]


def _marche(n=500, graine=7):
    rng = np.random.default_rng(graine)
    rb = rng.normal(0.001, 0.030, n)
    series = {
        "BTC-USD": rb,
        "ETH-USD": 1.3 * rb + rng.normal(0, 0.018, n),
        "SOL-USD": 1.8 * rb + rng.normal(0, 0.030, n),
        "USDT-USD": rng.normal(0, 0.0003, n),
    }
    index = pd.date_range("2025-01-01", periods=n + 1, freq="D")
    return pd.DataFrame(
        {t: 100 * np.cumprod(np.concatenate([[1.0], 1 + r])) for t, r in series.items()},
        index=index,
    )


# Allocation typique d'un optimiseur aux vues tranchées : tout sur un actif.
CONCENTREE = {"BTC-USD": 0.83, "ETH-USD": 0.05, "SOL-USD": 0.02, "USDT-USD": 0.10}


class TestProprietesStructurelles(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.prix = _marche()

    def test_les_poids_somment_toujours_a_un(self):
        """Une correction qui perd de la masse produirait un portefeuille
        partiellement non investi, sans que rien ne le signale."""
        for nom, limites in rg.PROFILS.items():
            for depart in (CONCENTREE, {"BTC-USD": 1.0}, {"USDT-USD": 1.0},
                           {t: 0.25 for t in TICKERS}):
                r = rg.enforce(depart, limites, prices=self.prix)
                self.assertAlmostEqual(
                    sum(r["poids_apres"].values()), 1.0, places=9,
                    msg=f"profil {nom}, départ {depart}",
                )

    def test_aucun_poids_negatif(self):
        for limites in rg.PROFILS.values():
            r = rg.enforce(CONCENTREE, limites, prices=self.prix)
            for t, w in r["poids_apres"].items():
                self.assertGreaterEqual(w, -rg.EPSILON, t)

    def test_la_correction_est_idempotente(self):
        """Corriger deux fois donne le même résultat que corriger une fois.

        C'est la définition d'une projection : le second passage part déjà de
        l'ensemble admissible et ne doit rien avoir à faire. Sans cette
        propriété, appliquer le garde-fou à deux endroits du pipeline
        donnerait deux portefeuilles différents.
        """
        for nom, limites in rg.PROFILS.items():
            une = rg.enforce(CONCENTREE, limites, prices=self.prix)["poids_apres"]
            deux = rg.enforce(une, limites, prices=self.prix)["poids_apres"]
            for t in une:
                self.assertAlmostEqual(deux[t], une[t], places=6, msg=f"{nom} / {t}")

    def test_une_allocation_deja_conforme_nest_pas_touchee(self):
        limites = rg.PROFILS["modere"]
        conforme = {"BTC-USD": 0.35, "ETH-USD": 0.25, "SOL-USD": 0.20, "USDT-USD": 0.20}
        self.assertTrue(rg.evaluate(conforme, limites).conforme)

        r = rg.enforce(conforme, limites, prices=self.prix)
        self.assertFalse(r["modifie"])
        self.assertEqual(r["journal"], [])

    def test_le_classement_relatif_des_lignes_non_plafonnees_est_preserve(self):
        """Le garde-fou borne une conviction, il ne réécrit pas le classement.

        Si l'optimiseur préfère ETH à SOL, aucune correction de risque ne doit
        inverser cet ordre — sinon le garde-fou ferait de l'allocation, ce qui
        n'est pas son rôle.
        """
        r = rg.enforce(CONCENTREE, rg.PROFILS["modere"], prices=self.prix)
        apres = r["poids_apres"]
        self.assertGreater(apres["ETH-USD"], apres["SOL-USD"])

    def test_le_journal_est_rempli_des_que_les_poids_changent(self):
        """Un poids modifié sans trace serait indistinguable d'un poids du modèle."""
        for limites in rg.PROFILS.values():
            r = rg.enforce(CONCENTREE, limites, prices=self.prix)
            if r["modifie"]:
                self.assertTrue(r["journal"], f"profil {limites.nom} : correction non tracée")
                for entree in r["journal"]:
                    self.assertTrue(entree.get("raison"), "entrée de journal sans raison")


class TestRespectDesBornes(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.prix = _marche()

    def test_le_plafond_par_actif_risque_est_tenu(self):
        for limites in rg.PROFILS.values():
            apres = rg.enforce(CONCENTREE, limites, prices=self.prix)["poids_apres"]
            for t, w in apres.items():
                if t not in risk.STABLECOINS:
                    self.assertLessEqual(
                        w, limites.poids_max_par_actif + 1e-6,
                        f"{t} dépasse le plafond du profil {limites.nom}",
                    )

    def test_le_plafond_du_refuge_est_tenu(self):
        for limites in rg.PROFILS.values():
            apres = rg.enforce(CONCENTREE, limites, prices=self.prix)["poids_apres"]
            part = sum(w for t, w in apres.items() if t in risk.STABLECOINS)
            self.assertLessEqual(part, limites.part_stablecoin_max + 1e-6, limites.nom)

    def test_la_reserve_minimale_est_constituee(self):
        limites = rg.PROFILS["prudent"]
        sans_refuge = {"BTC-USD": 0.5, "ETH-USD": 0.3, "SOL-USD": 0.2, "USDT-USD": 0.0}
        apres = rg.enforce(sans_refuge, limites, prices=self.prix)["poids_apres"]
        self.assertGreaterEqual(apres["USDT-USD"], limites.part_stablecoin_min - 1e-6)

    def test_le_plafond_par_actif_ne_sapplique_pas_au_refuge(self):
        """Sinon un profil prudent ne pourrait pas être prudent.

        Le profil prudent plafonne les actifs risqués à 35 % mais autorise
        50 % de refuge : confondre les deux bornes rendrait la contrainte de
        volatilité inatteignable.
        """
        limites = rg.PROFILS["prudent"]
        self.assertLess(limites.poids_max_par_actif, limites.part_stablecoin_max)
        verdict = rg.evaluate(
            {"BTC-USD": 0.30, "ETH-USD": 0.15, "SOL-USD": 0.10, "USDT-USD": 0.45},
            limites,
        )
        contraintes = {v.contrainte for v in verdict.violations}
        self.assertNotIn("poids_max_par_actif", contraintes)

    def test_les_trois_profils_ordonnent_bien_le_risque(self):
        """prudent ≤ modéré ≤ offensif en exposition risquée, sans exception."""
        expositions = {}
        for nom in ("prudent", "modere", "offensif"):
            apres = rg.enforce(CONCENTREE, rg.PROFILS[nom], prices=self.prix)["poids_apres"]
            expositions[nom] = sum(w for t, w in apres.items() if t not in risk.STABLECOINS)
        self.assertLess(expositions["prudent"], expositions["modere"])
        self.assertLess(expositions["modere"], expositions["offensif"])

    def test_tout_sur_un_actif_est_bien_ramene_sous_le_plafond(self):
        """Régression : le cas « je mets tout sur BTC » passait au travers.

        Le remplissage redistribue au prorata des lignes encore sous leur
        plafond. Quand elles sont TOUTES à zéro — exactement ce qu'écrit un
        utilisateur qui concentre tout sur un actif — la proportion est
        indéfinie, l'excédent n'avait nulle part où aller, et le plafond
        devenait silencieusement sans effet.
        """
        for nom, limites in rg.PROFILS.items():
            depart = {t: (1.0 if t == "BTC-USD" else 0.0) for t in TICKERS}
            apres = rg.enforce(depart, limites, prices=self.prix)["poids_apres"]
            self.assertLessEqual(
                apres["BTC-USD"], limites.poids_max_par_actif + 1e-6,
                f"profil {nom} : BTC reste à {apres['BTC-USD']:.1%}",
            )
            self.assertAlmostEqual(sum(apres.values()), 1.0, places=9)

    def test_les_trois_profils_produisent_une_allocation_conforme(self):
        """Un profil dont les bornes sont mutuellement infaisables serait un
        piège : le garde-fou signalerait une violation à chaque exécution."""
        for nom, limites in rg.PROFILS.items():
            r = rg.enforce(CONCENTREE, limites, prices=self.prix)
            self.assertTrue(
                r["verdict"]["conforme"],
                f"Profil {nom} non satisfiable : "
                f"{[v['message'] for v in r['verdict']['violations']]}",
            )


class TestConstatSansCorrection(unittest.TestCase):

    def test_evaluate_ne_modifie_rien(self):
        depart = dict(CONCENTREE)
        rg.evaluate(depart, rg.PROFILS["prudent"])
        self.assertEqual(depart, CONCENTREE)

    def test_sans_prix_on_ne_pretend_pas_avoir_verifie_le_marche(self):
        """Vérifier ce qu'on peut, mais ne jamais laisser croire qu'on a tout
        vérifié : un rapport silencieux sur la volatilité serait lu comme un
        feu vert."""
        verdict = rg.evaluate(CONCENTREE, rg.PROFILS["prudent"])
        self.assertFalse(verdict.mesures["contraintes_de_marche_verifiees"])
        contraintes = {v.contrainte for v in verdict.violations}
        self.assertNotIn("volatilite_annualisee_max", contraintes)

    def test_une_concentration_extreme_est_detectee(self):
        verdict = rg.evaluate({"BTC-USD": 1.0}, rg.PROFILS["modere"])
        self.assertFalse(verdict.conforme)
        contraintes = {v.contrainte for v in verdict.violations}
        self.assertIn("poids_max_par_actif", contraintes)
        self.assertIn("nombre_effectif_actifs_min", contraintes)

    def test_chaque_violation_porte_un_message_lisible(self):
        verdict = rg.evaluate({"BTC-USD": 1.0}, rg.PROFILS["prudent"])
        for v in verdict.violations:
            self.assertTrue(v.message)
            # Un message doit donner le chiffre du dépassement, pas seulement
            # dire « trop concentré » — sinon il n'aide pas à décider.
            self.assertTrue(
                any(c.isdigit() for c in v.message),
                f"message sans chiffre : {v.message!r}",
            )


class TestContraintesIncompatibles(unittest.TestCase):
    """Le cas qui compte : quand aucune allocation ne satisfait le profil."""

    def test_une_contrainte_impossible_est_declaree_pas_masquee(self):
        prix = _marche()
        # Volatilité maximale absurde (1 %) : aucun portefeuille crypto ne
        # peut l'atteindre, même intégralement en refuge.
        limites = rg.RiskLimits(
            nom="impossible",
            volatilite_annualisee_max=0.01,
            part_stablecoin_max=0.30,
        )
        r = rg.enforce(CONCENTREE, limites, prices=prix)

        self.assertIsNotNone(
            r["contrainte_non_resoluble"],
            "Le garde-fou doit déclarer qu'il n'a pas pu satisfaire le profil.",
        )
        self.assertIn("volatilite_annualisee_max", r["contrainte_non_resoluble"]["contraintes"])
        # Et il doit avoir quand même appliqué ce qu'il pouvait.
        part = sum(w for t, w in r["poids_apres"].items() if t in risk.STABLECOINS)
        self.assertAlmostEqual(part, limites.part_stablecoin_max, places=4)

    def test_un_profil_contradictoire_est_refuse_a_la_construction(self):
        with self.assertRaises(ValueError):
            rg.RiskLimits(part_stablecoin_min=0.6, part_stablecoin_max=0.3)
        with self.assertRaises(ValueError):
            rg.RiskLimits(poids_max_par_actif=0.0)


if __name__ == "__main__":
    unittest.main()
