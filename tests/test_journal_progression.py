"""Le journal qui rend l'animation des agents VRAIE plutôt que décorative.

Une interface qui montrerait des personnages s'agiter sans lire cet état
serait une illusion — jolie, et parfaitement mensongère sur ce que le système
fait réellement. Chaque pastille affichée doit correspondre à un agent
réellement démarré.

Trois propriétés sont épinglées ici, et la deuxième compte plus que les deux
autres :

  1. l'état déclaré d'avance contient TOUS les agents, dès la première image ;
  2. **une panne d'écriture ne fait jamais tomber l'exécution** — rapporter la
     progression est un confort, produire les vues coûte du quota et plusieurs
     minutes ;
  3. une chaîne interrompue ne laisse personne « en cours », sinon l'interface
     ment sur un état qui n'existe plus.

Aucun accès réseau, aucun appel de modèle, aucune horloge réelle : les
horodatages sont injectés.
"""

import json
import os
import tempfile
import unittest
from unittest import mock

from backend.agents import progress

DISTRIBUTION = [
    {"nom": "collecte", "role": "donnees", "libelle": "Collecte"},
    {"nom": "macro", "role": "macro", "libelle": "Macro"},
    {"nom": "BTC-USD", "role": "specialiste", "libelle": "BTC"},
    {"nom": "mere", "role": "arbitre", "libelle": "Arbitre"},
]


class _JournalTemporaire(unittest.TestCase):
    """Chaque test écrit dans son propre dossier, jamais dans le dépôt."""

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.chemin = os.path.join(self.dossier.name, "progression.json")
        self.addCleanup(self.dossier.cleanup)
        self.addCleanup(progress.desactiver)

    def demarrer(self, t=1000.0):
        progress.activer(mode="live", agents=DISTRIBUTION,
                         chemin=self.chemin, horodatage=t)

    def lu(self):
        with open(self.chemin, encoding="utf-8") as f:
            return json.load(f)


class TestLetatEstDeclareAvantDeCommencer(_JournalTemporaire):
    """Faire apparaître les personnages au fur et à mesure empêcherait de voir
    QUI MANQUE — or c'est exactement ce qu'on veut savoir quand une chaîne se
    dégrade."""

    def test_tous_les_agents_existent_des_la_premiere_image(self):
        self.demarrer()
        etat = self.lu()
        self.assertEqual([a["nom"] for a in etat["agents"]],
                         [a["nom"] for a in DISTRIBUTION])
        self.assertTrue(all(a["etat"] == progress.EN_ATTENTE for a in etat["agents"]))
        self.assertEqual(etat["etat"], progress.COURSE_EN_COURS)

    def test_le_fichier_existe_avant_le_premier_agent(self):
        """Sans ça, l'interface affiche un écran vide pendant la collecte des
        prix — la partie la plus lente et la moins bavarde."""
        self.demarrer()
        self.assertTrue(os.path.exists(self.chemin))

    def test_le_role_survit_pour_que_linterface_choisisse_le_personnage(self):
        self.demarrer()
        roles = {a["nom"]: a["role"] for a in self.lu()["agents"]}
        self.assertEqual(roles["BTC-USD"], "specialiste")
        self.assertEqual(roles["mere"], "arbitre")


class TestLeCycleDeVieDunAgent(_JournalTemporaire):
    def test_debut_puis_fin_avec_ce_quil_a_produit(self):
        self.demarrer()
        progress.debut("BTC-USD", horodatage=1001.0)
        self.assertEqual(self._agent("BTC-USD")["etat"], progress.EN_COURS)

        progress.fin("BTC-USD", echantillons=3, vue_pct=3.8,
                     dispersion_pct=0.58, detail="haussier", horodatage=1042.0)
        agent = self._agent("BTC-USD")
        self.assertEqual(agent["etat"], progress.TERMINE)
        self.assertEqual(agent["echantillons"], 3)
        self.assertAlmostEqual(agent["vue_pct"], 3.8)
        self.assertAlmostEqual(agent["dispersion_pct"], 0.58)
        self.assertEqual(agent["debut"], 1001.0)
        self.assertEqual(agent["fin"], 1042.0)

    def test_un_echec_retient_pourquoi(self):
        """« Échec » sans raison oblige à rouvrir les journaux du serveur, ce
        que personne ne fait devant une interface."""
        self.demarrer()
        progress.debut("macro", horodatage=1001.0)
        progress.echec("macro", "429 quota épuisé", horodatage=1003.0)
        agent = self._agent("macro")
        self.assertEqual(agent["etat"], progress.ECHEC)
        self.assertIn("429", agent["message"])
        self.assertIn("macro", self.lu()["erreurs"][0])

    def test_un_message_enorme_est_tronque(self):
        """Une trace de 4 ko dans un fichier relu chaque seconde n'apporte
        rien de plus que sa première ligne."""
        self.demarrer()
        progress.echec("macro", "x" * 5000, horodatage=1003.0)
        self.assertLessEqual(len(self._agent("macro")["message"]), 240)

    def test_un_agent_non_declare_est_ajoute_plutot_que_perdu(self):
        """Un personnage manquant à l'écran serait plus trompeur qu'un
        personnage inattendu."""
        self.demarrer()
        progress.debut("agent_surprise", horodatage=1001.0)
        self.assertIn("agent_surprise", [a["nom"] for a in self.lu()["agents"]])

    def _agent(self, nom):
        return next(a for a in self.lu()["agents"] if a["nom"] == nom)


class TestLaClotureNeLaissePersonneAuTravail(_JournalTemporaire):
    """Sans reprise, une chaîne interrompue laisserait des personnages
    éternellement en train de travailler — l'interface mentirait sur un état
    qui n'existe plus."""

    def test_un_agent_reste_en_cours_est_declare_en_echec(self):
        self.demarrer()
        progress.debut("BTC-USD", horodatage=1001.0)
        progress.clore(reussi=False, horodatage=1200.0)
        agent = next(a for a in self.lu()["agents"] if a["nom"] == "BTC-USD")
        self.assertEqual(agent["etat"], progress.ECHEC)
        self.assertIn("interrompu", agent["message"])
        self.assertEqual(agent["fin"], 1200.0)

    def test_une_execution_reussie_est_marquee_comme_telle(self):
        self.demarrer()
        progress.fin("collecte", horodatage=1010.0)
        progress.clore(reussi=True, horodatage=1200.0)
        etat = self.lu()
        self.assertEqual(etat["etat"], progress.COURSE_TERMINEE)
        self.assertEqual(etat["termine_le"], 1200.0)

    def test_clore_sans_journal_actif_ne_leve_pas(self):
        progress.desactiver()
        progress.clore(reussi=True)  # ne doit rien faire, ni lever

    def test_un_agent_jamais_atteint_nest_pas_laisse_EN_ATTENTE(self):
        """Le même mensonge que « éternellement au travail », en plus discret.

        Une course qui meurt à la collecte laissait onze agents « en attente ».
        Sur une exécution TERMINÉE, cette posture se lit « il va démarrer » :
        l'écran passait donc pour une vue en direct gelée, et c'est exactement
        le retour reçu — « la carte des agents ne fonctionne pas ».
        """
        self.demarrer()
        progress.debut("collecte", horodatage=1001.0)
        progress.echec("collecte", "Echec Binance", horodatage=1002.0)
        progress.clore(reussi=False, horodatage=1200.0)

        etats = {a["nom"]: a["etat"] for a in self.lu()["agents"]}
        self.assertEqual(etats.pop("collecte"), progress.ECHEC)
        self.assertTrue(etats, "Le journal de test doit déclarer plusieurs agents.")
        for nom, etat in etats.items():
            with self.subTest(agent=nom):
                self.assertEqual(
                    etat, progress.NON_ATTEINT,
                    f"{nom} est resté « {etat} » alors que la course s'est "
                    "arrêtée avant lui.")

    def test_une_erreur_de_course_ne_cree_PAS_dagent_fantome(self):
        """`echec("chaine", ...)` ajoutait un agent qui n'existe pas.

        `_muter` accepte tout nom inconnu — c'est voulu, un agent manquant à
        l'écran serait plus trompeur qu'un agent inattendu. Mais l'appelant
        s'en servait pour consigner une panne du fil d'exécution, et le
        journal annonçait alors 13 agents pour un graphe qui en déclare 12,
        avec « 2 en échec » pour une seule vraie panne.
        """
        self.demarrer()
        avant = len(self.lu()["agents"])
        progress.erreur_de_course("RuntimeError: le fil a lâché")
        etat = self.lu()

        self.assertEqual(len(etat["agents"]), avant,
                         "Une erreur de course a créé un agent.")
        self.assertIn("le fil a lâché", etat["erreurs"][-1])


class TestLeJournalNeFaitJamaisTomberLexecution(_JournalTemporaire):
    """LA propriété du module. Produire les vues coûte du quota et deux à
    trois minutes ; rapporter la progression ne coûte rien. Le second ne doit
    jamais faire tomber le premier."""

    def test_un_disque_en_echec_est_avale_en_silence(self):
        self.demarrer()
        with mock.patch("tempfile.NamedTemporaryFile",
                        side_effect=OSError("No space left on device")):
            progress.debut("BTC-USD", horodatage=1001.0)   # ne doit pas lever
            progress.fin("BTC-USD", horodatage=1002.0)
            progress.clore(reussi=True, horodatage=1003.0)
        # L'état en mémoire, lui, reste juste : seule l'écriture a échoué.
        etat = progress.instantane()
        self.assertEqual(etat["etat"], progress.COURSE_TERMINEE)

    def test_un_remplacement_en_echec_est_avale_aussi(self):
        self.demarrer()
        with mock.patch("os.replace", side_effect=OSError("permission denied")):
            progress.debut("macro", horodatage=1001.0)
        self.assertEqual(progress.instantane()["agents"][1]["etat"], progress.EN_COURS)

    def test_le_module_demarre_inactif_sans_quon_le_lui_demande(self):
        """Le test précédent appelait `desactiver()` d'abord : il vérifiait
        donc l'effet de l'appel, pas le DÉFAUT. Constaté en validant ce
        fichier par mutation — rendre le journal actif dès l'import passait
        sans qu'aucun test ne bronche.

        L'enjeu est réel : une collecte de backtest qui tourne depuis des
        heures se mettrait à réécrire un fichier d'interface à chaque période
        sans que personne l'ait demandé.
        """
        import importlib

        frais = importlib.reload(progress)
        try:
            self.assertFalse(frais.actif())
            self.assertIsNone(frais.instantane())
        finally:
            # Le module est global : le rendre à son état neutre évite de
            # contaminer les tests qui suivent dans le même processus.
            importlib.reload(progress)

    def test_sans_journal_actif_les_appels_sont_sans_effet(self):
        """Le mode par défaut. Une collecte de backtest qui tourne depuis des
        heures n'a aucune raison de réécrire un fichier d'interface."""
        progress.desactiver()
        self.assertFalse(progress.actif())
        progress.debut("BTC-USD")
        progress.fin("BTC-USD")
        progress.echec("macro", "peu importe")
        self.assertIsNone(progress.instantane())


class TestLecritureEstAtomique(_JournalTemporaire):
    """Un lecteur peut arriver à tout instant ; il ne doit jamais tomber sur
    un JSON tronqué."""

    def test_le_fichier_est_toujours_du_json_valide(self):
        self.demarrer()
        for i, nom in enumerate(a["nom"] for a in DISTRIBUTION):
            progress.debut(nom, horodatage=1000.0 + i)
            self.lu()
            progress.fin(nom, horodatage=1000.5 + i)
            self.lu()

    def test_aucun_fichier_temporaire_ne_subsiste(self):
        self.demarrer()
        progress.debut("macro", horodatage=1001.0)
        progress.clore(reussi=True, horodatage=1002.0)
        restes = [f for f in os.listdir(self.dossier.name) if f.endswith(".tmp")]
        self.assertEqual(restes, [], f"Fichiers temporaires laissés : {restes}")


class TestLaDistributionCouvreToutLeGraphe(unittest.TestCase):
    """Si un agent du graphe manque à la distribution, il apparaîtra à
    l'écran au moment où il démarre — donc trop tard pour qu'on remarque son
    absence si jamais il ne démarre pas."""

    def test_les_noms_declares_sont_ceux_que_le_graphe_annonce(self):
        import backend.agents.run_agents as ra

        noms = {a["nom"] for a in ra._distribution(["BTC-USD", "ETH-USD"])}
        with open(os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "backend", "agents", "graph.py",
        ), encoding="utf-8") as f:
            source = f.read()

        # Les noms passés à progress.debut(...) dans le graphe, littéraux
        # exceptés le ticker qui est dynamique.
        import re
        appeles = set(re.findall(r'progress\.debut\("([a-z_]+)"', source))
        manquants = appeles - noms
        self.assertEqual(
            manquants, set(),
            f"Agents démarrés par le graphe mais absents de la distribution : "
            f"{sorted(manquants)}. Ils n'apparaîtront à l'écran qu'au moment "
            f"où ils démarrent.",
        )


if __name__ == "__main__":
    unittest.main()
