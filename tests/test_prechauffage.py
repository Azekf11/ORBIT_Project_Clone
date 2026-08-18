"""Le marché doit être chaud AVANT la première visite — et ne jamais tuer l'API.

## Le défaut, mesuré en production le 2026-08-13

Le backend de démonstration tourne sur un palier gratuit qui suspend
l'instance après ~15 minutes sans trafic. Le premier appel paie DEUX attentes
qui s'additionnent : le réveil de la machine, puis la collecte de marché
(4,1 s mesurées). Relevé sur la production : `GET /api/today` n'avait pas
répondu au bout de **40 s**, et l'appel suivant rendait 200 en **0,55 s** — le
serveur avait fini pendant que le client renonçait.

Ce fichier épingle les deux moitiés du correctif :

1. **le verrou de collecte** — N visiteurs simultanés sur un cache froid ne
   font qu'UN trajet réseau, pas N ;
2. **le préchauffage** — lancé par `api.main()` et par lui seul, en tâche de
   fond, et incapable de faire tomber le serveur.

Aucun accès réseau : les fetchers sont remplacés par des compteurs.
"""

import ast
import os
import threading
import time
import unittest
from unittest import mock

import numpy as np
import pandas as pd

from backend import black_litterman as bl
from backend import chemins
from backend.service import etat, prechauffage

TICKERS = ["BTC-USD", "ETH-USD", "SOL-USD"]
AUJOURDHUI = "2026-08-13"
DEBUT = "2026-02-14"


def _prix_factices(tickers, *_a, **_k):
    index = pd.date_range("2026-02-14", periods=180, freq="D")
    return pd.DataFrame(
        {t: np.linspace(100.0, 110.0, 180) for t in tickers}, index=index
    )


class TestLeVerrouDeCollecte(unittest.TestCase):
    """Un cache ne protège que ceux qui arrivent APRÈS le premier retour.

    ⚠️ Les routes de calcul sont des fonctions SYNCHRONES : FastAPI les
    exécute dans son threadpool, donc plusieurs requêtes traversent réellement
    `etat` en même temps — un seul worker uvicorn n'y change rien. C'est
    précisément le cas du démarrage, où le front charge trois routes à la fois.
    """

    def setUp(self):
        etat.vider_les_caches()
        self.addCleanup(etat.vider_les_caches)

    def _compter(self, cible, appels):
        def espion(tickers, *a, **k):
            appels.append(1)
            # Une collecte réelle dure des secondes ; sans cette latence, le
            # premier fil aurait fini avant que le second ne commence et le
            # test passerait au vert SANS verrou.
            time.sleep(0.25)
            return cible(tickers, *a, **k)
        return espion

    def test_huit_visiteurs_simultanes_font_UNE_collecte_de_prix(self):
        appels = []
        with mock.patch.object(bl, "fetch_all_prices",
                               self._compter(_prix_factices, appels)):
            fils = [
                threading.Thread(
                    target=lambda: etat.prix_memoises(TICKERS, AUJOURDHUI, DEBUT))
                for _ in range(8)
            ]
            for f in fils:
                f.start()
            for f in fils:
                f.join()
        self.assertEqual(len(appels), 1, f"{len(appels)} trajets réseau pour 8 visiteurs")

    def test_huit_visiteurs_simultanes_font_UNE_collecte_de_caps(self):
        appels = []
        with mock.patch.object(bl, "fetch_market_caps_coingecko",
                               self._compter(lambda t: {x: 1e9 for x in t}, appels)):
            fils = [
                threading.Thread(
                    target=lambda: etat.caps_memoisees(TICKERS, AUJOURDHUI))
                for _ in range(8)
            ]
            for f in fils:
                f.start()
            for f in fils:
                f.join()
        self.assertEqual(len(appels), 1)

    def test_le_resultat_est_le_MEME_pour_tous_les_fils(self):
        """Un verrou qui rendrait des objets différents selon le fil rouvrirait
        la non-reproductibilité fermée le 2026-08-11 : deux appels identiques à
        `/api/today` rendaient alors des posteriors différents."""
        vus = []
        with mock.patch.object(bl, "fetch_all_prices", _prix_factices):
            fils = [
                threading.Thread(
                    target=lambda: vus.append(
                        id(etat.prix_memoises(TICKERS, AUJOURDHUI, DEBUT))))
                for _ in range(6)
            ]
            for f in fils:
                f.start()
            for f in fils:
                f.join()
        self.assertEqual(len(set(vus)), 1)


class TestLePrechauffageNeTuePasLeServeur(unittest.TestCase):
    """Règle n°2 du module, et elle prime sur tout : c'est un CONFORT.

    Sans lui, la première requête refait simplement le trajet. Un serveur qui
    refuserait de démarrer parce qu'une source tierce tousse serait moins
    disponible que le même serveur sans préchauffage du tout — même règle que
    le journal de progression des agents.
    """

    def test_une_source_en_panne_ne_leve_PAS(self):
        def tombe(*_a, **_k):
            raise ConnectionError("Binance injoignable")

        with mock.patch.object(etat, "etat_du_jour", tombe):
            prechauffage._collecter()  # ne doit pas lever

    def test_une_panne_est_tout_de_meme_NOMMEE(self):
        """Avaler l'erreur en silence total rendrait un préchauffage mort
        indistinguable d'un préchauffage qui marche."""
        def tombe(*_a, **_k):
            raise ConnectionError("Binance injoignable")

        with mock.patch.object(etat, "etat_du_jour", tombe):
            with mock.patch("builtins.print") as trace:
                prechauffage._collecter()
        dit = " ".join(str(c) for c in trace.call_args_list)
        self.assertIn("Préchauffage", dit)
        self.assertIn("ConnectionError", dit)


class TestQuiDeclencheLePrechauffage(unittest.TestCase):
    """⚠️ La garde qui protège la suite de tests est le POINT D'APPEL.

    `creer_application()` est appelée des dizaines de fois par les tests, qui
    sont hors ligne par principe. `api.main()` est le seul chemin qui SERT
    réellement l'API — en local, dans le conteneur et chez l'hébergeur.

    Gater sur une variable d'environnement avait été écrit puis retiré : le
    service Render a été recréé hors Blueprint, donc la section `envVars` de
    la configuration de l'hébergeur ne s'y applique plus et la variable n'aurait jamais été
    posée. Le correctif serait resté inerte exactement là où il sert.
    """

    @staticmethod
    def _appels_de(fichier: str) -> set:
        with open(chemins.chemin(*fichier.split("/")), encoding="utf-8") as f:
            arbre = ast.parse(f.read())
        return {
            ast.unparse(n.func) for n in ast.walk(arbre) if isinstance(n, ast.Call)
        }

    def test_la_fabrique_dapplication_ne_prechauffe_PAS(self):
        self.assertNotIn("prechauffage.demarrer",
                         self._appels_de("backend/service/app.py"))

    def test_le_point_dentree_reel_prechauffe(self):
        self.assertIn("prechauffage.demarrer",
                      self._appels_de("backend/api.py"))

    def test_actif_par_defaut_et_coupable_a_la_main(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("PRECHAUFFAGE_MARCHE", None)
            self.assertTrue(prechauffage.actif())
        for valeur in ("0", "false", "non", "NO"):
            with self.subTest(valeur=valeur):
                with mock.patch.dict(os.environ, {"PRECHAUFFAGE_MARCHE": valeur}):
                    self.assertFalse(prechauffage.actif())

    def test_deux_appels_ne_lancent_quUN_fil(self):
        lances = []
        vrai = threading.Thread

        class FilCompte(vrai):
            def start(self):
                lances.append(1)
                super().start()

        prechauffage._fil, prechauffage._lance = None, False
        with mock.patch.object(etat, "etat_du_jour", lambda *_a, **_k: {}):
            with mock.patch.object(threading, "Thread", FilCompte):
                self.assertTrue(prechauffage.demarrer())
                prechauffage.demarrer()
        if prechauffage._fil is not None:
            prechauffage._fil.join(timeout=5)
        prechauffage._fil, prechauffage._lance = None, False
        self.assertEqual(len(lances), 1)

    def test_le_fil_est_DAEMON(self):
        """Un redéploiement ne doit pas attendre la fin d'une collecte
        réseau : trente secondes de plus, pour rien."""
        prechauffage._fil, prechauffage._lance = None, False
        with mock.patch.object(etat, "etat_du_jour", lambda *_a, **_k: {}):
            prechauffage.demarrer()
        fil = prechauffage._fil
        self.assertIsNotNone(fil)
        self.assertTrue(fil.daemon)
        fil.join(timeout=5)
        prechauffage._fil, prechauffage._lance = None, False

    def test_le_prechauffage_najoute_AUCUN_appel_de_modele(self):
        """Il ne touche qu'aux prix et aux capitalisations — gratuits. Les
        vues coûtent une exécution de chaîne et restent figées."""
        import inspect
        import re

        source = inspect.getsource(prechauffage)
        sans_commentaires = "\n".join(
            ligne for ligne in source.splitlines()
            if not ligne.lstrip().startswith("#")
        )
        for motif in (r"\brun_agents\b", r"\bexecuter_chaine\b", r"\bcall_structured\b"):
            with self.subTest(motif=motif):
                self.assertIsNone(re.search(motif, sans_commentaires))


if __name__ == "__main__":
    unittest.main()
