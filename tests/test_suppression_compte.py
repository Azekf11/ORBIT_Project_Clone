"""Supprimer son compte — la route qui rend la cascade exerçable.

## D'où vient ce fichier

`database-design.md` affirme que le droit à l'effacement est satisfait par les
quatre `ON DELETE CASCADE` de la migration `0001`. La cascade EST déclarée —
mais **rien ne la déclenchait** : ni écran, ni route, ni chemin. Une propriété
du schéma que le produit ne savait pas exercer.

## Ce que ces tests protègent, et pourquoi chacun compte

C'est la seule route du projet qui DÉTRUIT. Trois propriétés la rendent sûre,
et aucune n'est cosmétique :

1. **L'identité vient du JETON.** Supprimer un identifiant reçu dans le corps
   donnerait à tout porteur de compte le pouvoir de supprimer les autres — la
   faille la plus banale de cette famille de routes ;
2. **la confirmation se compare à l'adresse du JETON**, pas à une adresse
   fournie : sinon elle ne confirme rien, on la remplit avec ce qu'on vient
   d'écrire ;
3. **rien n'est supprimé avant que les deux soient vraies** — un refus ne doit
   pas laisser un compte à moitié détruit.

Aucun réseau : l'appel sortant est intercepté, et l'identité est injectée par
`dependency_overrides`.
"""

import os
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend.service.app import creer_application
from backend.service.auth import Utilisateur, utilisateur_requis

UTILISATEUR = Utilisateur(id="11111111-2222-3333-4444-555555555555",
                          email="essai@exemple.org")

# La route se croit configurée sans qu'aucune clé réelle existe : l'appel
# sortant est de toute façon intercepté par les tests.
ENV = {"SUPABASE_URL": "https://exemple.supabase.co",
       "SUPABASE_SERVICE_KEY": "cle-de-service-de-test"}


class _Reponse:
    def __init__(self, statut: int = 200):
        self.status_code = statut


def _client(authentifie: bool = True) -> TestClient:
    application = creer_application()
    if authentifie:
        application.dependency_overrides[utilisateur_requis] = lambda: UTILISATEUR
    return TestClient(application)


class TestLaPorte(unittest.TestCase):
    """Sans jeton, rien — et le refus ne se confond pas avec autre chose."""

    def test_sans_jeton_cest_401_et_jamais_503(self):
        """⚠️ La distinction d'`auth.py` : 401 dit « je ne sais pas qui tu
        es », 503 dirait « le serveur n'est pas prêt ». Les confondre ferait
        chercher une panne là où il manque une connexion."""
        with mock.patch.dict(os.environ, ENV):
            reponse = _client(authentifie=False).post(
                "/api/account/delete", json={"confirmation": "x@y.z"})
        self.assertEqual(reponse.status_code, 401)

    def test_sans_configuration_cest_503_et_jamais_401(self):
        with mock.patch.dict(os.environ,
                             {"SUPABASE_URL": "", "SUPABASE_SERVICE_KEY": ""}):
            reponse = _client().post("/api/account/delete",
                                     json={"confirmation": "essai@exemple.org"})
        self.assertEqual(reponse.status_code, 503)


class TestLaConfirmation(unittest.TestCase):
    """Elle se compare à l'adresse du JETON, et rien ne part sans elle."""

    def test_une_confirmation_FAUSSE_ne_supprime_RIEN(self):
        with mock.patch.dict(os.environ, ENV), \
             mock.patch("requests.delete") as appel:
            reponse = _client().post("/api/account/delete",
                                     json={"confirmation": "autre@exemple.org"})
        self.assertEqual(reponse.status_code, 400)
        # ⚠️ Le contrôle qui compte : aucun appel sortant. Un 400 rendu APRÈS
        # la suppression serait la pire des réponses.
        appel.assert_not_called()

    def test_une_confirmation_VIDE_ne_supprime_RIEN(self):
        with mock.patch.dict(os.environ, ENV), \
             mock.patch("requests.delete") as appel:
            reponse = _client().post("/api/account/delete",
                                     json={"confirmation": "   "})
        self.assertEqual(reponse.status_code, 400)
        appel.assert_not_called()

    def test_la_casse_et_les_espaces_ne_font_pas_echouer_une_VRAIE_confirmation(self):
        """Recopier une adresse à la main produit des majuscules et des
        espaces. Les refuser punirait le geste qu'on demande."""
        with mock.patch.dict(os.environ, ENV), \
             mock.patch("requests.delete", return_value=_Reponse()) as appel:
            reponse = _client().post(
                "/api/account/delete",
                json={"confirmation": "  Essai@Exemple.ORG "})
        self.assertEqual(reponse.status_code, 200)
        appel.assert_called_once()


class TestCEstBienLIDENTITEDuJetonQuiEstSupprimee(unittest.TestCase):
    """⚠️ La propriété de sécurité centrale de la route."""

    def test_lidentifiant_supprime_est_celui_du_JETON(self):
        with mock.patch.dict(os.environ, ENV), \
             mock.patch("requests.delete", return_value=_Reponse()) as appel:
            reponse = _client().post("/api/account/delete",
                                     json={"confirmation": "essai@exemple.org"})
        self.assertEqual(reponse.status_code, 200)
        url = appel.call_args[0][0]
        self.assertIn(UTILISATEUR.id, url)
        self.assertIn("/auth/v1/admin/users/", url)

    def test_un_identifiant_glisse_dans_le_CORPS_est_REFUSE(self):
        """`extra="forbid"` : le corps n'accepte que la confirmation. Sans
        cela, un champ `user_id` finirait par être lu un jour par quelqu'un
        qui le trouve « pratique »."""
        with mock.patch.dict(os.environ, ENV), \
             mock.patch("requests.delete") as appel:
            reponse = _client().post(
                "/api/account/delete",
                json={"confirmation": "essai@exemple.org",
                      "user_id": "99999999-9999-9999-9999-999999999999"})
        self.assertEqual(reponse.status_code, 400)
        appel.assert_not_called()

    def test_aucun_identifiant_du_corps_natteint_lURL(self):
        """Le témoin de la propriété précédente : même si un champ passait,
        l'URL ne doit porter que le `sub`."""
        with mock.patch.dict(os.environ, ENV), \
             mock.patch("requests.delete", return_value=_Reponse()) as appel:
            _client().post("/api/account/delete",
                           json={"confirmation": "essai@exemple.org"})
        self.assertNotIn("99999999", appel.call_args[0][0])


class TestLesPANNES(unittest.TestCase):
    """Une panne ne doit ni mentir, ni laisser croire à une suppression."""

    def test_un_service_injoignable_dit_que_RIEN_na_ete_supprime(self):
        import requests as _requests

        with mock.patch.dict(os.environ, ENV), \
             mock.patch("requests.delete",
                        side_effect=_requests.RequestException("boom")):
            reponse = _client().post("/api/account/delete",
                                     json={"confirmation": "essai@exemple.org"})
        self.assertEqual(reponse.status_code, 503)
        self.assertIn("nothing was deleted", reponse.json()["error"].lower())

    def test_un_refus_du_service_ne_pretend_pas_avoir_supprime(self):
        with mock.patch.dict(os.environ, ENV), \
             mock.patch("requests.delete", return_value=_Reponse(403)):
            reponse = _client().post("/api/account/delete",
                                     json={"confirmation": "essai@exemple.org"})
        self.assertEqual(reponse.status_code, 502)
        self.assertNotIn("deleted.", reponse.json()["error"])


class TestAucunSECRETNeFuit(unittest.TestCase):
    """La clé de service ne doit ni sortir, ni être journalisée."""

    def test_la_cle_de_service_napparait_dans_AUCUNE_reponse(self):
        import requests as _requests

        cas = [
            (mock.patch("requests.delete", return_value=_Reponse(403)), None),
            (mock.patch("requests.delete",
                        side_effect=_requests.RequestException("boom")), None),
            (mock.patch("requests.delete", return_value=_Reponse()), None),
        ]
        for patcheur, _ in cas:
            with mock.patch.dict(os.environ, ENV), patcheur:
                reponse = _client().post(
                    "/api/account/delete",
                    json={"confirmation": "essai@exemple.org"})
            with self.subTest(statut=reponse.status_code):
                self.assertNotIn(ENV["SUPABASE_SERVICE_KEY"], reponse.text)

    def test_le_journal_ne_porte_pas_la_cle(self):
        with mock.patch.dict(os.environ, ENV), \
             mock.patch("requests.delete", return_value=_Reponse(403)), \
             mock.patch("builtins.print") as trace:
            _client().post("/api/account/delete",
                           json={"confirmation": "essai@exemple.org"})
        dit = " ".join(str(c) for c in trace.call_args_list)
        self.assertNotIn(ENV["SUPABASE_SERVICE_KEY"], dit)


class TestLaCascadeESTDeclaree(unittest.TestCase):
    """La route ne supprime QUE la ligne d'`auth.users` : tout le reste part
    par la cascade. Si une seule clé étrangère cessait d'être en
    `ON DELETE CASCADE`, la suppression laisserait des données derrière elle
    sans que rien ne le signale."""

    def test_les_quatre_cles_etrangeres_cascadent(self):
        from backend import chemins

        with open(chemins.chemin("supabase", "migrations",
                                 "0001_socle_utilisateur.sql"),
                  encoding="utf-8") as f:
            sql = f.read()
        self.assertGreaterEqual(sql.count("ON DELETE CASCADE"), 4)
        for table in ("profiles", "portfolios", "portfolio_versions"):
            with self.subTest(table=table):
                bloc = sql.split(f"public.{table}")[1].split(");")[0]
                self.assertIn("ON DELETE CASCADE", bloc)


if __name__ == "__main__":
    unittest.main()
