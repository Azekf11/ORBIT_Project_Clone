"""Le démarrage en production locale : l'environnement, le port, et les 500.

Trois pannes réelles, constatées le 2026-08-04 sur un poste de développement,
et aucune n'était un bug de calcul :

1. **« Unable to import required dependency dateutil »** au lancement de la
   chaîne d'agents. Le message vient de pandas et désigne le mauvais
   coupable : la cause réelle était l'interpréteur — la commande lancée avec
   le Python système alors que les dépendances vivent dans `.venv`.
   `preflight.py` transforme ce symptôme en diagnostic.

2. **Des 404 sur des routes qui existent dans le dépôt.** Un api.py d'une
   session précédente restait accroché au port 8787 et servait l'ANCIEN
   code : le site avait l'air branché, mais chaque route ajoutée depuis
   répondait 404 — et on cherchait le bug dans le code à jour, où il n'était
   pas. Le démarrage identifie maintenant l'occupant du port.

3. **Des 500 qui livraient la trace brute.** « HTTPSConnectionPool
   host=api.binance.com » est une cause exacte qui ne dit pas quoi vérifier.
   Les messages portent désormais la cause ET la piste.

Aucun réseau sortant, aucun appel de modèle : les serveurs sondés sont des
serveurs locaux de test, et les modules manquants sont simulés.
"""

import contextlib
import http.server
import importlib.util
import io
import json
import os
import socket
import threading
import unittest

from backend import api, preflight
from backend.service import reponses as _reponses


class TestLeTransportEstDiagnostique(unittest.TestCase):
    """**Le piège que la bascule vers FastAPI a créé, et qu'il faut garder fermé.**

    `main()` appelle `preflight.exiger()` — mais `main()` ne tourne qu'APRÈS
    que Python ait exécuté `backend/api.py`. Or la façade importe
    `service.app`, donc `fastapi`, à la ligne 1. Avec la dépendance absente,
    l'utilisateur recevrait un `ModuleNotFoundError` nu : pas de commande, pas
    de mention du `.venv` peut-être inactif — exactement la panne que
    `preflight` existe pour supprimer, réintroduite par la porte du transport.

    Le contrôle simule l'absence par le `meta_path`, pas par une désinstallation :
    c'est la seule façon de l'exercer sans casser l'environnement qui fait
    tourner le test.
    """

    def test_fastapi_et_uvicorn_sont_des_dependances_declarees_de_lapi(self):
        """Sans eux dans `MODULES_API`, `preflight` déclarerait sain un
        environnement où `python3 -m backend.api` échoue à l'import."""
        for module in ("fastapi", "uvicorn"):
            with self.subTest(module=module):
                self.assertIn(module, preflight.MODULES_API)
        with open(os.path.join(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__))), "requirements.txt"),
                encoding="utf-8") as f:
            requis = f.read()
        for paquet in ("fastapi", "uvicorn"):
            with self.subTest(paquet=paquet):
                self.assertRegex(
                    requis, rf"(?m)^{paquet}>=",
                    f"`{paquet}` manque de requirements.txt : "
                    "`pip install -r` déclarerait sain un environnement cassé.")

    def test_un_fastapi_absent_donne_le_diagnostic_et_pas_une_trace_nue(self):
        import contextlib
        import io
        import sys

        class _Bloqueur:
            """Rend `fastapi` introuvable, comme sur une machine neuve."""

            def find_spec(self, nom, chemin=None, cible=None):
                if nom.split(".")[0] in ("fastapi", "starlette"):
                    raise ModuleNotFoundError(f"No module named '{nom}'")
                return None

        modules_caches = {n: m for n, m in sys.modules.items()
                          if n.split(".")[0] in ("fastapi", "starlette")
                          or n.startswith("backend.service")
                          or n == "backend.api"}
        for nom in modules_caches:
            del sys.modules[nom]
        sys.meta_path.insert(0, _Bloqueur())
        journal = io.StringIO()
        try:
            with contextlib.redirect_stderr(journal):
                with self.assertRaises(SystemExit):
                    import backend.api  # noqa: F401
        finally:
            sys.meta_path.pop(0)
            sys.modules.update(modules_caches)

        message = journal.getvalue()
        self.assertIn("fastapi", message,
                      "Le diagnostic doit NOMMER le module manquant.")
        self.assertIn("pip install", message,
                      "…et donner la commande qui le répare.")
        self.assertIn("requirements.txt", message)


class TestPreflightDiagnostic(unittest.TestCase):
    """Le contrôle d'environnement doit parler de l'INTERPRÉTEUR, pas du module.

    C'est toute sa valeur : « pip install dateutil » est exactement le mauvais
    conseil (le paquet s'appelle python-dateutil, et l'installer dans le
    mauvais Python ne répare rien).
    """

    def setUp(self):
        self._vrai_find_spec = importlib.util.find_spec

    def tearDown(self):
        importlib.util.find_spec = self._vrai_find_spec

    def _sans(self, *modules):
        vrai = self._vrai_find_spec
        importlib.util.find_spec = (
            lambda m, *a, **k: None if m in modules else vrai(m, *a, **k))

    def test_un_environnement_complet_ne_dit_rien(self):
        """Le cas nominal : zéro bruit. Un contrôle bavard finit ignoré."""
        self.assertIsNone(preflight.diagnostic(preflight.MODULES_AGENTS))

    def test_la_panne_reelle_est_diagnostiquee(self):
        """dateutil absent — la panne observée, mot pour mot."""
        self._sans("dateutil")
        message = preflight.diagnostic(preflight.MODULES_AGENTS)
        self.assertIsNotNone(message)
        self.assertIn("dateutil", message)
        # Le nom PIP corrigé : « pip install dateutil » échouerait.
        self.assertIn("python-dateutil", message)
        # L'interpréteur en clair : c'est LA question à trancher d'abord.
        import sys
        self.assertIn(sys.executable, message)

    def test_le_venv_ignore_est_designe_comme_cause_probable(self):
        """LE cas observé : un .venv existe ici, la commande ne l'utilise pas.

        Installer quoi que ce soit dans le Python courant « marcherait » mais
        dupliquerait l'environnement — le diagnostic doit pointer vers
        l'activation, pas vers pip.
        """
        self._sans("pandas")
        vrai_venv = preflight._venv_du_projet
        vrai_dans = preflight._dans_ce_venv
        preflight._venv_du_projet = lambda: "/projet/.venv"
        preflight._dans_ce_venv = lambda venv: False
        try:
            message = preflight.diagnostic(preflight.MODULES_NUMERIQUES)
        finally:
            preflight._venv_du_projet = vrai_venv
            preflight._dans_ce_venv = vrai_dans
        self.assertIn("n'est PAS actif", message)
        self.assertIn("source /projet/.venv/bin/activate", message)

    def test_sans_venv_le_conseil_est_dinstaller_dans_cet_interpreteur(self):
        """`python3 -m pip`, jamais `pip` nu : sur une machine à plusieurs
        Pythons, `pip` peut appartenir à un autre interpréteur que `python3` —
        c'est précisément la classe de panne qu'on diagnostique."""
        self._sans("scipy")
        vrai_venv = preflight._venv_du_projet
        preflight._venv_du_projet = lambda: None
        try:
            message = preflight.diagnostic(preflight.MODULES_NUMERIQUES)
        finally:
            preflight._venv_du_projet = vrai_venv
        self.assertIn("-m pip install", message)
        self.assertIn("requirements.txt", message)

    def test_les_noms_pip_divergents_sont_traduits(self):
        """Chaque module dont le paquet pip porte un autre nom."""
        for module, paquet in preflight._NOM_PIP.items():
            self._sans(module)
            message = preflight.diagnostic((module,))
            self.assertIn(paquet, message,
                          f"{module} : le message doit donner le nom pip {paquet}.")

    def test_exiger_arrete_le_processus_sans_trace(self):
        """SystemExit, pas ImportError : le point d'entrée n'affiche que le
        diagnostic, jamais vingt lignes de trace au-dessus."""
        self._sans("numpy")
        import contextlib
        import io
        with contextlib.redirect_stderr(io.StringIO()) as sortie:
            with self.assertRaises(SystemExit) as arret:
                preflight.exiger(preflight.MODULES_NUMERIQUES)
        self.assertEqual(arret.exception.code, 1)
        self.assertIn("ENVIRONNEMENT PYTHON INCOMPLET", sortie.getvalue())

    def test_les_points_dentree_du_paquet_agents_sont_proteges(self):
        """Le paquet lui-même appelle le contrôle à l'import — c'est ce qui
        couvre `python3 -m backend.agents.run_agents` AVANT le premier import tiers."""
        import backend.agents as agents

        self.assertTrue(hasattr(agents, "_preflight"))


def _port_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _ServeurTest:
    """Un serveur HTTP local éphémère, pour sonder `_qui_tient_le_port`."""

    def __init__(self, handler):
        self.port = _port_libre()
        self.serveur = http.server.HTTPServer(("127.0.0.1", self.port), handler)
        self.fil = threading.Thread(target=self.serveur.serve_forever, daemon=True)
        self.fil.start()

    def arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()


class TestQuiTientLePort(unittest.TestCase):
    """Le diagnostic du port occupé — la cause réelle des « 404 sur des routes
    qui existent ».

    La sonde interroge /api/power : une route récente servie depuis un
    fichier, donc instantanée. Sonder /api/today serait une régression — elle
    appelle Binance et Kraken, dépasse le délai de la sonde, et un serveur à
    jour serait classé « ne répond pas » (constaté avant correction).
    """

    def test_un_vieux_serveur_est_identifie(self):
        """SimpleHTTPRequestHandler = exactement ce que répond un api.py
        d'avant la route : une page HTML, pas du JSON."""
        class _VieuxServeurMuet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *args):
                pass  # le 404 attendu n'a pas à salir la sortie du filet

        vieux = _ServeurTest(_VieuxServeurMuet)
        try:
            verdict = api._qui_tient_le_port(vieux.port)
        finally:
            vieux.arreter()
        self.assertIn("VERSION ANTÉRIEURE", verdict)
        self.assertIn("404", verdict)

    def test_une_api_a_jour_est_identifiee(self):
        """Et le faux serveur reproduit le PIÈGE réel : /api/today y est lent.

        La vraie /api/today interroge Binance et Kraken — plusieurs secondes,
        plus que le délai de la sonde. Une sonde qui l'interrogerait classerait
        un serveur à jour « ne répond pas » (constaté avant correction). Ce
        serveur de test rend donc /api/today plus lente que le délai : si la
        sonde repasse un jour par cette route, ce test échoue au lieu de
        laisser la régression passer inaperçue.
        """
        import time

        class _ApiAJour(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/api/today":
                    time.sleep(3)  # > timeout de la sonde, comme la vraie route
                corps = b'{"duels": []}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(corps)))
                self.end_headers()
                self.wfile.write(corps)

            def log_message(self, *args):
                pass

        recente = _ServeurTest(_ApiAJour)
        try:
            verdict = api._qui_tient_le_port(recente.port)
        finally:
            recente.arreter()
        self.assertIn("DÉJÀ", verdict)
        self.assertIn("sans rien relancer", verdict)

    def test_un_port_muet_ne_fait_pas_planter_le_diagnostic(self):
        """Rien n'écoute (connexion refusée) : le diagnostic répond quand même
        — c'est un DIAGNOSTIC, il n'a pas le droit d'ajouter une panne."""
        verdict = api._qui_tient_le_port(_port_libre())
        self.assertIn("ne répond pas", verdict)


class TestErreurActionnable(unittest.TestCase):
    """⚠️ **Ces contrôles épinglaient la décision INVERSE, et c'est délibéré.**

    Ils exigeaient que le corps de la réponse porte la cause technique ET la
    piste d'exploitation — la classe d'exception, `COINGECKO_API_KEY`, `.env`,
    le pare-feu. Or ce corps est transporté **jusqu'à l'écran** par
    `frontend/src/lib/api.ts`, sur six routes. Un visiteur du site déployé lisait
    donc une consigne de maintenance portant sur une machine qui n'est pas la
    sienne.

    C'est exactement la classe fermée le 2026-08-13 sur les messages
    d'absence ; c'est la seule fonction d'erreur qui lui avait échappé. Le
    diagnostic n'est pas perdu — il DÉMÉNAGE au journal du serveur, et il y
    est plus complet qu'avant.

    Les contrôles vérifient donc les deux moitiés : ce que le visiteur lit, et
    ce que le mainteneur retrouve.
    """

    def _corps(self, texte):
        return api._erreur_actionnable(RuntimeError(texte))

    def _journal(self, texte):
        tampon = io.StringIO()
        with contextlib.redirect_stdout(tampon):
            _reponses.journaliser_panne(RuntimeError(texte))
        return tampon.getvalue()

    def test_le_corps_ne_porte_AUCUNE_consigne_de_maintenance(self):
        for cas in ("[strict] Echec CoinGecko : statut 401",
                    "[strict] Binance failed for BTC-USD (BTCUSDT)",
                    "[strict] Echec Kraken",
                    "HTTPSConnectionPool: Read timed out",
                    "division by zero"):
            corps = self._corps(cas)
            for interdit in ("COINGECKO_API_KEY", ".env", "firewall", "proxy",
                             "VPN", "RuntimeError", "api.binance.com",
                             "api.kraken.com", "python3"):
                with self.subTest(cas=cas, interdit=interdit):
                    self.assertNotIn(interdit, corps)

    def test_le_corps_dit_ce_quon_PEUT_faire(self):
        """Un écran qui constate sans orienter est une impasse — la même règle
        que les états vides."""
        for cas in ("[strict] Echec CoinGecko : statut 401", "division by zero"):
            with self.subTest(cas=cas):
                self.assertIn("try again", self._corps(cas).lower())

    def test_le_corps_NOMME_la_source_defaillante(self):
        """Délibéré : ce n'est pas un détail d'implémentation, c'est ce qui
        distingue « le produit est cassé » de « un fournisseur de prix ne
        répond pas ». L'utilisateur a le droit de savoir laquelle il vit."""
        self.assertIn("CoinGecko",
                      self._corps("[strict] Echec CoinGecko : statut 401"))
        self.assertIn("Binance",
                      self._corps("[strict] Binance failed for BTC-USD"))

    def test_le_JOURNAL_garde_la_cause_technique(self):
        """Le conseil se périme, la cause jamais — elle doit rester lisible
        pour qui exploite le service."""
        journal = self._journal(
            "[strict] Echec Binance pour BTC-USD : HTTPSConnectionPool")
        self.assertIn("RuntimeError", journal)
        self.assertIn("HTTPSConnectionPool", journal)

    def test_le_JOURNAL_garde_les_pistes_dexploitation(self):
        self.assertIn("api.binance.com",
                      self._journal("[strict] Binance failed for BTC-USD"))
        journal = self._journal("[strict] Echec CoinGecko : statut 401")
        self.assertIn("COINGECKO_API_KEY", journal)
        self.assertIn(".env", journal)

    def test_un_403_de_proxy_naccuse_PAS_la_cle_coingecko(self):
        """La régression exacte constatée : « 403 Forbidden » dans une erreur
        de proxy faisait accuser la clé CoinGecko, qui n'avait rien demandé.
        Un conseil hors sujet coûte plus cher que pas de conseil."""
        journal = self._journal(
            "Echec Binance : ProxyError('Tunnel connection failed: 403 Forbidden')")
        self.assertNotIn("COINGECKO", journal)

    def test_une_erreur_sans_indice_ne_fabrique_aucune_piste(self):
        """Pas d'indice, pas de conseil inventé — le principe du projet vaut
        aussi pour les messages d'erreur."""
        journal = self._journal("division by zero")
        self.assertIn("division by zero", journal)
        self.assertNotIn("→", journal)


class TestSerialisationStricte(unittest.TestCase):
    """Un NaN dans une réponse JSON est un poison différé.

    `json.dumps` l'écrit tel quel — `NaN` n'est pas du JSON — et c'est le
    CLIENT qui casse : `JSON.parse` (web), `JSONDecoder` (iOS) et
    et tout parseur JSON strict refusent la réponse EN ENTIER, avec un
    message qui ne mène nulle part (« réponse illisible »). Constaté sur
    /api/recommend : un actif à variance nulle produisait des corrélations
    NaN, et tout l'écran de recommandation tombait chez les trois clients.

    Deux défenses, testées séparément : le producteur ne fabrique plus de NaN
    (None est la valeur honnête d'une corrélation qui n'existe pas), et le
    sérialiseur refuse ce qui en resterait — en NOMMANT le champ fautif.
    """

    def test_un_actif_sans_variance_donne_des_correlations_none(self):
        """Le cas réel : un stablecoin à prix constant sur toute la fenêtre."""
        import json as json_module

        import numpy as np
        import pandas as pd

        import backend.risk as risk

        rng = np.random.default_rng(5)
        n = 200
        index = pd.date_range("2025-01-01", periods=n, freq="D")
        prix = pd.DataFrame({
            "BTC-USD": 100 * np.cumprod(1 + rng.normal(0.001, 0.03, n)),
            "ETH-USD": 100 * np.cumprod(1 + rng.normal(0.0, 0.04, n)),
            "USDT-USD": np.full(n, 1.0),
        }, index=index)

        rapport = risk.risk_report(
            prix, {"BTC-USD": 0.5, "ETH-USD": 0.3, "USDT-USD": 0.2},
            horizon_days=30,
        )
        matrice = rapport["correlations"]["matrice"]
        self.assertIsNone(
            matrice["USDT-USD"]["BTC-USD"],
            "La corrélation d'un actif sans variance n'existe pas : None, "
            "jamais NaN, jamais un zéro inventé.",
        )
        # La corrélation entre actifs à variance réelle reste un nombre.
        self.assertIsInstance(matrice["BTC-USD"]["ETH-USD"], float)
        # Et le rapport ENTIER doit être du JSON strict : c'est cette ligne
        # qui aurait attrapé le défaut avant qu'un client ne le voie.
        json_module.dumps(rapport, allow_nan=False)

    def test_le_chemin_du_nan_est_nomme(self):
        """« Une valeur non sérialisable quelque part » relance la chasse ;
        le chemin exact la termine."""
        charge = {"risque": {"correlations": {"matrice": {"USDT-USD": float("nan")}}}}
        self.assertEqual(
            api._chemin_du_nan(charge),
            ".risque.correlations.matrice.USDT-USD",
        )
        self.assertEqual(api._chemin_du_nan({"liste": [1.0, float("inf")]}),
                         ".liste[1]")
        self.assertEqual(api._chemin_du_nan({"sain": 1.0}), "")

    def test_le_serialiseur_transforme_un_nan_en_500(self):
        """Silencieux → bruyant : le NaN résiduel devient un 500 côté serveur,
        jamais un corps invalide côté client.

        Le contrôle porte sur les OCTETS réellement rendus. `JSONResponse` de
        Starlette refuse déjà les NaN, mais en levant un `ValueError` opaque au
        milieu du rendu : l'appelant recevrait un 500 sans le moindre indice.

        ⚠️ **Ce contrôle exigeait le chemin du champ DANS LE CORPS.** C'était la
        décision d'avant la règle « aucune réponse HTTP ne parle au
        mainteneur » : le corps est transporté jusqu'à l'écran, et
        « .pertes.var » et « producer bug » ne disent rien à qui ne peut rien y
        faire. L'indice qui a coûté une session de débogage n'est pas perdu —
        il déménage au journal, et le contrôle suivant l'exige là.
        """
        from backend.service.reponses import ReponseJSON

        reponse = ReponseJSON({"pertes": {"var": float("nan")}})
        self.assertEqual(reponse.status_code, 500)
        corps = json.loads(bytes(reponse.body))
        for interdit in (".pertes.var", "producer bug", "NaN", "null"):
            with self.subTest(interdit=interdit):
                self.assertNotIn(interdit, corps["error"])
        # Et il dit ce qu'on PEUT faire — un 500 muet est une impasse.
        self.assertIn("try again", corps["error"].lower())

    def test_le_JOURNAL_nomme_le_champ_fautif(self):
        """Le témoin inverse : sans lui, tout supprimer passerait au vert, et
        l'indice qui a coûté une session disparaîtrait pour de bon."""
        from backend.service.reponses import ReponseJSON

        tampon = io.StringIO()
        with contextlib.redirect_stdout(tampon):
            ReponseJSON({"pertes": {"var": float("nan")}})
        journal = tampon.getvalue()
        self.assertIn(".pertes.var", journal)
        self.assertIn("null", journal)

        # Et une charge saine passe intacte, sinon ce test « réussirait » sur
        # un sérialiseur qui répondrait 500 à tout.
        saine = ReponseJSON({"pertes": {"var": 0.158}})
        self.assertEqual(saine.status_code, 200)
        self.assertEqual(json.loads(bytes(saine.body))["pertes"]["var"], 0.158)


class TestEtatDesLieux(unittest.TestCase):
    """Le démarrage dit d'avance quels onglets seront pleins."""

    def test_il_liste_chaque_analyse_et_sa_commande(self):
        import contextlib
        import io
        import os
        import unittest.mock as mock

        # Tous les fichiers déclarés absents : chaque route doit être annoncée
        # avec SA commande — c'est le contrat qui rend un onglet vide normal.
        #
        # ⚠ La clé est retirée EXPLICITEMENT de l'environnement. Le bilan
        # n'interroge plus l'existence d'un fichier `.env` mais la variable
        # elle-même (voir `test_release_candidate.py` : le fichier n'existe
        # jamais en conteneur, l'ancien contrôle criait donc au loup sur chaque
        # déploiement). Sans ce retrait, l'assertion dépendrait de ce qu'un
        # autre test du même processus a pu charger via `load_dotenv` — un test
        # vert ou rouge selon l'ordre d'exécution.
        with mock.patch.object(os.path, "exists", lambda chemin: False), \
                mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("COINGECKO_API_KEY", None)
            with contextlib.redirect_stdout(io.StringIO()) as sortie:
                api._etat_des_lieux()
        texte = sortie.getvalue()
        for commande in ("refresh_backtest_results", "backend.agents.run_agents",
                         "confidence_calibration", "fee_sensitivity",
                         "robustness_analysis", "power_analysis"):
            self.assertIn(commande, texte)
        self.assertIn("COINGECKO_API_KEY", texte)


class TestLanceur(unittest.TestCase):
    """`demarrer.sh` — la commande unique qui met la démo en route.

    Ce n'est pas du confort. Six pièges se dressaient entre un clone frais et
    une démo qui tourne, et AUCUN ne se devine depuis le message d'erreur
    qu'il produit : « next: not found » ne dit pas que `node_modules` n'est
    pas versionné, et « dateutil manquant » désigne pandas alors que la cause
    est le mauvais interpréteur. Le script les vérifie dans l'ordre.

    Les tests ci-dessous ne lancent rien — ils épinglent les décisions qui,
    inversées, redonneraient un diagnostic faux.
    """

    @classmethod
    def setUpClass(cls):
        cls.chemin = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "demarrer.sh")
        with open(cls.chemin, encoding="utf-8") as f:
            cls.source = f.read()
        # Le script DOCUMENTE ce qu'il s'interdit — « surtout ne pas sonder
        # /api/today » — donc chercher cette route dans la source brute la
        # trouverait dans sa propre mise en garde, et le test conclurait à une
        # faute là où il y a une précaution. Même piège que pour le JSX.
        cls.code = "\n".join(
            ligne for ligne in cls.source.splitlines()
            if not ligne.lstrip().startswith("#")
        )

    def test_il_est_executable(self):
        """Sans le bit d'exécution, `./demarrer.sh` répond « Permission
        denied » — et git conserve ce bit, donc il se perd une fois pour
        toutes si on l'oublie au premier commit."""
        self.assertTrue(os.access(self.chemin, os.X_OK))

    def test_les_chemins_sont_ancres_au_FICHIER_pas_au_terminal(self):
        """Le piège n°1 du projet, déjà payé une fois.

        Un script lancé par chemin absolu depuis un autre dossier cherchait
        ses fichiers à côté du terminal et annonçait qu'ils n'existaient pas.
        """
        self.assertIn('RACINE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"',
                      self.source)

    def test_la_sonde_de_lAPI_est_une_route_SERVIE_DEPUIS_UN_FICHIER(self):
        """Ne jamais sonder `/api/today` pour savoir si l'API répond.

        Elle appelle Binance et Kraken : un serveur parfaitement sain y
        dépasse le délai et serait déclaré mort. Le piège est déjà documenté
        pour le diagnostic d'occupation du port, et il se repose à l'identique
        ici.
        """
        self.assertIn("/api/power", self.code)
        self.assertNotIn("/api/today", self.code)

    def test_des_images_manquantes_NE_bloquent_PAS_le_demarrage(self):
        """L'ouverture cinématographique est de l'habillage.

        Refuser de démarrer la démo parce qu'une image décorative manque
        rendrait le script inutilisable sur un clone frais — c'est-à-dire
        exactement la situation pour laquelle il a été écrit.
        """
        # Bornes prises sur les titres AFFICHÉS : ils sont stables, et si l'un
        # disparaît le test s'arrête net au lieu de contrôler une section vide.
        debut = self.code.index('titre "4 · Les trois plans')
        fin = self.code.index('titre "5 · Démarrage"')
        section = self.code[debut:fin]
        self.assertNotIn("echec", section)
        self.assertNotIn("exit 1", section)

    def test_le_plancher_de_node_suit_celui_de_next(self):
        """Next 16 exige Node 20. Le symptôme d'un Node trop vieux est une
        erreur de syntaxe, pas un message de version : il envoie chercher au
        mauvais endroit."""
        self.assertIn("NODE_MINIMUM=20", self.source)
        racine = os.path.dirname(self.chemin)
        with open(os.path.join(racine, "frontend", "package.json"),
                  encoding="utf-8") as f:
            paquet = json.load(f)
        self.assertTrue(paquet["dependencies"]["next"].startswith("16."),
                        "Si Next change de majeure, revérifier le plancher "
                        "de Node avant de toucher à ce test.")


if __name__ == "__main__":
    unittest.main()
