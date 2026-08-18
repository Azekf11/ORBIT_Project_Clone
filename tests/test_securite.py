"""L'audit de sécurité en boîte noire du 2026-08-07, figé en tests.

Chaque test correspond à une observation faite contre l'API DÉPLOYÉE, jamais à
une relecture : entrée non finie qui remontait un 500, corps volumineux avalé
sans limite, en-têtes de durcissement absents. Le mode de défaillance visé
n'est pas « ça plante » — c'est **la mauvaise catégorie d'erreur** : une faute
d'appelant (400) déguisée en panne serveur (500), qui pollue la supervision et
divulgue un détail d'implémentation.

Hors ligne. `content=` porte le corps BRUT, parce que le client de test refuse
lui-même de sérialiser un `NaN` — exactement la valeur qu'on veut envoyer.
"""

import unittest

from fastapi.testclient import TestClient

from backend import api
from backend.service import app as app_service
from backend.service import modeles

H = {"Content-Type": "application/json"}


class TestEntreesNonFinies(unittest.TestCase):
    """`NaN`, `inf`, `1e400` : rejetés en 400 à la frontière, jamais un 500.

    **Le défaut d'origine.** `capital=NaN` passait le contrôle `capital <= 0`
    de `UserProfile` — NaN n'est ni positif ni négatif — puis explosait en
    `int()` au fond du calcul : un 500 dont le corps était
    `{"error": "ValueError: cannot convert float NaN to integer"}`. Deux
    fautes en une : un code serveur pour une erreur d'appelant, et la fuite du
    nom de classe d'exception Python.
    """

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(api.app)

    def _post(self, chemin, corps_brut):
        return self.client.post(chemin, content=corps_brut, headers=H)

    def test_capital_non_fini_donne_400_sans_fuite(self):
        for corps in ('{"capital":"nan"}', '{"capital":1e400}',
                      '{"capital":NaN}', '{"capital":Infinity}',
                      '{"capital":-Infinity}'):
            reponse = self._post("/api/recommend", corps)
            self.assertEqual(reponse.status_code, 400,
                             f"{corps} devrait être un 400, pas un 500")
            message = reponse.json()["error"]
            # Aucune classe d'exception Python ne doit filtrer.
            for fuite in ("ValueError", "OverflowError", "Traceback",
                          "cannot convert"):
                self.assertNotIn(fuite, message,
                                 f"{corps} divulgue « {fuite} »")

    def test_vue_non_finie_donne_400(self):
        corps = ('{"views_pct":{"BTC-USD":"nan","ETH-USD":1,"SOL-USD":1,'
                 '"XRP-USD":1,"USDT-USD":0}}')
        reponse = self._post("/api/recompute", corps)
        self.assertEqual(reponse.status_code, 400)
        self.assertNotIn("non-serialisable", reponse.json()["error"])

    def test_le_capital_valide_passe_la_validation(self):
        """Le garde ne doit pas mordre sur un capital ordinaire — la
        régression la plus facile à introduire en durcissant une borne.

        Le contrôle vise la VALIDATION, pas le calcul complet : construire un
        `UserProfile` valide ne doit lever aucune exception. On n'appelle PAS
        la route de bout en bout — elle irait chercher des prix sur le réseau,
        et la suite est hors ligne par principe (c'est la CI, sur une IP que
        Binance refuse, qui l'a rappelé). Le happy path complet est couvert
        ailleurs, contre un instantané de marché simulé (`test_api.py`)."""
        import backend.recommendation as reco

        profil = reco.UserProfile(capital=10000, profil_risque="modere")
        self.assertEqual(profil.capital, 10000)


class TestProfilRefuseUnCapitalNonFini(unittest.TestCase):
    """La règle vit dans `UserProfile`, pas seulement à la frontière HTTP.

    Le site et tout appelant direct construisent un
    `UserProfile` sans passer par Pydantic : le garde `math.isfinite` doit
    donc être DANS le profil, sinon ces clients gardent le défaut. Le test
    attaque la classe directement."""

    def test_nan_est_refuse_avec_un_message_clair(self):
        import backend.recommendation as reco

        with self.assertRaises(ValueError) as ctx:
            reco.UserProfile(capital=float("nan"))
        self.assertIn("finite", str(ctx.exception).lower())

    def test_inf_est_refuse(self):
        import backend.recommendation as reco

        with self.assertRaises(ValueError):
            reco.UserProfile(capital=float("inf"))


class TestBorneDeTailleDuCorps(unittest.TestCase):
    """Un corps volumineux est refusé AVANT le parseur JSON, en 413.

    Constaté à l'audit : 2 Mo acceptés et itérés. Sans plafond, la charge
    d'analyse dépend de l'appelant. Deux verrous : la longueur de la liste
    `actifs_autorises` (bornée dans le modèle) et la taille du corps annoncée
    (bornée dans le middleware)."""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(api.app)

    def test_liste_trop_longue_donne_400(self):
        corps = ('{"capital":100,"actifs_autorises":['
                 + ",".join(['"BTC-USD"'] * (modeles.MAX_LONGUEUR_LISTE + 1))
                 + "]}")
        reponse = self.client.post("/api/recommend", content=corps, headers=H)
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("actifs_autorises", reponse.json()["error"])

    def test_corps_trop_gros_donne_413_avant_le_parseur(self):
        # Un corps volontairement plus gros que le plafond, mais dont le JSON
        # est VALIDE : si le 413 ne tombait pas, la requête réussirait: on
        # prouve donc que c'est bien la taille qui refuse, pas le contenu.
        corps = ('{"capital":100,"actifs_autorises":['
                 + ",".join(['"BTC-USD"'] * 20000) + "]}")
        self.assertGreater(len(corps), app_service.MAX_CORPS_OCTETS)
        reponse = self.client.post("/api/recommend", content=corps, headers=H)
        self.assertEqual(reponse.status_code, 413)
        self.assertIn("too large", reponse.json()["error"])
        # Le refus porte les en-têtes CORS, comme tout le reste — sans quoi le
        # navigateur afficherait une erreur réseau à la place du message.
        self.assertIn("access-control-allow-origin",
                      {k.lower() for k in reponse.headers})

    def test_un_corps_normal_nest_pas_refuse_par_les_bornes(self):
        """Un corps ordinaire ne doit être rejeté NI par la borne de taille NI
        par la validation de forme. On n'exige pas un 200 — la route irait sur
        le réseau, hors ligne par principe — seulement l'absence d'un 400/413
        qui signerait une borne trop stricte. Un 500 hors ligne (marché
        injoignable) n'est pas notre affaire ici."""
        reponse = self.client.post(
            "/api/recommend", json={"capital": 5000, "profil_risque": "prudent"})
        self.assertNotIn(reponse.status_code, (400, 413),
                         f"un corps normal a été rejeté par une borne : "
                         f"{reponse.status_code} {reponse.text[:80]}")


class TestEntetesDeDurcissement(unittest.TestCase):
    """Les en-têtes de durcissement sur TOUTE réponse — l'API sert aussi le
    documentation interactive `/docs`, donc ils protègent aussi un contenu
    rendu, pas seulement du JSON."""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(api.app)

    def test_les_trois_entetes_sont_poses(self):
        for chemin in ("/api/results", "/health", "/api/profiles"):
            reponse = self.client.get(chemin)
            entetes = {k.lower(): v for k, v in reponse.headers.items()}
            self.assertEqual(entetes.get("x-content-type-options"), "nosniff",
                             f"{chemin} sans nosniff")
            self.assertEqual(entetes.get("x-frame-options"), "DENY",
                             f"{chemin} sans X-Frame-Options")
            self.assertEqual(entetes.get("referrer-policy"), "no-referrer",
                             f"{chemin} sans Referrer-Policy")

    def test_les_erreurs_les_portent_aussi(self):
        """Un 400 ou un 404 doit être aussi durci qu'un 200 : les en-têtes
        sont posés par le middleware, après le corps de la route."""
        reponse = self.client.get("/api/inexistante")
        self.assertEqual(reponse.status_code, 404)
        self.assertEqual(
            {k.lower(): v for k, v in reponse.headers.items()}
            .get("x-content-type-options"), "nosniff")


class TestPasDeRegressionCORS(unittest.TestCase):
    """L'audit a confirmé que l'API ÉPINGLE une seule origine (pas de reflet
    de l'origine attaquante). Ce test verrouille cette propriété : le
    middleware pose une valeur d'ENVIRONNEMENT, jamais l'en-tête `Origin`
    reçu."""

    def test_lorigine_ne_reflete_pas_la_requete(self):
        import os
        import unittest.mock as mock

        with mock.patch.dict(os.environ,
                             {"CORS_ORIGINE": "https://site-legitime.example"}):
            client = TestClient(app_service.creer_application())
            reponse = client.get(
                "/api/profiles", headers={"Origin": "https://evil.example.com"})
        self.assertEqual(
            {k.lower(): v for k, v in reponse.headers.items()}
            .get("access-control-allow-origin"),
            "https://site-legitime.example",
            "l'API a reflété l'origine de la requête au lieu d'épingler la sienne")


class TestEntetesCompletes(unittest.TestCase):
    """Le durcissement du 2026-08-10 : CSP, HSTS, Permissions-Policy.

    La CSP peut être stricte parce que la surface a été MESURÉE avant de
    l'écrire : un seul script externe même-origine, zéro gestionnaire en
    ligne, zéro origine tierce. `/docs` est exemptée — Swagger UI charge ses
    assets d'un CDN et s'initialise par un script en ligne : une CSP stricte
    la rendrait blanche sans un mot, et on ne durcit pas en cassant.
    """

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(api.app)

    def test_csp_hsts_et_permissions_sur_les_reponses(self):
        for chemin in ("/api/results", "/health", "/"):
            entetes = {k.lower(): v
                       for k, v in self.client.get(chemin).headers.items()}
            with self.subTest(chemin=chemin):
                csp = entetes.get("content-security-policy", "")
                self.assertIn("default-src 'self'", csp)
                self.assertIn("frame-ancestors 'none'", csp)
                self.assertNotIn("unsafe-eval", csp,
                                 "rien côté API n'a besoin d'eval")
                self.assertIn("max-age=", entetes.get(
                    "strict-transport-security", ""))
                self.assertIn("camera=()", entetes.get(
                    "permissions-policy", ""))

    def test_docs_est_exemptee_de_csp_mais_pas_du_reste(self):
        entetes = {k.lower(): v
                   for k, v in self.client.get("/docs").headers.items()}
        self.assertNotIn("content-security-policy", entetes,
                         "une CSP stricte rend Swagger UI blanche")
        self.assertEqual(entetes.get("x-content-type-options"), "nosniff")


class TestRoutesDeCalculLimitees(unittest.TestCase):
    """Toute route qui CALCULE est couverte par le limiteur — pas trois sur
    six. `/api/today`, `/api/history` et `/api/risk` recalculent (instantané
    de marché, posterior, moteur de risque) et leur premier appel du jour
    paie un aller-retour vers des API tierces : les marteler ferait porter la
    charge à Binance et Kraken via ce serveur.
    """

    def test_les_six_routes_de_calcul_sont_couvertes(self):
        for route in ("/api/recompute", "/api/recommend", "/api/agents/run",
                      "/api/today", "/api/history", "/api/risk"):
            with self.subTest(route=route):
                self.assertIn(route, app_service.ROUTES_LIMITEES)

    def test_le_429_tombe_avant_le_calcul(self):
        """Fonctionnel et HORS LIGNE : un corps invalide donne 400 (validation
        avant tout réseau), et la limite atteinte donne 429 AVANT même la
        validation — la troisième requête n'atteint jamais la route."""
        import os
        import unittest.mock as mock

        with mock.patch.dict(os.environ, {"LIMITE_REQUETES_PAR_MINUTE": "2"}):
            client = TestClient(app_service.creer_application())
            en_tetes = {**H, "X-Forwarded-For": "203.0.113.42"}
            codes = [client.post("/api/recompute", content="{}",
                                 headers=en_tetes).status_code
                     for _ in range(3)]
        self.assertEqual(codes[:2], [400, 400],
                         "la validation doit refuser un corps vide en 400")
        self.assertEqual(codes[2], 429)


class TestSeparationDesEntrees(unittest.TestCase):
    """Aucune entrée utilisateur n'atteint un prompt — par CONSTRUCTION.

    La surface d'injection de prompt de ce projet est nulle non pas parce que
    les entrées seraient filtrées, mais parce qu'aucune route ne transporte de
    texte libre vers un modèle : `/api/agents/run` ne prend AUCUN corps (le
    pipeline est prédéfini), et les corps de `/api/recommend` et
    `/api/recompute` ne nourrissent que des MATHÉMATIQUES (optimiseur,
    garde-fou), jamais un LLM. Ces tests épinglent la construction — si une
    future route acceptait un champ de texte destiné à un agent, ils forcent
    la discussion.
    """

    def test_la_route_agents_run_ne_prend_aucun_corps(self):
        import inspect

        from backend.service.routes import agents as routes_agents

        parametres = list(inspect.signature(
            routes_agents.lancer).parameters)
        self.assertEqual(parametres, ["requete"],
                         "POST /api/agents/run accepte maintenant des "
                         "paramètres : chacun est une entrée utilisateur "
                         "potentielle vers la chaîne d'agents.")

    def test_les_routes_agents_nimportent_aucun_corps_pydantic(self):
        import inspect

        from backend.service.routes import agents as routes_agents

        source = inspect.getsource(routes_agents)
        self.assertNotIn("modeles.", source.replace("..modeles", ""),
                         "un modèle de corps est apparu dans la famille "
                         "agents — vérifier qu'aucun champ n'atteint un "
                         "prompt")

    def test_les_corps_valides_ne_portent_que_du_structure(self):
        """Les champs des deux corps POST : nombres, énumérations, listes de
        tickers. Un champ de prose (`note`, `context`, `prompt`…) serait le
        signal d'une entrée en route vers un modèle."""
        champs = set(modeles.CorpsRecommandation.model_fields)
        champs |= set(modeles.CorpsRecompute.model_fields)
        for interdit in ("prompt", "note", "context", "message",
                         "instructions", "texte"):
            self.assertNotIn(interdit, champs)


if __name__ == "__main__":
    unittest.main()
