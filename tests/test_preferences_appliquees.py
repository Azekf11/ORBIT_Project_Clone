"""Les préférences CHANGENT le portefeuille — et le refus est exploitable.

## D'où vient ce fichier

Signalé par l'auteur : *« malgré qu'on sauvegarde des préférences, l'IA ne les
considère pas ; j'ai essayé de tout enlever sauf ETH et SOL et il continue à
donner le même portefeuille »*.

**Le moteur les respectait.** Mesuré sur la production le 2026-08-13 :

| Demande | Résultat |
|---|---|
| aucune contrainte, profil modéré | BTC 45 % · XRP 25 % · USDT 30 % |
| exclure BTC/XRP/USDT, profil **offensif** | **ETH 50 % · SOL 50 %** |
| exclure BTC/XRP, profil modéré | ETH 35 % · SOL 35 % · USDT 30 % |
| exclure BTC/XRP/USDT, profil **modéré** | **409 — refus** |

Le refus est ARITHMÉTIQUE : le profil modéré plafonne chaque actif à 45 %,
donc deux actifs plafonnent à 90 % et ne peuvent pas remplir le portefeuille.
Le produit avait raison de refuser — mais il disait « ces préférences ne
peuvent pas être satisfaites », sans dire laquelle retirer. L'utilisateur en a
conclu que ses préférences étaient ignorées.

Ces tests épinglent les deux moitiés : **les bornes mordent**, et **le refus
dit quoi faire**.

Aucun réseau : on interroge `enforce`, pas la route.
"""

import unittest

from backend import risk_guard
from backend.contraintes import ContraintesImpossibles, ContraintesUtilisateur

# Une sortie d'optimiseur réaliste : concentrée, ETH et SOL à zéro — le cas
# exact où l'utilisateur croit que rien ne se passe.
SORTIE_OPTIMISEUR = {
    "BTC-USD": 0.45, "ETH-USD": 0.0, "SOL-USD": 0.0,
    "XRP-USD": 0.25, "USDT-USD": 0.30,
}


class TestLesPreferencesMordentVraiment(unittest.TestCase):
    """La réponse directe à « il donne toujours le même portefeuille »."""

    def test_exclure_un_actif_le_met_a_ZERO_et_deplace_le_reste(self):
        avant = risk_guard.enforce(dict(SORTIE_OPTIMISEUR),
                                   risk_guard.PROFILS["modere"])["poids_apres"]
        apres = risk_guard.enforce(
            dict(SORTIE_OPTIMISEUR), risk_guard.PROFILS["modere"],
            contraintes=ContraintesUtilisateur(exclus=frozenset({"BTC-USD"})),
        )["poids_apres"]
        self.assertAlmostEqual(apres["BTC-USD"], 0.0, places=9)
        self.assertGreater(avant["BTC-USD"], 0.1,
                           "Sans BTC au départ, ce test ne mesure rien.")
        # Et le portefeuille N'EST PAS le même : c'est le point.
        self.assertFalse(
            all(abs(avant[t] - apres[t]) < 1e-9 for t in avant),
            "Le portefeuille est identique avec et sans exclusion.")
        self.assertAlmostEqual(sum(apres.values()), 1.0, places=9)

    def test_ne_garder_quETH_et_SOL_les_fait_REELLEMENT_apparaitre(self):
        """Le cas de l'auteur, sur un profil qui peut le satisfaire.

        ⚠️ ETH et SOL sortent de l'optimiseur à ZÉRO. Les faire apparaître
        n'est donc pas un ajustement cosmétique : c'est la preuve que les
        bornes de l'utilisateur sont appliquées APRÈS, et qu'elles décident.
        """
        apres = risk_guard.enforce(
            dict(SORTIE_OPTIMISEUR), risk_guard.PROFILS["offensif"],
            contraintes=ContraintesUtilisateur(
                exclus=frozenset({"BTC-USD", "XRP-USD", "USDT-USD"})),
        )["poids_apres"]
        for exclu in ("BTC-USD", "XRP-USD", "USDT-USD"):
            self.assertAlmostEqual(apres[exclu], 0.0, places=9)
        self.assertGreater(apres["ETH-USD"], 0.0)
        self.assertGreater(apres["SOL-USD"], 0.0)
        self.assertAlmostEqual(apres["ETH-USD"] + apres["SOL-USD"], 1.0, places=9)

    def test_deux_jeux_de_preferences_DIFFERENTS_donnent_deux_portefeuilles(self):
        """Sinon « ça ne prend rien en compte » serait vrai."""
        a = risk_guard.enforce(
            dict(SORTIE_OPTIMISEUR), risk_guard.PROFILS["modere"],
            contraintes=ContraintesUtilisateur(exclus=frozenset({"BTC-USD"})),
        )["poids_apres"]
        b = risk_guard.enforce(
            dict(SORTIE_OPTIMISEUR), risk_guard.PROFILS["modere"],
            contraintes=ContraintesUtilisateur(exclus=frozenset({"XRP-USD"})),
        )["poids_apres"]
        self.assertFalse(all(abs(a[t] - b[t]) < 1e-9 for t in a))

    def test_un_plafond_utilisateur_plus_STRICT_est_appliqué(self):
        apres = risk_guard.enforce(
            dict(SORTIE_OPTIMISEUR), risk_guard.PROFILS["modere"],
            contraintes=ContraintesUtilisateur(poids_max={"BTC-USD": 0.10}),
        )["poids_apres"]
        self.assertLessEqual(apres["BTC-USD"], 0.10 + 1e-9)


class TestLeRefusDitQUOI_FAIRE(unittest.TestCase):
    """⚠️ La moitié qui manquait, et c'est elle qui a produit le malentendu.

    Un refus exact mais inexploitable se lit « le produit ignore ce que je lui
    demande ». Le message doit nommer la cause ET le geste qui la lève.
    """

    def _conflits(self, exclus, profil="modere"):
        with self.assertRaises(ContraintesImpossibles) as capture:
            risk_guard.enforce(
                dict(SORTIE_OPTIMISEUR), risk_guard.PROFILS[profil],
                contraintes=ContraintesUtilisateur(exclus=frozenset(exclus)))
        return " ".join(capture.exception.conflits)

    def test_le_message_nomme_le_minimum_et_le_compte(self):
        message = self._conflits({"BTC-USD", "XRP-USD", "USDT-USD"})
        self.assertIn("at least 3", message)   # le minimum d'actifs
        self.assertIn("you have allowed 2", message)  # ce qu'il a demandé

    def test_le_message_propose_les_DEUX_issues(self):
        """Ajouter un actif, ou changer de profil. Un refus sans issue est une
        impasse, et l'utilisateur conclut au dysfonctionnement.

        ⚠️ Chercher le mot « profile » ne suffit PAS : la phrase le contient
        déjà avant sa fin, et une mutation qui tronquait le remède a survécu.
        On exige les DEUX issues nommées jusqu'au bout."""
        message = self._conflits({"BTC-USD", "XRP-USD", "USDT-USD"}).lower()
        self.assertIn("allow 1 more asset", message)
        self.assertIn("pick a profile with higher per-asset limits", message)

    def test_le_minimum_annonce_est_ARITHMETIQUEMENT_juste(self):
        """Vérifié À LA MAIN contre les plafonds réels des trois profils.

        ⚠️ Le calcul n'est PAS `ceil(1 / plafond_max)` : les plafonds ne sont
        pas homogènes. Le refuge a le sien, et il est PLUS HAUT que celui des
        actifs risqués sur le profil prudent (50 % contre 35 %) — la formule
        naïve annonçait donc « 2 actifs suffisent » là où il en faut 3. Le
        message serait resté plausible tout en étant faux ; c'est ce test qui
        l'a trouvé.

        Le minimum exact est le plus petit k tel que la somme des k plus
        grands plafonds atteigne 1 :

          prudent  : 0,50 + 0,35 = 0,85 < 1 ; + 0,35 = 1,20 → **3**
          modéré   : 0,45 + 0,45 = 0,90 < 1 ; + 0,45 = 1,35 → **3**
          offensif : 0,60 + 0,60 = 1,20 ≥ 1                 → **2**
        """
        attendus = {"prudent": 3, "modere": 3, "offensif": 2}
        for nom, attendu in attendus.items():
            plafonds = risk_guard._plafonds_par_actif(SORTIE_OPTIMISEUR,
                                                      risk_guard.PROFILS[nom])
            tries = sorted(plafonds.values(), reverse=True)
            cumul, k = 0.0, 0
            for borne in tries:
                if cumul >= 1.0 - 1e-9:
                    break
                cumul += borne
                k += 1
            with self.subTest(profil=nom):
                self.assertEqual(k, attendu,
                                 f"Les plafonds de « {nom} » ont changé.")
                # Et le MESSAGE annonce ce nombre-là.
                a_exclure = set(list(SORTIE_OPTIMISEUR)[: 5 - attendu + 1])
                self.assertIn(f"at least {attendu}",
                              self._conflits(a_exclure, profil=nom))

    def test_un_profil_PLUS_PERMISSIF_accepte_la_meme_demande(self):
        """La preuve que le refus n'est pas un caprice : la même demande passe
        sous « offensif », dont le plafond de 60 % autorise deux actifs."""
        risk_guard.enforce(
            dict(SORTIE_OPTIMISEUR), risk_guard.PROFILS["offensif"],
            contraintes=ContraintesUtilisateur(
                exclus=frozenset({"BTC-USD", "XRP-USD", "USDT-USD"})))


class TestLaRouteTRANSPORTE_les_conflits(unittest.TestCase):
    """Les quatre clients ne lisent que `error` : les conflits doivent y être.

    ⚠️ Ils étaient rendus dans un champ `conflits` que AUCUN client ne lisait.
    L'utilisateur voyait donc « ces préférences ne peuvent pas être
    satisfaites » et rien de plus.
    """

    def test_le_409_porte_les_conflits_DANS_error(self):
        from backend import chemins

        with open(chemins.chemin("backend", "service", "routes", "produit.py"),
                  encoding="utf-8") as f:
            source = f.read()
        bloc = source.split("except ContraintesImpossibles")[1].split("except")[0]
        self.assertIn('" ".join(exc.conflits)', bloc)
        # Le champ structuré reste, pour qui voudra les présenter un par un.
        self.assertIn('"conflits": exc.conflits', bloc)


if __name__ == "__main__":
    unittest.main()
