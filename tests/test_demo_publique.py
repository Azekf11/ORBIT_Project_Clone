"""La démo publique de `/api/agents/run` — chaque borne, et chaque échappatoire.

Le mode de défaillance visé n'est pas « la limite ne marche pas » : c'est la
FUITE DE QUOTA — un chemin par lequel un inconnu dépense les appels de modèle
du propriétaire plus vite que le contrat ne l'annonce. Chaque test correspond
à une échappatoire précise : la course entre deux requêtes simultanées, le
créneau consommé sans lancement, le refus qui facture quand même, le jeton du
propriétaire qui cesserait de passer.

Aucun modèle n'est appelé : la chaîne est remplacée par un talon, le journal
par un fichier temporaire. Hors ligne, comme toute la suite.
"""

import os
import tempfile
import threading
import unittest
import unittest.mock as mock

from fastapi.testclient import TestClient

from backend import api
from backend.service import budget_partage, demo_publique
from backend.service import etat as etat_service


class _FilVivant:
    """Une exécution « en cours » sans rien exécuter — le même simulacre que
    `test_api.py` emploie pour le 409 historique."""

    def is_alive(self):
        return True


class _BaseDemo(unittest.TestCase):
    """Client + comptabilité vierge + environnement contrôlé par test."""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(api.app)

    def setUp(self):
        demo_publique._reinitialiser()
        self._precedent = etat_service.execution_en_cours
        etat_service.execution_en_cours = None

    def tearDown(self):
        etat_service.execution_en_cours = self._precedent
        demo_publique._reinitialiser()

    # ── Lancement SANS appel de modèle ────────────────────────────────────
    #
    # La route importe la chaîne À L'APPEL (`from ...agents.run_agents import
    # run`), donc un patch d'attribut de module actif pendant la requête
    # suffit : le `from … import` résout la valeur COURANTE au moment où il
    # s'exécute. Le journal est redirigé vers un fichier temporaire — l'armer
    # écrit sur disque, et ce disque n'a pas à être la racine du dépôt.
    def _post(self, adresse="203.0.113.7", jeton=None):
        import backend.agents.progress as progress

        en_tetes = {"X-Forwarded-For": adresse}
        if jeton is not None:
            en_tetes["Authorization"] = f"Bearer {jeton}"
        with tempfile.TemporaryDirectory() as dossier:
            with mock.patch.object(progress, "FICHIER",
                                   os.path.join(dossier, "journal.json")), \
                 mock.patch("backend.agents.run_agents.run",
                            lambda **kwargs: None):
                return self.client.post("/api/agents/run", headers=en_tetes)


# ⚠️ `SUPABASE_URL` vide FORCE le chemin mémoire. Depuis que le budget sait
# se partager entre instances, il bascule sur Postgres dès que les clés sont
# présentes — et `backend/` charge `.env` à l'import. Sur la machine de
# l'auteur, ces tests partaient donc sur le VRAI réseau et échouaient sur du
# code sain (mesuré : 12,6 s → 27 s, quinze rouges). Le chemin partagé a sa
# propre preuve, en réel : `supabase/tests/budget_reel.py`.
DEMO_ON = {
    "SUPABASE_URL": "",
    "SUPABASE_SERVICE_KEY": "",
    "AGENTS_PUBLIC_DEMO": "true",
    "AGENTS_PUBLIC_RUNS_PER_IP": "2",
    "AGENTS_PUBLIC_WINDOW_SECONDS": "86400",
    "AGENTS_PUBLIC_COOLDOWN_SECONDS": "300",
}


class TestDemoDesactivee(_BaseDemo):
    """`AGENTS_PUBLIC_DEMO` absente : RIEN ne change. C'est le contrat le plus
    important du chantier — la production actuelle tourne dans cette posture,
    et un changement silencieux de ses sémantiques serait une régression que
    personne ne verrait avant le prochain déploiement."""

    def test_sans_jeton_la_route_reste_ouverte_le_local(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AGENTS_PUBLIC_DEMO", None)
            os.environ.pop("JETON_AGENTS_RUN", None)
            reponse = self._post()
        self.assertEqual(reponse.status_code, 202, reponse.text)
        self.assertTrue(reponse.json()["demarre"])

    def test_avec_jeton_sans_bearer_le_401_historique(self):
        with mock.patch.dict(os.environ,
                             {"JETON_AGENTS_RUN": "jeton-secret"}):
            os.environ.pop("AGENTS_PUBLIC_DEMO", None)
            reponse = self.client.post("/api/agents/run")
        self.assertEqual(reponse.status_code, 401)
        self.assertIn("Bearer", reponse.json()["error"])

    def test_une_valeur_inattendue_laisse_la_demo_fermee(self):
        """« yes », « on », « TRUE  » avec espace… tout sauf true/1 = fermé.
        La posture par défaut d'une route qui coûte de l'argent est fermée."""
        for valeur in ("yes", "on", "vrai", "2", ""):
            with mock.patch.dict(os.environ,
                                 {"AGENTS_PUBLIC_DEMO": valeur,
                                  "JETON_AGENTS_RUN": "jeton-secret"}):
                reponse = self.client.post("/api/agents/run")
            self.assertEqual(reponse.status_code, 401,
                             f"{valeur!r} ne doit pas ouvrir la démo")

    def test_le_contrat_annonce_inactif(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AGENTS_PUBLIC_DEMO", None)
            corps = self.client.get("/api/agents/demo").json()
        self.assertFalse(corps["actif"])


class TestDemoActivee(_BaseDemo):
    def test_le_contrat_reflete_lenvironnement(self):
        """L'interface lit ces nombres : recopiés en dur dans un composant,
        ils divergeraient au premier réglage de variable."""
        with mock.patch.dict(os.environ, {**DEMO_ON,
                                          "AGENTS_PUBLIC_RUNS_PER_IP": "3"}):
            corps = self.client.get("/api/agents/demo").json()
        self.assertTrue(corps["actif"])
        self.assertEqual(corps["lancements_par_adresse"], 3)
        self.assertEqual(corps["fenetre_secondes"], 86400)
        self.assertEqual(corps["attente_entre_lancements_secondes"], 300)

    def test_premier_lancement_accepte_puis_delai_impose(self):
        with mock.patch.dict(os.environ, DEMO_ON):
            premier = self._post()
            deuxieme = self._post()
        self.assertEqual(premier.status_code, 202, premier.text)
        self.assertEqual(deuxieme.status_code, 429)
        self.assertIn("wait", deuxieme.json()["error"].lower())
        # L'en-tête standard, pour que le client attende le BON délai.
        self.assertIn("retry-after", {k.lower() for k in deuxieme.headers})
        self.assertLessEqual(int(deuxieme.headers["retry-after"]), 300)

    def test_le_budget_de_deux_sepuise_puis_429_de_quota(self):
        """Deux lancements passent (délai neutralisé en avançant l'horloge),
        le troisième est refusé pour QUOTA — un autre message, un autre
        Retry-After, la fenêtre de 24 h et non le délai de 5 min."""
        horloge = {"t": 1000.0}
        with mock.patch.dict(os.environ, DEMO_ON), \
             mock.patch.object(demo_publique.time, "monotonic",
                               lambda: horloge["t"]):
            self.assertEqual(self._post().status_code, 202)
            horloge["t"] += 301          # au-delà du délai, dans la fenêtre
            self.assertEqual(self._post().status_code, 202)
            horloge["t"] += 301
            troisieme = self._post()
        self.assertEqual(troisieme.status_code, 429)
        self.assertIn("limited to 2 runs", troisieme.json()["error"])
        # Le Retry-After du quota pointe vers la fin de la FENÊTRE.
        self.assertGreater(int(troisieme.headers["retry-after"]), 300)

    def test_la_fenetre_glissante_rend_le_budget(self):
        horloge = {"t": 1000.0}
        with mock.patch.dict(os.environ, DEMO_ON), \
             mock.patch.object(demo_publique.time, "monotonic",
                               lambda: horloge["t"]):
            self.assertEqual(self._post().status_code, 202)
            horloge["t"] += 301
            self.assertEqual(self._post().status_code, 202)
            horloge["t"] += 86_401       # la fenêtre entière est passée
            self.assertEqual(self._post().status_code, 202)

    def test_une_autre_adresse_garde_son_budget(self):
        horloge = {"t": 1000.0}
        with mock.patch.dict(os.environ, DEMO_ON), \
             mock.patch.object(demo_publique.time, "monotonic",
                               lambda: horloge["t"]):
            self.assertEqual(self._post(adresse="203.0.113.7").status_code, 202)
            horloge["t"] += 301
            self.assertEqual(self._post(adresse="203.0.113.7").status_code, 202)
            horloge["t"] += 301
            self.assertEqual(self._post(adresse="203.0.113.7").status_code, 429)
            # L'adresse voisine n'a rien dépensé.
            self.assertEqual(self._post(adresse="198.51.100.9").status_code, 202)

    def test_execution_en_cours_429_public_sans_facturer(self):
        """Le refus « quelqu'un d'autre regarde la démo » ne doit PAS entamer
        le budget : le visiteur n'a rien obtenu. On vérifie les deux moitiés —
        le 429 au bon message, puis un lancement qui passe encore une fois la
        voie libre."""
        with mock.patch.dict(os.environ, DEMO_ON):
            etat_service.execution_en_cours = _FilVivant()
            refus = self.client.post(
                "/api/agents/run", headers={"X-Forwarded-For": "203.0.113.7"})
            self.assertEqual(refus.status_code, 429)
            self.assertIn("currently running for another visitor",
                          refus.json()["error"])
            self.assertIn("retry-after", {k.lower() for k in refus.headers})

            etat_service.execution_en_cours = None
            self.assertEqual(self._post().status_code, 202,
                             "le refus de concurrence a facturé un créneau")

    def test_le_proprietaire_ignore_les_bornes_publiques(self):
        """Le jeton exact passe même quand l'adresse a épuisé son budget :
        c'est SON quota. Et un jeton FAUX tombe sur la voie publique — plus
        aucun oracle ne distingue « absent » de « faux »."""
        horloge = {"t": 1000.0}
        env = {**DEMO_ON, "JETON_AGENTS_RUN": "jeton-secret"}
        with mock.patch.dict(os.environ, env), \
             mock.patch.object(demo_publique.time, "monotonic",
                               lambda: horloge["t"]):
            self.assertEqual(self._post().status_code, 202)
            horloge["t"] += 301
            self.assertEqual(self._post().status_code, 202)
            horloge["t"] += 301
            self.assertEqual(self._post().status_code, 429)
            # Budget épuisé pour l'adresse — le propriétaire passe encore.
            self.assertEqual(self._post(jeton="jeton-secret").status_code, 202)
            # Un jeton faux n'obtient ni 401 ni passe-droit : voie publique.
            self.assertEqual(self._post(jeton="faux").status_code, 429)

    def test_un_armement_qui_leve_rembourse_le_creneau(self):
        """Entre la réservation et le départ du fil, l'armement du journal
        peut lever (disque plein). Sans remboursement, chaque panne serveur
        compterait comme un lancement réussi du visiteur."""
        import backend.agents.progress as progress

        with mock.patch.dict(os.environ, DEMO_ON):
            with mock.patch.object(progress, "activer",
                                   side_effect=OSError("disque plein")):
                echec = self.client.post(
                    "/api/agents/run",
                    headers={"X-Forwarded-For": "203.0.113.7"})
            self.assertEqual(echec.status_code, 500)
            self.assertIn("error", echec.json())
            # Le créneau a été rendu : le lancement suivant passe.
            self.assertEqual(self._post().status_code, 202,
                             "la panne d'armement a confisqué le créneau")

    def test_le_verrou_global_reste_actif_pour_le_public(self):
        """Après un lancement public accepté, le fil est vivant : un second
        visiteur reçoit le 429 de concurrence, pas un second pipeline."""
        with mock.patch.dict(os.environ, DEMO_ON):
            self.assertEqual(self._post(adresse="203.0.113.7").status_code, 202)
            # Le talon s'est terminé instantanément, on simule un fil encore
            # vivant pour figer l'instant « pipeline en cours ».
            etat_service.execution_en_cours = _FilVivant()
            second = self.client.post(
                "/api/agents/run", headers={"X-Forwarded-For": "198.51.100.9"})
        self.assertEqual(second.status_code, 429)
        self.assertIn("another visitor", second.json()["error"])


class TestAtomiciteDuBudget(unittest.TestCase):
    """Deux requêtes simultanées de la même adresse, UN créneau restant : une
    seule doit l'obtenir. Le test attaque la primitive directement, avec une
    barrière pour maximiser l'entrelacement réel des fils."""

    def setUp(self):
        demo_publique._reinitialiser()

    def tearDown(self):
        demo_publique._reinitialiser()

    def test_un_seul_gagnant_sur_le_dernier_creneau(self):
        # `SUPABASE_URL` vide : ce test vise le verrou MÉMOIRE. L'atomicité
        # du chemin PARTAGÉ se prouve en réel, contre Postgres
        # (`supabase/tests/budget_reel.py`, 8 appels simultanés sur 3 crédits).
        env = {"SUPABASE_URL": "", "SUPABASE_SERVICE_KEY": "",
               "AGENTS_PUBLIC_RUNS_PER_IP": "1",
               "AGENTS_PUBLIC_WINDOW_SECONDS": "86400",
               "AGENTS_PUBLIC_COOLDOWN_SECONDS": "1"}
        resultats = []
        barriere = threading.Barrier(2)

        def tenter():
            barriere.wait()
            resultats.append(demo_publique.refus_ou_reservation("203.0.113.7"))

        with mock.patch.dict(os.environ, env):
            fils = [threading.Thread(target=tenter) for _ in range(2)]
            for f in fils:
                f.start()
            for f in fils:
                f.join(timeout=5)

        acceptes = sum(1 for r in resultats if r is None)
        self.assertEqual(len(resultats), 2)
        self.assertEqual(acceptes, 1,
                         "les deux requêtes ont passé le contrôle du budget")

    def test_annuler_rend_exactement_un_jeton(self):
        # `SUPABASE_URL` vide : ce test vise le verrou MÉMOIRE. L'atomicité
        # du chemin PARTAGÉ se prouve en réel, contre Postgres
        # (`supabase/tests/budget_reel.py`, 8 appels simultanés sur 3 crédits).
        env = {"SUPABASE_URL": "", "SUPABASE_SERVICE_KEY": "",
               "AGENTS_PUBLIC_RUNS_PER_IP": "1",
               "AGENTS_PUBLIC_WINDOW_SECONDS": "86400",
               "AGENTS_PUBLIC_COOLDOWN_SECONDS": "1"}
        with mock.patch.dict(os.environ, env):
            self.assertIsNone(demo_publique.refus_ou_reservation("a"))
            self.assertIsNotNone(demo_publique.refus_ou_reservation("a"))
            demo_publique.annuler("a")
            self.assertIsNone(demo_publique.refus_ou_reservation("a"))


class TestCohabitationAvecLeLimiteur(_BaseDemo):
    """`LIMITE_REQUETES_PAR_MINUTE` reste une couche INDÉPENDANTE : la démo ne
    la remplace pas, elle s'y ajoute. Un script qui martèle la route doit
    tomber sur le limiteur AVANT même d'atteindre la comptabilité de la démo."""

    def test_le_limiteur_par_minute_frappe_en_premier(self):
        env = {**DEMO_ON, "LIMITE_REQUETES_PAR_MINUTE": "1"}
        with mock.patch.dict(os.environ, env), \
             mock.patch("backend.service.app._fenetres_de_debit", {}):
            premier = self._post()
            second = self.client.post(
                "/api/agents/run", headers={"X-Forwarded-For": "203.0.113.7"})
        self.assertEqual(premier.status_code, 202)
        self.assertEqual(second.status_code, 429)
        self.assertIn("per minute", second.json()["error"])


class TestAdresseClient(unittest.TestCase):
    """La règle d'extraction, partagée avec le limiteur : premier maillon de
    X-Forwarded-For, sinon l'hôte direct, sinon « inconnue »."""

    def test_le_premier_maillon_gagne(self):
        self.assertEqual(
            demo_publique.adresse_client("203.0.113.7, 10.0.0.1", "10.0.0.2"),
            "203.0.113.7")

    def test_sans_en_tete_lhote_direct(self):
        self.assertEqual(demo_publique.adresse_client(None, "10.0.0.2"),
                         "10.0.0.2")
        self.assertEqual(demo_publique.adresse_client("", None), "inconnue")

    def test_le_limiteur_utilise_la_meme_regle(self):
        """Deux copies de la confiance au proxy finiraient par diverger sur le
        maillon retenu — le limiteur doit appeler CETTE fonction."""
        import inspect

        from backend.service import app as app_service

        source = inspect.getsource(app_service._refus_de_debit)
        self.assertIn("adresse_client", source)


class TestContratAvecLeWeb(unittest.TestCase):
    """Le type TypeScript `ContratDemo` contre la fonction Python qui le sert.

    Le mode de défaillance visé n'est pas une erreur : une clé renommée côté
    Python ne casse aucune compilation, le champ vaut `undefined`, et le
    bandeau de démo affiche « up to undefined runs » — l'écran a l'air de
    marcher. Même famille que `test_contrat_web.py`.
    """

    def test_chaque_cle_du_type_typescript_existe_cote_python(self):
        import pathlib
        import re

        racine = pathlib.Path(__file__).resolve().parent.parent
        source = (racine / "frontend" / "src" / "components" / "agents"
                  / "salle-des-agents.tsx").read_text(encoding="utf-8")
        bloc = re.search(r"type ContratDemo = \{(.*?)\};", source, re.S)
        self.assertIsNotNone(bloc, "le type ContratDemo a disparu du composant")
        cles_ts = set(re.findall(r"^\s*(\w+)\s*:", bloc.group(1), re.M))
        self.assertTrue(cles_ts, "aucune clé extraite — motif à revoir")

        cles_python = set(demo_publique.contrat())
        self.assertEqual(
            cles_ts, cles_python,
            "le composant lit des clés que le serveur ne produit pas (ou "
            "l'inverse) — le champ vaudra undefined sans qu'aucun test de "
            "compilation ne parle")


class TestAucuneFuiteDinformation(_BaseDemo):
    """Les refus ne doivent trahir ni l'adresse comptée, ni l'implémentation."""

    def test_les_429_ne_reflechissent_pas_ladresse(self):
        horloge = {"t": 1000.0}
        with mock.patch.dict(os.environ, DEMO_ON), \
             mock.patch.object(demo_publique.time, "monotonic",
                               lambda: horloge["t"]):
            self._post(adresse="203.0.113.99")
            refus = self._post(adresse="203.0.113.99")
        self.assertEqual(refus.status_code, 429)
        self.assertNotIn("203.0.113.99", refus.text)

    def test_le_contrat_ne_porte_aucun_secret(self):
        with mock.patch.dict(os.environ,
                             {**DEMO_ON, "JETON_AGENTS_RUN": "jeton-secret"}):
            corps = self.client.get("/api/agents/demo")
        self.assertNotIn("jeton-secret", corps.text)
        self.assertNotIn("JETON", corps.text)


class TestBudgetGlobal(_BaseDemo):
    """La borne que la rotation d'adresses ne contourne pas — audit 2026-08-10.

    L'échappatoire fermée : le quota par adresse se contourne en changeant
    d'adresse à chaque requête (X-Forwarded-For forgé, ou vraie rotation), et
    il ne restait alors que « une exécution à la fois » — des centaines de
    lancements par jour en série, sur le quota du propriétaire. Le budget
    global compte les lancements TOUTES adresses confondues.
    """

    ENV = {**DEMO_ON, "AGENTS_PUBLIC_GLOBAL_RUNS": "3"}

    def test_la_rotation_dadresses_bute_sur_le_budget_global(self):
        with mock.patch.dict(os.environ, self.ENV):
            for i in range(3):
                reponse = self._post(adresse=f"203.0.113.{i + 1}")
                self.assertEqual(reponse.status_code, 202,
                                 f"lancement {i + 1} refusé à tort")
            refus = self._post(adresse="203.0.113.200")
        self.assertEqual(refus.status_code, 429)
        self.assertIn("global budget", refus.json()["error"])
        self.assertIn("retry-after", {k.lower() for k in refus.headers})

    def test_le_refus_global_ne_facture_pas_ladresse(self):
        """Un visiteur refusé n'a rien obtenu : son budget PERSONNEL reste
        entier — sinon l'épuisement global le priverait deux fois."""
        with mock.patch.dict(os.environ, self.ENV):
            for i in range(3):
                self._post(adresse=f"203.0.113.{i + 1}")
            self._post(adresse="203.0.113.200")
        self.assertNotIn("203.0.113.200", demo_publique._lancements)

    def test_annuler_rembourse_aussi_le_global(self):
        """Sans ce remboursement, un serveur en panne de disque épuiserait la
        démo pour tout le monde sans avoir lancé une seule chaîne."""
        with mock.patch.dict(os.environ, self.ENV):
            for _ in range(3):
                self.assertIsNone(
                    demo_publique.refus_ou_reservation("203.0.113.50"))
                demo_publique.annuler("203.0.113.50")
            # Trois réservations toutes remboursées : le budget est intact.
            self.assertIsNone(demo_publique.refus_ou_reservation("203.0.113.51"))

    def test_le_contrat_annonce_le_budget_global(self):
        with mock.patch.dict(os.environ, self.ENV):
            contrat = demo_publique.contrat()
        self.assertEqual(contrat["lancements_globaux_par_fenetre"], 3)

    def test_le_proprietaire_ignore_aussi_le_budget_global(self):
        """Son jeton, son quota : l'épuisement public ne le concerne pas."""
        env = {**self.ENV, "JETON_AGENTS_RUN": "jeton-de-demo"}
        with mock.patch.dict(os.environ, env):
            for i in range(3):
                self._post(adresse=f"203.0.113.{i + 1}")
            reponse = self._post(adresse="203.0.113.9", jeton="jeton-de-demo")
        self.assertEqual(reponse.status_code, 202)

    def test_le_budget_global_reste_sous_le_plafond_du_FOURNISSEUR(self):
        """⚠️ Le contrôle le plus important de ce fichier, et il est ARITHMÉTIQUE.

        Mesuré le 2026-08-10 sur le journal d'appels réel : une exécution
        complète fait 20 appels, dont 5 sur le modèle le plus sollicité, et le
        palier gratuit Gemini donne 20 requêtes/jour PAR MODÈLE. Le
        fournisseur ne peut donc servir que ~4 exécutions par jour avant que
        ce modèle soit à sec.

        Un budget global supérieur ne rendrait pas la démo plus généreuse : il
        la rendrait SALE. Les exécutions au-delà partiraient, puis
        échoueraient à mi-chaîne sur un quota fournisseur, et l'écran
        montrerait des agents tombés que personne ne saurait expliquer — là où
        un refus propre dit exactement ce qui se passe et quand revenir.
        """
        import collections
        import json
        import pathlib

        racine = pathlib.Path(__file__).resolve().parent.parent
        rapport = json.loads(
            (racine / "agents_report.json").read_text(encoding="utf-8"))
        journal = rapport.get("journal_appels") or []
        if not journal:
            self.skipTest("Le rapport versionné ne porte pas de journal d'appels.")

        par_modele = collections.Counter(a.get("modele") for a in journal)
        plus_sollicite = max(par_modele.values())
        QUOTA_JOURNALIER_PAR_MODELE = 20  # palier gratuit Gemini
        executions_possibles = QUOTA_JOURNALIER_PAR_MODELE // plus_sollicite

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(demo_publique.VAR_GLOBAL, None)
            budget = demo_publique.contrat()["lancements_globaux_par_fenetre"]

        self.assertLessEqual(
            budget, executions_possibles + 2,
            f"Le budget global ({budget}) dépasse ce que le fournisseur peut "
            f"servir (~{executions_possibles} exécutions/jour : {plus_sollicite} "
            "appels sur le modèle le plus sollicité, quota 20/jour/modèle). "
            "La démo échouerait en cours de chaîne au lieu de refuser "
            "proprement.")


class TestLAdresseNeQuittePasLeProcessusEnCLAIR(unittest.TestCase):
    """⚠️ Le défaut corrigé ici était en PRODUCTION depuis le budget partagé.

    La colonne s'appelle `client_hash` depuis la migration 0001 et son
    commentaire promet « une empreinte de l'adresse, JAMAIS l'adresse » —
    l'appelant y écrivait pourtant l'adresse telle quelle. Trois affirmations
    du dépôt devenaient fausses en même temps : « les adresses ne servent
    qu'à une comptabilité EN MÉMOIRE », « 0 IP client journalisée », et la
    page `/legal`. Un compteur de budget était devenu, sans que personne
    l'écrive, un journal de visites persistant.

    ⚠️ Ce contrôle a été ajouté APRÈS coup : la mutation « l'adresse part en
    clair » a d'abord SURVÉCU. Seul le test réel (`supabase/tests/budget_reel.py`)
    la voyait, et il ne tourne pas dans la suite hors ligne.
    """

    def setUp(self):
        demo_publique._reinitialiser()

    def test_ce_qui_part_vers_la_base_est_lempreinte(self):
        envoye = {}

        def faux_appeler(fonction, corps):
            envoye.update(corps)
            return {"refus": None}

        env = {"SUPABASE_URL": "https://exemple.supabase.co",
               "SUPABASE_SERVICE_KEY": "secret"}
        with mock.patch.dict(os.environ, env), \
             mock.patch.object(budget_partage, "_appeler", faux_appeler):
            demo_publique.refus_ou_reservation("203.0.113.7")
            # ⚠️ L'attendu se calcule DANS le bloc : `empreinte` a besoin de
            # la clé de service, et le sortir donnait un `BudgetIndisponible`
            # qui ressemblait à un défaut du code testé.
            attendu = budget_partage.empreinte("203.0.113.7")
        self.assertNotEqual(envoye["empreinte_client"], "203.0.113.7")
        self.assertNotIn("203.0.113", str(envoye))
        self.assertEqual(envoye["empreinte_client"], attendu)

    def test_le_remboursement_hache_aussi(self):
        """Un remboursement sur l'adresse en clair ne trouverait AUCUNE ligne :
        le jeton ne serait jamais rendu, en silence."""
        envoye = {}

        def faux_appeler(fonction, corps):
            envoye.update(corps)
            return None

        env = {"SUPABASE_URL": "https://exemple.supabase.co",
               "SUPABASE_SERVICE_KEY": "secret"}
        with mock.patch.dict(os.environ, env), \
             mock.patch.object(budget_partage, "_appeler", faux_appeler):
            demo_publique.annuler("203.0.113.7")
            attendu = budget_partage.empreinte("203.0.113.7")
        self.assertEqual(envoye["empreinte_client"], attendu)


if __name__ == "__main__":
    unittest.main()
