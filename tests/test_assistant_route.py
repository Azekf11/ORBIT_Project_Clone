"""La route de l'assistant : ce qui doit être vrai AVANT tout appel de modèle.

Aucun appel réseau, aucun appel de modèle : `repondre` est remplacé. Ce qui
est mesuré est la FRONTIÈRE — qui a le droit d'entrer, ce que ça coûte, ce que
le refus dit, et ce que la base voit passer.

⚠️ **C'est la première route authentifiée du projet.** Le contrôle décisif est
donc ici, et README.md l'annonçait avant qu'elle existe : *un appel sans jeton
doit rendre 401, pas 503*.
"""

import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend.service import assistant as noyau
from backend.service import budget_assistant, budget_partage
from backend.service.app import ROUTES_LIMITEES, creer_application
from backend.service.auth import Utilisateur, utilisateur_requis

# Un identifiant d'utilisateur quelconque : la route ne s'en sert que comme
# clé de comptage, jamais pour décider d'un droit — c'est le jeton vérifié qui
# a fait ça, une couche plus haut.
UTILISATEUR = Utilisateur(id="11111111-2222-3333-4444-555555555555",
                          email="essai@exemple.org")

# ⚠️ **Le chemin MÉMOIRE, posé EXPLICITEMENT.** `SUPABASE_URL` vide force
# `budget_partage.disponible()` à `False`, donc le budget se compte en
# mémoire de processus. Sans ces deux lignes, la suite se met à dépendre du
# POSTE : sur une machine où `.env` porte les clés Supabase — c'est-à-dire
# celle de l'auteur — ces tests partaient sur le vrai réseau et échouaient
# sur du code parfaitement sain. Mesuré : 12,6 s → 27 s et quinze rouges.
#
# ⚠️ Et `tests/__init__.py` ne peut PAS le faire à notre place :
# `unittest discover -s tests` prend `tests/` pour racine, importe les
# modules sous le nom `test_xxx` et n'exécute donc jamais le paquet.
ENV_MEMOIRE = {"SUPABASE_URL": "", "SUPABASE_SERVICE_KEY": ""}

# De quoi rendre l'assistant « configuré » sans qu'aucune clé réelle existe.
ENV_CONFIGURE = {**ENV_MEMOIRE,
                 "ASSISTANT_API_KEY": "cle-de-test", "GOOGLE_API_KEY": ""}


def _client(authentifie: bool = True) -> TestClient:
    """Une application neuve, avec ou sans utilisateur.

    L'identité est injectée par `dependency_overrides` plutôt que par un vrai
    jeton : la vérification cryptographique a sa propre suite
    (`test_auth.py`, avec de VRAIES clés ES256 et de vraies attaques), et la
    refaire ici ne mesurerait qu'elle-même.
    """
    application = creer_application()
    if authentifie:
        application.dependency_overrides[utilisateur_requis] = lambda: UTILISATEUR
    return TestClient(application)


class TestLaPorte(unittest.TestCase):
    """Qui entre, et ce que le refus dit."""

    def setUp(self):
        budget_assistant._reinitialiser()

    def test_sans_jeton_cest_401_et_jamais_503(self):
        """⚠️ LE contrôle que README.md attendait de la première route
        authentifiée. Un 503 dirait « le serveur n'est pas prêt » là où le
        serveur va parfaitement bien et où c'est l'appelant qui n'a pas de
        session — l'utilisateur chercherait la panne au mauvais endroit."""
        reponse = _client(authentifie=False).post(
            "/api/assistant", json={"question": "What is ORBIT?"})
        self.assertEqual(reponse.status_code, 401)

    def test_le_401_porte_lenveloppe_du_projet(self):
        """⚠️ Le défaut trouvé en exerçant la route : `HTTPException` rend
        `{"detail": ...}`, que AUCUN des quatre clients ne lit. L'écran aurait
        affiché « undefined » sur la seule réponse qui doit dire
        « reconnecte-toi »."""
        reponse = _client(authentifie=False).post(
            "/api/assistant", json={"question": "q"})
        corps = reponse.json()
        self.assertIn("error", corps)
        self.assertNotIn("detail", corps)
        self.assertTrue(corps["error"])

    def test_un_404_de_lapi_garde_aussi_lenveloppe(self):
        """Le gestionnaire neuf couvre TOUTE `HTTPException` — le 404 du
        serveur de fichiers compris. Sans ce contrôle, resserrer un jour le
        gestionnaire sur le seul 401 passerait inaperçu."""
        reponse = _client().get("/nawak-qui-nexiste-pas.html")
        self.assertEqual(reponse.status_code, 404)
        self.assertIn("error", reponse.json())


class TestLOrdreDesControles(unittest.TestCase):
    """Le budget se CONSOMME : ce qui n'a rien coûté ne doit pas l'entamer."""

    def setUp(self):
        budget_assistant._reinitialiser()

    def test_une_question_vide_ne_coute_aucun_credit(self):
        with mock.patch.dict("os.environ", ENV_CONFIGURE):
            reponse = _client().post("/api/assistant", json={"question": "   "})
        self.assertEqual(reponse.status_code, 400)
        # Rien n'a été réservé : la comptabilité est intacte.
        self.assertEqual(len(budget_assistant._messages_globaux), 0)

    def test_une_question_trop_longue_ne_coute_aucun_credit(self):
        trop = "a" * (noyau.LONGUEUR_MAX_QUESTION + 1)
        with mock.patch.dict("os.environ", ENV_CONFIGURE):
            reponse = _client().post("/api/assistant", json={"question": trop})
        self.assertEqual(reponse.status_code, 400)
        self.assertEqual(len(budget_assistant._messages_globaux), 0)

    def test_lassistant_ferme_ne_consomme_rien_et_le_DIT(self):
        with mock.patch.dict("os.environ", {**ENV_CONFIGURE,
                                            "ASSISTANT_ACTIF": "false"}):
            reponse = _client().post("/api/assistant", json={"question": "q"})
        self.assertEqual(reponse.status_code, 503)
        self.assertEqual(len(budget_assistant._messages_globaux), 0)

    def test_sans_cle_de_modele_cest_503_et_le_message_ne_NOMME_aucune_valeur(self):
        """Une configuration absente n'est pas une panne, et le message doit
        dire lequel des deux — le remède n'est pas le même. Il ne doit en
        revanche jamais citer le contenu d'une variable."""
        with mock.patch.dict("os.environ",
                             {**ENV_MEMOIRE,
                              "ASSISTANT_API_KEY": "", "GOOGLE_API_KEY": ""}):
            reponse = _client().post("/api/assistant", json={"question": "q"})
        self.assertEqual(reponse.status_code, 503)
        self.assertNotIn("cle-de-test", reponse.text)


class TestLeCorpsEstBORNE(unittest.TestCase):
    def setUp(self):
        budget_assistant._reinitialiser()

    def test_une_cle_inconnue_est_refusee_et_pas_ignoree(self):
        """`extra="forbid"` : un champ mal orthographié qui passerait en
        silence ferait croire à un contexte transmis qui ne l'est pas."""
        with mock.patch.dict("os.environ", ENV_CONFIGURE):
            reponse = _client().post(
                "/api/assistant",
                json={"question": "q", "portefeuile": {"allocation": {}}})
        self.assertEqual(reponse.status_code, 400)

    def test_un_poids_hors_de_zero_un_est_refuse(self):
        with mock.patch.dict("os.environ", ENV_CONFIGURE):
            reponse = _client().post("/api/assistant", json={
                "question": "q",
                "portefeuille": {"allocation": {"BTC-USD": 12.0}}})
        self.assertEqual(reponse.status_code, 400)
        self.assertEqual(len(budget_assistant._messages_globaux), 0)

    def test_un_poids_non_fini_est_refuse(self):
        """Même famille que `capital=NaN` sur `/api/recommend` : une valeur non
        finie doit tomber à la frontière, pas au fond du formatage."""
        with mock.patch.dict("os.environ", ENV_CONFIGURE):
            reponse = _client().post(
                "/api/assistant",
                data='{"question":"q","portefeuille":{"allocation":{"BTC-USD":NaN}}}',
                headers={"Content-Type": "application/json"})
        self.assertEqual(reponse.status_code, 400)

    def test_trop_de_PREFERENCES_est_refuse(self):
        """⚠️ `exclus` portait sa borne, `poids_min`/`poids_max` non. Ces clés
        entrent DIRECTEMENT dans l'invite : un corps au plafond de 64 Ko porte
        quelques milliers d'entrées, donc une invite payée sur le quota du
        propriétaire. Trouvé en relisant la route, pas par un écran."""
        gros = {f"A{i}": 0.001 for i in range(200)}
        with mock.patch.dict("os.environ", ENV_CONFIGURE):
            reponse = _client().post(
                "/api/assistant",
                json={"question": "q", "preferences": {"poids_min": gros}})
        self.assertEqual(reponse.status_code, 400)
        self.assertEqual(len(budget_assistant._messages_globaux), 0)

    def test_trop_dactifs_est_refuse(self):
        gros = {f"A{i}": 0.001 for i in range(200)}
        with mock.patch.dict("os.environ", ENV_CONFIGURE):
            reponse = _client().post(
                "/api/assistant",
                json={"question": "q", "portefeuille": {"allocation": gros}})
        self.assertEqual(reponse.status_code, 400)


class TestLeBudgetMordEtRembourse(unittest.TestCase):
    def setUp(self):
        budget_assistant._reinitialiser()

    def test_le_plafond_par_utilisateur_rend_429_avec_un_delai(self):
        env = {**ENV_CONFIGURE,
               "ASSISTANT_MESSAGES_PAR_UTILISATEUR": "2",
               "ASSISTANT_MESSAGES_GLOBAUX": "99",
               "ASSISTANT_ATTENTE_SECONDES": "0"}
        with mock.patch.dict("os.environ", env), \
             mock.patch.object(noyau, "repondre", return_value="ok"):
            client = _client()
            codes = [client.post("/api/assistant",
                                 json={"question": f"q{i}"}).status_code
                     for i in range(3)]
            derniere = client.post("/api/assistant", json={"question": "q"})
        self.assertEqual(codes[:2], [200, 200])
        self.assertEqual(derniere.status_code, 429)
        # ⚠️ L'en-tête, pas seulement le corps : un client qui sait le lire
        # attend le bon délai au lieu de réessayer au hasard.
        self.assertIn("Retry-After", derniere.headers)
        self.assertGreater(int(derniere.headers["Retry-After"]), 0)

    def test_une_panne_du_modele_REND_le_credit(self):
        """Faire payer à l'utilisateur une panne qui n'est pas la sienne se
        remarque tout de suite sur un budget de cinq questions par jour."""
        env = {**ENV_CONFIGURE, "ASSISTANT_ATTENTE_SECONDES": "0"}
        with mock.patch.dict("os.environ", env), \
             mock.patch.object(noyau, "repondre",
                               side_effect=noyau.AssistantIndisponible("x")):
            reponse = _client().post("/api/assistant", json={"question": "q"})
        self.assertEqual(reponse.status_code, 503)
        self.assertEqual(len(budget_assistant._messages_globaux), 0)

    def test_la_panne_du_modele_ne_FUITE_pas_sa_cause_technique(self):
        env = {**ENV_CONFIGURE, "ASSISTANT_ATTENTE_SECONDES": "0"}
        secret = "quota exceeded for model gemini-3.5-flash-lite key=AIzaSy"
        with mock.patch.dict("os.environ", env), \
             mock.patch.object(noyau, "repondre",
                               side_effect=noyau.AssistantIndisponible(secret)):
            reponse = _client().post("/api/assistant", json={"question": "q"})
        self.assertNotIn("AIzaSy", reponse.text)
        self.assertNotIn("gemini", reponse.text.lower())

    def test_une_reponse_produite_porte_son_avertissement(self):
        """« Les chiffres ne viennent pas du modèle » est une affirmation de
        PRODUIT : elle vient du serveur, pas d'un composant React, pour changer
        au même endroit que le code qui la rend vraie."""
        env = {**ENV_CONFIGURE, "ASSISTANT_ATTENTE_SECONDES": "0"}
        with mock.patch.dict("os.environ", env), \
             mock.patch.object(noyau, "repondre", return_value="Voici."):
            reponse = _client().post("/api/assistant", json={"question": "q"})
        corps = reponse.json()
        self.assertEqual(corps["reponse"], "Voici.")
        self.assertIn("computed by the engine", corps["avertissement"])


class TestLeContexteVientDeLECRAN(unittest.TestCase):
    def setUp(self):
        budget_assistant._reinitialiser()

    def test_le_portefeuille_envoye_atteint_le_contexte(self):
        """Le contexte décrit ce que l'utilisateur REGARDE — souvent une
        recommandation fraîche que personne n'a encore sauvegardée. Un serveur
        qui relirait la dernière version en base expliquerait un AUTRE
        portefeuille, sans que rien ne le signale."""
        capture = {}

        def faux(question, contexte):
            capture["contexte"] = contexte
            return "ok"

        env = {**ENV_CONFIGURE, "ASSISTANT_ATTENTE_SECONDES": "0"}
        with mock.patch.dict("os.environ", env), \
             mock.patch.object(noyau, "repondre", side_effect=faux):
            _client().post("/api/assistant", json={
                "question": "why?",
                "portefeuille": {"allocation": {"BTC-USD": 0.57},
                                 "market_date": "2026-08-11"},
                "preferences": {"exclus": ["USDT-USD"]}})
        self.assertIn("BTC-USD", capture["contexte"])
        self.assertIn("2026-08-11", capture["contexte"])
        self.assertIn("USDT-USD", capture["contexte"])

    def test_lidentifiant_de_lutilisateur_nentre_PAS_dans_linvite(self):
        """Il sert de clé de comptage, pas de donnée de contexte. L'envoyer au
        modèle serait une information personnelle transmise pour rien."""
        capture = {}

        def faux(question, contexte):
            capture["contexte"] = contexte
            return "ok"

        env = {**ENV_CONFIGURE, "ASSISTANT_ATTENTE_SECONDES": "0"}
        with mock.patch.dict("os.environ", env), \
             mock.patch.object(noyau, "repondre", side_effect=faux):
            _client().post("/api/assistant", json={"question": "q"})
        self.assertNotIn(UTILISATEUR.id, capture["contexte"])
        self.assertNotIn(UTILISATEUR.email, capture["contexte"])


class TestLeContratServiDepuisLaSource(unittest.TestCase):
    def test_les_nombres_annonces_sont_ceux_qui_sappliquent(self):
        """Une interface qui écrirait « 5 questions par jour » en dur
        divergerait au premier réglage de la variable."""
        with mock.patch.dict("os.environ",
                             {**ENV_CONFIGURE,
                              "ASSISTANT_MESSAGES_PAR_UTILISATEUR": "3"}):
            corps = _client().get("/api/assistant").json()
        self.assertEqual(corps["messages_par_utilisateur"], 3)
        self.assertTrue(corps["configure"])
        self.assertEqual(corps["longueur_max_question"],
                         noyau.LONGUEUR_MAX_QUESTION)

    def test_actif_et_configure_sont_DEUX_faits(self):
        """Les confondre produirait un message faux : « le propriétaire a
        fermé l'assistant » n'a pas le même remède que « aucune clé n'est
        posée »."""
        with mock.patch.dict("os.environ",
                             {**ENV_MEMOIRE, "ASSISTANT_ACTIF": "false",
                              "ASSISTANT_API_KEY": "x", "GOOGLE_API_KEY": ""}):
            corps = _client().get("/api/assistant").json()
        self.assertFalse(corps["actif"])
        self.assertTrue(corps["configure"])

    def test_la_route_est_sous_le_limiteur_de_debit(self):
        """Elle dépense un appel de modèle par requête. Son budget propre est
        la borne qui compte ; le limiteur coupe le martèlement AVANT qu'il ne
        coûte une vérification de jeton et un aller-retour Postgres."""
        self.assertIn("/api/assistant", ROUTES_LIMITEES)


class TestLIdentiteNeQuittePasLeProcessusEnCLAIR(unittest.TestCase):
    """⚠️ Le défaut corrigé ici était en PRODUCTION depuis le budget partagé.

    La colonne s'appelle `client_hash` et son commentaire promet « une
    empreinte, JAMAIS l'adresse » — l'appelant y écrivait l'adresse en clair.
    Un compteur de budget était devenu un journal de visites persistant, et
    trois affirmations du dépôt étaient fausses en même temps.
    """

    def setUp(self):
        budget_assistant._reinitialiser()

    def test_lempreinte_ne_contient_pas_lidentite(self):
        with mock.patch.dict("os.environ", {"SUPABASE_SERVICE_KEY": "secret"}):
            empreinte = budget_partage.empreinte("203.0.113.7")
        self.assertNotIn("203.0.113", empreinte)
        self.assertNotIn("secret", empreinte)

    def test_deux_identites_donnent_deux_empreintes(self):
        """Sinon tous les visiteurs partageraient un seul budget — un déni de
        service pour tout le monde dès le premier message."""
        with mock.patch.dict("os.environ", {"SUPABASE_SERVICE_KEY": "secret"}):
            self.assertNotEqual(budget_partage.empreinte("a"),
                                budget_partage.empreinte("b"))
            self.assertEqual(budget_partage.empreinte("a"),
                             budget_partage.empreinte("a"))

    def test_la_cle_du_serveur_change_lempreinte(self):
        """C'est ce qui rend le condensat irréversible : il n'y a que 2³²
        adresses IPv4, donc un `sha256` nu se retourne par force brute en
        quelques minutes et ne protégerait rien."""
        with mock.patch.dict("os.environ", {"SUPABASE_SERVICE_KEY": "un"}):
            a = budget_partage.empreinte("203.0.113.7")
        with mock.patch.dict("os.environ", {"SUPABASE_SERVICE_KEY": "deux"}):
            b = budget_partage.empreinte("203.0.113.7")
        self.assertNotEqual(a, b)

    def test_sans_cle_lempreinte_LEVE_au_lieu_de_tout_confondre(self):
        """Une clé vide rendrait un HMAC calculable mais identique pour
        personne — non : identique pour PERSONNE serait acceptable, le vrai
        risque est l'usage par mégarde sur le chemin mémoire, où la fonction
        n'a rien à faire. On lève plutôt que de rendre une valeur qui aurait
        l'air correcte."""
        with mock.patch.dict("os.environ", {"SUPABASE_SERVICE_KEY": ""}):
            with self.assertRaises(budget_partage.BudgetIndisponible):
                budget_partage.empreinte("203.0.113.7")

    def test_ce_qui_part_vers_la_base_est_lempreinte_pas_lidentifiant(self):
        """Le contrôle qui compte : on intercepte l'appel RPC et on lit ce
        qu'il transporte réellement."""
        envoye = {}

        def faux_appeler(fonction, corps):
            envoye.update(corps)
            return {"refus": None}

        env = {"SUPABASE_URL": "https://exemple.supabase.co",
               "SUPABASE_SERVICE_KEY": "secret"}
        with mock.patch.dict("os.environ", env), \
             mock.patch.object(budget_partage, "_appeler", faux_appeler):
            budget_assistant.refus_ou_reservation(UTILISATEUR.id)
        self.assertNotEqual(envoye["empreinte_client"], UTILISATEUR.id)
        self.assertNotIn(UTILISATEUR.id, str(envoye))

    def test_lassistant_et_la_demo_nappellent_PAS_le_meme_compteur(self):
        """Deux ressources de coûts très différents — 20 appels de modèle
        contre 1. Les faire partager un plafond rendrait les deux
        ininterprétables : six messages de chat fermeraient la démo."""
        from backend.service import demo_publique

        vus = []

        def faux_appeler(fonction, corps):
            vus.append(fonction)
            return {"refus": None}

        env = {"SUPABASE_URL": "https://exemple.supabase.co",
               "SUPABASE_SERVICE_KEY": "secret"}
        with mock.patch.dict("os.environ", env), \
             mock.patch.object(budget_partage, "_appeler", faux_appeler):
            budget_assistant.refus_ou_reservation("u")
            demo_publique.refus_ou_reservation("1.2.3.4")
        self.assertEqual(len(set(vus)), 2, f"un seul compteur pour deux: {vus}")


class TestUnePanneDuBudgetREFUSE(unittest.TestCase):
    """Le défaut sûr penche du côté du refus, et ne retombe PAS en mémoire."""

    def setUp(self):
        budget_assistant._reinitialiser()

    def test_supabase_muet_refuse_le_message(self):
        def tombe(fonction, corps):
            raise budget_partage.BudgetIndisponible("réseau")

        env = {"SUPABASE_URL": "https://exemple.supabase.co",
               "SUPABASE_SERVICE_KEY": "secret"}
        with mock.patch.dict("os.environ", env), \
             mock.patch.object(budget_partage, "_appeler", tombe):
            refus = budget_assistant.refus_ou_reservation("u")
        self.assertIsNotNone(refus)
        # ⚠️ Et surtout : les compteurs mémoire n'ont PAS pris le relais. Ils
        # rouvriraient exactement la faille que le compteur partagé ferme.
        self.assertEqual(len(budget_assistant._messages_globaux), 0)


class TestLeBudgetEnMemoire(unittest.TestCase):
    """Le mode local : sans Supabase, le comportement historique s'applique."""

    def setUp(self):
        budget_assistant._reinitialiser()

    def test_le_budget_GLOBAL_se_verifie_avant_celui_de_lutilisateur(self):
        """C'est la borne qu'aucune création de compte ne contourne."""
        env = {"ASSISTANT_MESSAGES_GLOBAUX": "1",
               "ASSISTANT_MESSAGES_PAR_UTILISATEUR": "99",
               "ASSISTANT_ATTENTE_SECONDES": "1",
               "SUPABASE_URL": "", "SUPABASE_SERVICE_KEY": ""}
        with mock.patch.dict("os.environ", env):
            self.assertIsNone(budget_assistant.refus_ou_reservation("alice"))
            refus = budget_assistant.refus_ou_reservation("bob")
        self.assertIsNotNone(refus)
        self.assertIn("daily budget", refus[0])

    def test_lattente_entre_deux_messages_est_tenue(self):
        env = {"ASSISTANT_ATTENTE_SECONDES": "600",
               "SUPABASE_URL": "", "SUPABASE_SERVICE_KEY": ""}
        with mock.patch.dict("os.environ", env):
            self.assertIsNone(budget_assistant.refus_ou_reservation("alice"))
            refus = budget_assistant.refus_ou_reservation("alice")
        self.assertIsNotNone(refus)
        self.assertIn("wait", refus[0].lower())

    def test_annuler_rend_les_DEUX_comptabilites(self):
        """Oublier le budget global ferait qu'une panne de fournisseur épuise
        l'assistant pour tout le monde sans qu'une réponse ait été produite."""
        env = {"ASSISTANT_ATTENTE_SECONDES": "1",
               "SUPABASE_URL": "", "SUPABASE_SERVICE_KEY": ""}
        with mock.patch.dict("os.environ", env):
            budget_assistant.refus_ou_reservation("alice")
            self.assertEqual(len(budget_assistant._messages_globaux), 1)
            budget_assistant.annuler("alice")
        self.assertEqual(len(budget_assistant._messages_globaux), 0)
        self.assertEqual(len(budget_assistant._messages["alice"]), 0)

    def test_le_plafond_par_defaut_reste_sous_celui_du_FOURNISSEUR(self):
        """⚠️ Contrôle ARITHMÉTIQUE, et la borne est MESURÉE, pas supposée.

        La première version épinglait 20 — le chiffre documenté pour « le
        palier gratuit », qui ne vaut en réalité que pour les Flash PLEINS.
        Relevé sur la page de limites d'AI Studio (2026-08-12) : les Flash
        LITE servent 500 requêtes/jour, et l'assistant tourne sur
        3.5-flash-lite, où la chaîne d'agents ne prend que ~18 appels/jour au
        budget de démo plein. Le plafond doit laisser cette marge : au-dessus,
        les messages partiraient puis reviendraient en erreur de quota, et
        l'utilisateur verrait une panne là où il y a une limite connue."""
        PLAFOND_FOURNISSEUR_FLASH_LITE = 500
        MARGE_CHAINE_DAGENTS = 60  # pic mesuré 53/jour, arrondi au-dessus
        self.assertLessEqual(
            budget_assistant.DEFAUT_GLOBAL,
            PLAFOND_FOURNISSEUR_FLASH_LITE - MARGE_CHAINE_DAGENTS)
        self.assertLess(budget_assistant.DEFAUT_PAR_UTILISATEUR,
                        budget_assistant.DEFAUT_GLOBAL)


class TestLaCleDuModelePeutEtreISOLEE(unittest.TestCase):
    """⚠️ La collision de quota, et le moyen de la fermer.

    Les cinq modèles du palier gratuit sont TOUS employés par la chaîne
    d'agents. Un assistant branché sur `GOOGLE_API_KEY` prend donc ses appels
    dans le budget de la chaîne, et dix questions de chat font perdre des
    lancements à la démo publique sans que rien ne l'explique à l'écran.
    """

    def test_assistant_api_key_prime_sur_google_api_key(self):
        with mock.patch.dict("os.environ", {"ASSISTANT_API_KEY": "propre",
                                            "GOOGLE_API_KEY": "partagee"}):
            self.assertEqual(noyau._cle(), "propre")

    def test_sans_cle_dediee_on_retombe_sur_celle_du_projet(self):
        """Le produit doit fonctionner sans configuration supplémentaire ;
        l'isolation des quotas est une amélioration, pas un prérequis."""
        with mock.patch.dict("os.environ", {"ASSISTANT_API_KEY": "",
                                            "GOOGLE_API_KEY": "partagee"}):
            self.assertEqual(noyau._cle(), "partagee")

    def test_le_modele_de_lassistant_nest_pas_ecrit_en_dur_dans_la_route(self):
        """Le choix de modèle vit dans `service/assistant.py`. Une seconde
        mention dans la route donnerait deux vérités sur le même réglage."""
        import inspect

        from backend.service.routes import assistant as route
        self.assertNotIn("gemini", inspect.getsource(route).lower())


if __name__ == "__main__":
    unittest.main()
