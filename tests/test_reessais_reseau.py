"""Le réessai réseau de `noyau/sources.py` — transitoire seulement, jamais un repli.

Le coût qui a motivé le correctif est OPÉRATIONNEL, constaté le 2026-08-11 sur
la démo publique : un « Read timed out » de CoinGecko fait échouer la course
entière à la collecte — zéro appel de modèle consommé, mais un créneau du
budget global décompté. Un hoquet du palier gratuit valait un sixième du
budget quotidien.

Ce que ces tests protègent n'est pas « ça réessaie » : ce sont les BORNES du
réessai, celles qui font qu'il ne devient jamais un contournement du mode
strict —

  - seules les pannes RÉSEAU (Timeout, ConnectionError) sont réessayées ;
  - un statut HTTP n'est JAMAIS réessayé : un 401 (clé fausse) doit échouer
    immédiatement, et marteler un 429 aggraverait ce qu'il signale ;
  - après épuisement, l'exception D'ORIGINE se propage — une source
    indisponible lève, jamais une valeur de repli.

Aucun accès réseau : `requests.get` est remplacé, et les attentes sont mises
à zéro — personne ne dort 7 secondes dans une suite de 15.
"""

import re
import unittest
from unittest import mock

import requests

from backend.noyau import sources


class TestReessaisReseau(unittest.TestCase):
    def setUp(self):
        # Les attentes réelles (2 s, 5 s) n'ont rien à faire dans une suite
        # de tests ; on garde la STRUCTURE (une attente entre tentatives),
        # pas la durée.
        patcheur = mock.patch.object(sources.time, "sleep")
        self.sommeil = patcheur.start()
        self.addCleanup(patcheur.stop)

    def test_une_panne_transitoire_est_reessayee_puis_reussit(self):
        reponse = mock.Mock(name="reponse")
        with mock.patch.object(
            sources.requests, "get",
            side_effect=[requests.exceptions.Timeout("read timeout"), reponse],
        ) as get:
            resultat = sources._get_avec_reessais("https://api.coingecko.com/x")
        self.assertIs(resultat, reponse)
        self.assertEqual(get.call_count, 2)
        self.assertEqual(self.sommeil.call_count, 1)

    def test_lepuisement_propage_lexception_dorigine(self):
        """Le mode strict est INTACT : après les réessais, la panne lève —
        jamais une valeur de repli, jamais une exception maquillée."""
        with mock.patch.object(
            sources.requests, "get",
            side_effect=requests.exceptions.Timeout("read timeout"),
        ) as get:
            with self.assertRaises(requests.exceptions.Timeout):
                sources._get_avec_reessais("https://api.coingecko.com/x")
        self.assertEqual(get.call_count, sources.REESSAIS_RESEAU)
        # ⚠️ Les valeurs comptent : sans ce contrôle,
        # `ATTENTES_REESSAI_S = (600.0, 600.0)` passait au vert — un réessai
        # qui bloque dix minutes n'est plus un réessai. Depuis le jitter,
        # l'attente n'est plus la borne mais un tirage DANS [0, borne] : on
        # vérifie donc l'encadrement, et le plafond sur la somme des BORNES,
        # qui reste la propriété protégée.
        attentes = [a.args[0] for a in self.sommeil.call_args_list]
        self.assertEqual(len(attentes), len(sources.ATTENTES_REESSAI_S))
        for observee, borne in zip(attentes, sources.ATTENTES_REESSAI_S, strict=True):
            with self.subTest(borne=borne):
                self.assertGreaterEqual(observee, 0.0)
                self.assertLessEqual(observee, borne)
        self.assertLess(sum(sources.ATTENTES_REESSAI_S), 15.0)
        # Les bornes ESCALADENT : une seconde tentative ne doit pas repartir
        # aussi vite que la première.
        self.assertLess(sources.ATTENTES_REESSAI_S[0], sources.ATTENTES_REESSAI_S[1])

    def test_les_attentes_sont_ETALEES_jamais_synchronisees(self):
        """⚠️ **Le jitter est ce qui empêche la vague.** Sans lui, N clients qui
        essuient la même panne repartent EXACTEMENT en même temps : la source,
        déjà en difficulté, reçoit une seconde rafale synchronisée deux
        secondes plus tard. C'est le troupeau tonnant, et il transforme un
        hoquet en panne.

        Le contrôle est statistique par nécessité — un tirage peut tomber
        n'importe où — mais il ne peut pas être satisfait par une constante :
        vingt clients qui attendent tous la même durée rendent UNE valeur
        distincte, et l'assertion tombe."""
        observees = []
        for _ in range(20):
            self.sommeil.reset_mock()
            with mock.patch.object(
                sources.requests, "get",
                side_effect=requests.exceptions.Timeout("t"),
            ):
                with self.assertRaises(requests.exceptions.Timeout):
                    sources._get_avec_reessais("https://x/y")
            observees.append(self.sommeil.call_args_list[0].args[0])
        self.assertGreater(len(set(observees)), 10,
                           "les départs sont synchronisés : aucun étalement.")
        # …et l'étalement reste DANS la borne : un jitter qui dépasserait
        # l'attente nominale rallongerait la panne au lieu de l'étaler.
        self.assertLessEqual(max(observees), sources.ATTENTES_REESSAI_S[0])
        self.assertGreaterEqual(min(observees), 0.0)

    def test_une_connexion_refusee_est_aussi_transitoire(self):
        reponse = mock.Mock(name="reponse")
        with mock.patch.object(
            sources.requests, "get",
            side_effect=[requests.exceptions.ConnectionError("reset"), reponse],
        ) as get:
            self.assertIs(sources._get_avec_reessais("https://x"), reponse)
        self.assertEqual(get.call_count, 2)

    def test_un_statut_HTTP_nest_JAMAIS_reessaye(self):
        """La borne qui compte le plus : un 401 (clé fausse) doit échouer au
        premier essai, et marteler un 429 aggraverait exactement ce qu'il
        signale. Le helper rend la réponse telle quelle — `raise_for_status`
        reste chez l'appelant."""
        reponse_401 = mock.Mock(name="reponse", status_code=401)
        with mock.patch.object(
            sources.requests, "get", return_value=reponse_401,
        ) as get:
            resultat = sources._get_avec_reessais("https://api.coingecko.com/x")
        self.assertIs(resultat, reponse_401)
        self.assertEqual(get.call_count, 1)
        self.sommeil.assert_not_called()

    def test_un_certificat_refuse_leve_IMMEDIATEMENT(self):
        """`SSLError` et `ProxyError` héritent de `ConnectionError` : sans
        exclusion explicite elles seraient réessayées. Attendre ne répare
        jamais un certificat — et un certificat refusé peut être un signal de
        sécurité, pas un hoquet."""
        for classe in (requests.exceptions.SSLError,
                       requests.exceptions.ProxyError):
            with self.subTest(classe=classe.__name__):
                with mock.patch.object(
                    sources.requests, "get", side_effect=classe("bad cert"),
                ) as get:
                    with self.assertRaises(classe):
                        sources._get_avec_reessais("https://x/y")
                self.assertEqual(get.call_count, 1)

    def test_le_journal_ne_leve_JAMAIS_sur_une_url_courte(self):
        """⚠️ `url.split('/')[2]` lève `IndexError` sur une URL courte —
        levée DANS le bloc `except`, elle REMPLACERAIT l'exception réseau
        d'origine. Trouvé en revue adverse, pas à l'écriture."""
        with mock.patch.object(
            sources.requests, "get",
            side_effect=requests.exceptions.Timeout("t"),
        ):
            with self.assertRaises(requests.exceptions.Timeout):
                sources._get_avec_reessais("data")

    def test_une_erreur_NON_reseau_nest_pas_avalee(self):
        """`ValueError`, `KeyError`… ne sont pas des pannes transitoires : les
        réessayer masquerait un vrai défaut de code derrière trois tentatives
        et sept secondes d'attente."""
        with mock.patch.object(
            sources.requests, "get", side_effect=ValueError("bug réel"),
        ) as get:
            with self.assertRaises(ValueError):
                sources._get_avec_reessais("https://x")
        self.assertEqual(get.call_count, 1)

    def test_les_DEUX_fetchers_coingecko_passent_par_le_helper(self):
        """Un réessai écrit mais non branché est le mode de panne le plus
        discret : tout compile, et le prochain hoquet re-coûte un créneau."""
        import inspect

        for fonction in (sources.fetch_market_caps_coingecko,
                         sources.fetch_market_caps_coingecko_historical):
            with self.subTest(fonction=fonction.__name__):
                # Hors commentaires ET docstring : la règle du dépôt, payée
                # trois fois — un commentaire qui CITE `requests.get(` pour
                # expliquer pourquoi on ne l'emploie plus ferait échouer ce
                # test sur du code parfaitement correct.
                code = inspect.getsource(fonction)
                code = re.sub(r'"""..*?"""', " ", code, flags=re.DOTALL)
                code = re.sub(r"^\s*#.*$", " ", code, flags=re.MULTILINE)
                self.assertIn("_get_avec_reessais(", code)
                self.assertNotIn("requests.get(", code)
                # Et le statut HTTP reste jugé par l'APPELANT : le helper ne
                # réessaie pas les 4xx/5xx, encore faut-il que quelqu'un les
                # regarde.
                self.assertIn("raise_for_status", code)


if __name__ == "__main__":
    unittest.main()
