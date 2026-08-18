"""Ce que le déploiement promet, vérifié sans déployer.

Le service est conçu pour tourner derrière un hébergeur de conteneurs qui
choisit le port, sonde `/health` et injecte ses secrets par l'environnement —
voir `docs/architecture.md`. Ces tests couvrent la partie du contrat qui se
casse SANS erreur : une variable lue dans le mauvais ordre, une sonde déplacée
sur une route réseau, un jeton qui ne protège plus rien. Aucun réseau, aucun
conteneur, aucun appel de modèle.
"""

import os
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend import api

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _lire(*parties: str) -> str:
    with open(os.path.join(RACINE, *parties), encoding="utf-8") as f:
        return f.read()


class TestLePortSuitLaConvention(unittest.TestCase):
    """Render fournit `PORT` ; le projet parle `API_PORT` ; les deux marchent.

    Le mode de panne visé : l'API démarre sur 8787 pendant que l'hébergeur
    sonde le port qu'il a fourni — instance déclarée morte, redéployée en
    boucle, et rien dans les journaux ne dit pourquoi.
    """

    def test_api_port_prime_sur_port(self):
        """La variable du PROJET gagne : un conteneur local sur une machine où
        un autre outil exporte déjà `PORT` doit obéir à la plus spécifique."""
        with mock.patch.dict(os.environ, {"API_PORT": "8787", "PORT": "10000"}):
            self.assertEqual(api._port_decoute(), 8787)

    def test_port_seul_est_honore(self):
        """Le cas Render exactement : `PORT` posé, `API_PORT` absent."""
        environnement = {k: v for k, v in os.environ.items()
                         if k not in ("API_PORT", "PORT")}
        environnement["PORT"] = "10000"
        with mock.patch.dict(os.environ, environnement, clear=True):
            self.assertEqual(api._port_decoute(), 10000)

    def test_sans_variable_le_defaut_du_projet(self):
        environnement = {k: v for k, v in os.environ.items()
                         if k not in ("API_PORT", "PORT")}
        with mock.patch.dict(os.environ, environnement, clear=True):
            self.assertEqual(api._port_decoute(), api.DEFAULT_PORT)


class TestLaSondeDesHebergeurs(unittest.TestCase):
    """`/health` : le processus répond, et c'est TOUT ce qu'elle dit."""

    def test_elle_repond_hors_ligne(self):
        reponse = TestClient(api.app).get("/health")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.json()["statut"], "ok")

    def test_elle_ne_touche_ni_reseau_ni_fichier(self):
        """La sonde décide des REDÉMARRAGES : dépendre de Binance ferait
        recycler une instance saine au premier incident chez un tiers — le
        piège déjà payé sur le diagnostic de port et la sonde Docker."""
        import inspect

        from backend.service import app as module_app

        source = inspect.getsource(module_app.creer_application)
        debut = source.index("def sante")
        corps = source[debut:source.index("# ── Le filet", debut)]
        for interdit in ("fetch", "open(", "requests", "os.path"):
            self.assertNotIn(interdit, corps)

    def test_elle_ne_remplace_pas_le_telegramme_de_version(self):
        """`/api/power` identifie une VERSION (`_qui_tient_le_port`) ;
        `/health` dit seulement « vivant ». Rabattre le diagnostic de port sur
        `/health` classerait « à jour » n'importe quel serveur du projet, même
        périmé — exactement le défaut que le diagnostic existe pour nommer."""
        import inspect

        self.assertIn("/api/power", inspect.getsource(api._qui_tient_le_port))


class TestLeJetonProtegeLeQuota(unittest.TestCase):
    """La seule route qui dépense le quota du propriétaire, derrière un jeton.

    Trois états, et le troisième est le plus important à prouver : jeton
    absent de l'environnement → comportement local inchangé ; jeton posé et
    requête nue ou fausse → 401 ; jeton posé et correct → la route CONTINUE
    (on le prouve par le 409 du verrou, sans rien lancer).
    """

    class _FilVivant:
        def is_alive(self):
            return True

    def _avec_execution_en_cours(self):
        from backend.service import etat as etat_service

        return mock.patch.object(etat_service, "execution_en_cours",
                                 self._FilVivant())

    def test_sans_variable_le_comportement_local_est_inchange(self):
        """Le 409 du verrou, PAS un 401 : en local, personne n'a de jeton à
        fournir et la route doit rester utilisable telle quelle."""
        environnement = {k: v for k, v in os.environ.items()
                         if k != "JETON_AGENTS_RUN"}
        with mock.patch.dict(os.environ, environnement, clear=True), \
                self._avec_execution_en_cours():
            reponse = TestClient(api.app).post("/api/agents/run")
        self.assertEqual(reponse.status_code, 409)

    def test_jeton_pose_et_requete_nue_401(self):
        with mock.patch.dict(os.environ, {"JETON_AGENTS_RUN": "s3cret"}):
            reponse = TestClient(api.app).post("/api/agents/run")
        self.assertEqual(reponse.status_code, 401)
        self.assertIn("Authorization", reponse.json()["error"])
        self.assertNotIn("s3cret", reponse.text,
                         "Le 401 ne doit JAMAIS refléter le jeton attendu.")

    def test_jeton_pose_et_jeton_faux_401(self):
        with mock.patch.dict(os.environ, {"JETON_AGENTS_RUN": "s3cret"}):
            reponse = TestClient(api.app).post(
                "/api/agents/run",
                headers={"Authorization": "Bearer mauvais"})
        self.assertEqual(reponse.status_code, 401)

    def test_jeton_correct_la_route_continue_sans_rien_lancer(self):
        """Le 409 prouve que l'authentification est passée ET que le test n'a
        lancé aucune chaîne : le verrou d'exécution parle avant le quota."""
        with mock.patch.dict(os.environ, {"JETON_AGENTS_RUN": "s3cret"}), \
                self._avec_execution_en_cours():
            reponse = TestClient(api.app).post(
                "/api/agents/run",
                headers={"Authorization": "Bearer s3cret"})
        self.assertEqual(reponse.status_code, 409)

    def test_la_comparaison_est_en_temps_constant(self):
        """`==` sur un secret laisse mesurer la longueur du préfixe correct
        par chronométrage. Le test lit le code : c'est une propriété
        d'implémentation, mais c'en est une qui ne se voit pas casser."""
        import inspect

        from backend.service.routes import agents

        self.assertIn("secrets.compare_digest",
                      inspect.getsource(agents.lancer))


class TestLorigineCORSEstConfigurable(unittest.TestCase):
    """`CORS_ORIGINE` restreint les appels directs depuis un navigateur.

    Deux limites à garder en tête, écrites dans `service/app.py` : le site en
    production passe par la réécriture Next (même origine, donc aucun contrôle
    CORS), et CORS ne protège en rien contre `curl` — ce n'est pas une
    authentification, c'est le jeton qui joue ce rôle.
    """

    def test_le_defaut_reste_ouvert(self):
        environnement = {k: v for k, v in os.environ.items()
                         if k != "CORS_ORIGINE"}
        with mock.patch.dict(os.environ, environnement, clear=True):
            reponse = TestClient(api.app).get("/health")
        self.assertEqual(reponse.headers["Access-Control-Allow-Origin"], "*")

    def test_la_variable_restreint_lorigine(self):
        with mock.patch.dict(os.environ,
                             {"CORS_ORIGINE": "https://exemple.vercel.app"}):
            reponse = TestClient(api.app).get("/health")
        self.assertEqual(reponse.headers["Access-Control-Allow-Origin"],
                         "https://exemple.vercel.app")


class TestLaLimiteDeDebit(unittest.TestCase):
    """`LIMITE_REQUETES_PAR_MINUTE` : fermée pour un script, invisible pour un humain.

    Trois propriétés, et la première est la plus importante : ABSENTE, rien ne
    change — l'atelier local enchaîne recalculs et comparaison des trois
    profils sans jamais rencontrer la limite. C'est le même contrat que le
    jeton : le déploiement opte, le local ne paie rien.
    """

    def setUp(self):
        from backend.service import app as module_app

        module_app._fenetres_de_debit.clear()

    def _post_invalide(self, client, xff=None):
        """Un POST qui échoue à la VALIDATION — donc sans réseau ni calcul.

        La limite doit compter la requête AVANT que la route ne travaille :
        c'est tout son intérêt contre un script, qui ne s'embarrasse pas
        d'envoyer des corps valides.
        """
        entetes = {"X-Forwarded-For": xff} if xff else {}
        return client.post("/api/recommend", json={"capital": -1},
                           headers=entetes)

    def test_sans_variable_aucune_limite(self):
        environnement = {k: v for k, v in os.environ.items()
                         if k != "LIMITE_REQUETES_PAR_MINUTE"}
        client = TestClient(api.app)
        with mock.patch.dict(os.environ, environnement, clear=True):
            for _ in range(5):
                self.assertEqual(self._post_invalide(client).status_code, 400)

    def test_la_limite_repond_429_dans_lenveloppe(self):
        client = TestClient(api.app)
        with mock.patch.dict(os.environ, {"LIMITE_REQUETES_PAR_MINUTE": "2"}):
            self.assertEqual(self._post_invalide(client).status_code, 400)
            self.assertEqual(self._post_invalide(client).status_code, 400)
            troisieme = self._post_invalide(client)
        self.assertEqual(troisieme.status_code, 429)
        self.assertIn("error", troisieme.json(),
                      "Le 429 doit porter l'enveloppe {\"error\": …} : un "
                      "format à part imposerait une branche de lecture de "
                      "plus aux clients.")
        # Et le refus porte les en-têtes CORS, sinon le navigateur affiche
        # une erreur réseau au lieu du message.
        self.assertEqual(troisieme.headers.get("Access-Control-Allow-Origin"), "*")

    def test_les_routes_de_lecture_ne_sont_jamais_limitees(self):
        client = TestClient(api.app)
        with mock.patch.dict(os.environ, {"LIMITE_REQUETES_PAR_MINUTE": "1"}):
            for _ in range(4):
                self.assertEqual(client.get("/api/progress").status_code, 200)

    def test_la_fenetre_est_par_adresse_derriere_un_proxy(self):
        """Derrière le proxy d'un hébergeur, `client.host` est l'adresse DU
        PROXY : sans lecture de X-Forwarded-For, tous les visiteurs
        partageraient une seule fenêtre, et le premier script agressif
        fermerait la route au monde entier."""
        client = TestClient(api.app)
        with mock.patch.dict(os.environ, {"LIMITE_REQUETES_PAR_MINUTE": "1"}):
            self.assertEqual(
                self._post_invalide(client, xff="203.0.113.7").status_code, 400)
            self.assertEqual(
                self._post_invalide(client, xff="203.0.113.7").status_code, 429)
            # Une AUTRE adresse garde son propre budget.
            self.assertEqual(
                self._post_invalide(client, xff="203.0.113.8").status_code, 400)


class TestAucunFichierVERSIONNE_ne_porte_de_secret(unittest.TestCase):
    """Le NOM d'une variable se versionne ; sa valeur, jamais.

    Le mode de panne est irréversible : un secret committé reste dans
    l'historique après suppression, et se lit encore des mois plus tard. Le
    seul fichier du dépôt qui NOMME les clés est `.env.example` — donc c'est
    lui qu'on surveille, et on exige qu'il soit vide à droite du `=`.
    """

    def setUp(self):
        self.modele = _lire(".env.example")

    def test_chaque_cle_du_modele_est_un_PLACEHOLDER_vide(self):
        fautives = []
        for ligne in self.modele.splitlines():
            nu = ligne.strip()
            if not nu or nu.startswith("#") or "=" not in nu:
                continue
            nom, valeur = nu.split("=", 1)
            if valeur.strip():
                fautives.append(nom)
        self.assertEqual(
            fautives, [],
            f"Ces entrées de .env.example portent une valeur : {fautives}. "
            "Un modèle ne contient que des noms.")

    def test_le_modele_nomme_reellement_les_cles_du_projet(self):
        """Le témoin : un `.env.example` vidé passerait le test ci-dessus sans
        rien garantir. Il doit continuer à décrire ce que le code lit."""
        for cle in ("GROQ_API_KEY", "COINGECKO_API_KEY", "GOOGLE_API_KEY",
                    "SUPABASE_URL", "SUPABASE_SERVICE_KEY"):
            with self.subTest(cle=cle):
                self.assertRegex(self.modele, rf"(?m)^{cle}=")

    def test_le_deploiement_est_documente(self):
        doc = _lire("docs", "architecture.md")
        for terme in ("BACKEND_URL", "JETON_AGENTS_RUN", "SUPABASE_SERVICE_KEY"):
            self.assertIn(terme, doc)


class TestLeKeepAliveTientPlusLongtempsQueLeClient(unittest.TestCase):
    """⚠️ Le défaut d'uvicorn (5 s) perd la course contre le pool de Next.

    Constaté deux fois sur les parcours contre le conteneur (2026-08-11) :
    uvicorn ferme une connexion inactive au moment exact où le proxy de
    réécriture la réutilise — `read ECONNRESET` côté web, AUCUNE erreur côté
    API, et un 500 fabriqué par Next sur une route qui lit un fichier. La
    règle des proxys s'applique : le keep-alive du serveur doit dépasser
    l'inactivité de tout client (undici ferme à 4 s), pour que ce soit
    TOUJOURS le client qui ferme.
    """

    def test_uvicorn_recoit_un_keep_alive_superieur_a_60s(self):
        import re

        source = _lire("backend", "api.py")
        source = re.sub(r"^\s*#.*$", " ", source, flags=re.MULTILINE)
        m = re.search(r"timeout_keep_alive\s*=\s*(\d+)", source)
        self.assertIsNotNone(m, "uvicorn repartirait sur son défaut de 5 s.")
        self.assertGreaterEqual(int(m.group(1)), 60)


if __name__ == "__main__":
    unittest.main()
