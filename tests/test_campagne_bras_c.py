"""Le chemin « la campagne se termine » → « le relecteur voit le résultat ».

**Ce fichier existe à cause d'une panne réelle, et parfaitement silencieuse.**
`agents_campaign_progress.json` a longtemps été exclu par `.gitignore`, pour
qu'une collecte à moitié faite ne parte pas dans le dépôt. Un tel ignore ne se
lève pas tout seul quand la collecte se termine : un `git add -A` passe dessus
**sans rien dire**, le commit part sans lui, et plusieurs jours de quota Groq
restent sur une seule machine. C'est exactement ce qui s'est produit — le
relecteur du projet a constaté que GitHub ne montrait toujours pas les
résultats multi-agents alors que la collecte avait tourné.

La campagne est complète et versionnée depuis, mais le garde reste : il vaut
pour toute machine qui recollecterait, et pour le jour où quelqu'un
réintroduirait l'exclusion « le temps d'une reprise ».

Aucune erreur, aucun test rouge, aucun message. Le pire mode de défaillance
du projet, et il ne se répare pas en écrivant « penser à faire git add -f »
dans un README que personne ne relit au bon moment.

Les tests ci-dessous rendent la panne bruyante :

  1. tant que la campagne est absente, ils ne disent rien (état normal d'un
     clone frais, et de ce conteneur) ;
  2. dès qu'elle est complète sur le disque mais hors du dépôt, ils
     ÉCHOUENT en donnant la commande exacte.

Aucun réseau, aucun appel de modèle. Et **aucun test ne fabrique de fichier
de campagne à la racine** : inventer `agents_campaign_progress.json`, même
une seconde, reviendrait à créer le jeu de données central du projet, qu'un
commit malheureux figerait ensuite.
"""

import json
import os
import subprocess
import tempfile
import unittest

from backend import collect_agents_campaign as collecte

PROJET = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAMPAGNE = os.path.join(PROJET, "agents_campaign_progress.json")


def _suivi_par_git(nom: str) -> bool:
    resultat = subprocess.run(
        ["git", "ls-files", "--error-unmatch", nom],
        cwd=PROJET, capture_output=True, timeout=10,
    )
    return resultat.returncode == 0


class TestLaCampagneNePeutPlusEtreOubliee(unittest.TestCase):
    """LE test de ce fichier."""

    def test_une_campagne_complete_doit_etre_dans_le_depot(self):
        """Si la campagne est complète sur le disque, elle doit être versionnée.

        Ce test ne dit rien tant que le fichier n'existe pas — c'est l'état
        d'un clone frais. Il ne se déclenche que dans la situation exacte qui
        a coûté cher : la collecte est finie, le résultat est là, et personne
        ne le voit.
        """
        if not os.path.exists(CAMPAGNE):
            self.skipTest("Aucune campagne sur cette machine : rien à vérifier.")

        with open(CAMPAGNE, encoding="utf-8") as f:
            periodes = json.load(f)
        attendues = len(collecte.charger_grille())

        if len(periodes) < attendues:
            self.skipTest(
                f"Campagne incomplète ({len(periodes)}/{attendues}) : elle a "
                "raison de rester hors du dépôt."
            )

        self.assertTrue(
            _suivi_par_git(os.path.basename(CAMPAGNE)),
            f"\n\nLa campagne du bras C est COMPLÈTE ({len(periodes)}/"
            f"{attendues} périodes) mais elle n'est PAS dans le dépôt.\n"
            "Si `.gitignore` l'exclut, `git add -A` passera dessus sans rien "
            "dire et le résultat ne quittera jamais cette machine.\n\n"
            "    git add -f agents_campaign_progress.json\n\n"
            "Puis relancer `python3 -m backend.ablation_agents` et commiter les deux.",
        )

    def test_lablation_doit_suivre_une_campagne_complete(self):
        """Une campagne complète et un rapport d'ablation à un seul bras ne
        peuvent pas coexister : le rapport est périmé.

        Sans ce contrôle, on pousse la campagne ET un `ablation_agents.json`
        qui n'en tient pas compte — le relecteur ouvre le fichier, y trouve le
        seul bras B, et conclut que la collecte n'a rien donné.
        """
        if not os.path.exists(CAMPAGNE):
            self.skipTest("Aucune campagne sur cette machine.")
        with open(CAMPAGNE, encoding="utf-8") as f:
            periodes = json.load(f)
        if len(periodes) < len(collecte.charger_grille()):
            self.skipTest("Campagne incomplète.")

        with open(os.path.join(PROJET, "ablation_agents.json"), encoding="utf-8") as f:
            rapport = json.load(f)
        self.assertGreater(
            len(rapport.get("bras_disponibles", [])), 1,
            "\n\nLa campagne du bras C est complète mais ablation_agents.json "
            "ne contient qu'un seul bras : il date d'avant la collecte.\n\n"
            "    python3 -m backend.ablation_agents\n",
        )


    def test_le_rapport_ne_peut_pas_annoncer_un_bras_C_qui_nexiste_pas(self):
        """La réciproque du test précédent, et elle protège contre un
        accident RÉEL, constaté le 2026-08-06.

        **Ce qui s'est passé** : une répétition à blanc du lendemain a
        fabriqué une campagne complète en dossier temporaire, redirigé
        `ablation.CAMPAGNE_C` (qui marche — la constante est lue dans le
        corps de la fonction), redirigé `ablation.OUTPUT_FILE` (qui NE
        marche PAS — `enregistrer(rapport, chemin=OUTPUT_FILE)` fixe son
        défaut à la DÉFINITION du module, pas à l'appel), et écrit un
        rapport à neuf bras FABRIQUÉS par-dessus le vrai. Le garde-fou
        `RapportAppauvri` n'a rien dit : il refuse d'écrire MOINS de bras,
        jamais plus.

        Le fichier n'était pas commité, donc `git checkout` a tout rendu.
        Mais le geste du lendemain est `git add -f ablation_agents.json` :
        au même endroit dans la séquence, l'écrasement partait dans le dépôt
        et le rapport aurait cité des chiffres inventés.

        L'invariant est simple et sans échappatoire : on ne peut pas publier
        un bras C sans publier la campagne qui le produit.
        """
        chemin = os.path.join(PROJET, "ablation_agents.json")
        if not os.path.exists(chemin):
            self.skipTest("Aucun rapport d'ablation.")
        with open(chemin, encoding="utf-8") as f:
            rapport = json.load(f)
        bras_c = [b for b in rapport.get("bras_disponibles", [])
                  if b.startswith(("C_", "D_"))]
        if not bras_c:
            return  # état normal tant que la campagne n'est pas finie

        self.assertTrue(
            os.path.exists(CAMPAGNE),
            f"\n\nablation_agents.json annonce {bras_c} alors qu'aucune "
            "campagne du bras C n'existe sur cette machine.\n"
            "Ces bras ne peuvent pas avoir été calculés : le rapport a été "
            "écrasé par un rejeu sur données fabriquées.\n\n"
            "    git checkout -- ablation_agents.json\n")
        self.assertTrue(
            _suivi_par_git(os.path.basename(CAMPAGNE)),
            f"\n\nablation_agents.json publie {bras_c}, mais la campagne qui "
            "les produit n'est PAS dans le dépôt : le rapport serait "
            "invérifiable par quiconque le lit.\n\n"
            "    git add -f agents_campaign_progress.json\n")


class TestLeStatutDitLaVerite(unittest.TestCase):
    """`--statut` est la commande qu'on tape en revenant à son terminal après
    plusieurs jours. Elle doit répondre juste dans les trois cas."""

    def setUp(self):
        self.grille = collecte.charger_grille()

    def _campagne_temporaire(self, n_periodes: int) -> str:
        """Un fichier de campagne HORS du dépôt, avec `n` périodes.

        En zone temporaire, jamais à la racine : le format est réel, le
        contenu ne l'est pas, et il ne doit exister aucun chemin par lequel il
        pourrait se retrouver versionné.
        """
        dossier = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(dossier, ignore_errors=True))
        chemin = os.path.join(dossier, "agents_campaign_progress.json")
        with open(chemin, "w", encoding="utf-8") as f:
            json.dump(
                [{"rebalance_date": g["rebalance_date"]}
                 for g in self.grille[:n_periodes]],
                f,
            )
        return chemin

    def test_une_campagne_absente_nest_pas_annoncee_complete(self):
        etat = collecte.statut(os.path.join(tempfile.mkdtemp(), "absent.json"))
        self.assertEqual(etat["periodes"], 0)
        self.assertFalse(etat["complete"])

    def test_une_campagne_partielle_est_annoncee_partielle(self):
        etat = collecte.statut(self._campagne_temporaire(12))
        self.assertEqual(etat["periodes"], 12)
        self.assertFalse(etat["complete"])
        self.assertEqual(etat["attendues"], len(self.grille))

    def test_une_campagne_complete_hors_depot_est_signalee(self):
        """Le cas qui a coûté cher, vérifié explicitement."""
        etat = collecte.statut(self._campagne_temporaire(len(self.grille)))
        self.assertTrue(etat["complete"])
        self.assertIs(
            etat["suivi_par_git"], False,
            "Un fichier en zone temporaire ne peut pas être suivi par git : "
            "si ce test passe à True, la détection est cassée.",
        )

    def test_le_nombre_de_periodes_attendues_vient_de_la_grille_du_bras_a(self):
        """La grille n'est PAS régénérée : elle est reprise du bras A.

        Une grille différente rendrait les deux bras incomparables, et l'écart
        mesuré parlerait du calendrier au lieu de l'architecture.
        """
        from backend.refresh_backtest_results import N_PERIODS_PLANNED

        with open(os.path.join(PROJET, "backtest_progress.json"), encoding="utf-8") as f:
            bras_a = json.load(f)
        self.assertEqual(len(self.grille), len(bras_a))
        self.assertEqual(
            sorted(g["rebalance_date"] for g in self.grille),
            sorted(p["rebalance_date"] for p in bras_a),
        )
        self.assertEqual(len(self.grille), N_PERIODS_PLANNED)


class TestLaCollecteAnnonceLaSuite(unittest.TestCase):
    """Le message de fin doit donner les COMMANDES, pas des intentions.

    On lit ce que l'utilisateur voit à l'écran, pas le texte source : le
    script compose ses commandes par f-string, donc chercher la chaîne finale
    dans le fichier échouerait alors même que le message est correct.
    """

    @classmethod
    def setUpClass(cls):
        import contextlib
        import io

        tampon = io.StringIO()
        with contextlib.redirect_stdout(tampon):
            # Un chemin hors du dépôt : `_est_suivi_par_git` répond False, ce
            # qui est précisément le cas où l'avertissement doit apparaître.
            collecte._annoncer_la_suite(
                os.path.join(tempfile.gettempdir(), "agents_campaign_progress.json"))
        cls.affiche = tampon.getvalue()

    def test_il_donne_la_commande_qui_force_lajout(self):
        self.assertIn("git add -f agents_campaign_progress.json", self.affiche)

    def test_il_previent_que_git_add_A_ne_suffit_pas(self):
        """La phrase qui manquait, et qui a coûté la visibilité du résultat."""
        self.assertIn("IGNORÉ PAR GIT", self.affiche)
        self.assertIn("git add -A", self.affiche)

    def test_il_dit_que_lablation_tourne_hors_ligne(self):
        """Sinon on croit devoir retrouver ses clés d'API des mois après."""
        self.assertIn("SANS RÉSEAU", self.affiche)

    def test_il_enchaine_sur_lablation_et_les_tests(self):
        self.assertIn("python3 -m backend.ablation_agents", self.affiche)
        self.assertIn("unittest discover", self.affiche)


if __name__ == "__main__":
    unittest.main()
