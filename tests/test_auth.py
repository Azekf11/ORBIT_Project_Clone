"""La vérification d'identité, éprouvée par des jetons RÉELS.

Aucun réseau : on fabrique une vraie paire de clés ES256, on signe de vrais
jetons, et on sert le JWKS depuis un double. Ce qui est mesuré est donc le
comportement CRYPTOGRAPHIQUE, pas un enchaînement de mocks qui se répondent.

Les attaques couvertes sont celles qui tuent réellement les implémentations
JWT : `alg: none`, la confusion d'algorithme (signer en HS256 avec la clé
PUBLIQUE, qui est publique), l'expiration, l'audience, la signature d'une
autre clé, et le jeton d'un AUTRE utilisateur.
"""

import json
import time
import unittest
from unittest import mock

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException

from backend.service import auth


def _paire():
    cle = ec.generate_private_key(ec.SECP256R1())
    return cle, cle.public_key()


CLE_PRIVEE, CLE_PUBLIQUE = _paire()
AUTRE_PRIVEE, _ = _paire()
KID = "test-kid-1"


def _jwks() -> dict:
    """Le JWKS tel que Supabase le sert, construit depuis la vraie clé."""
    nombres = CLE_PUBLIQUE.public_numbers()
    import base64

    def b64(n: int) -> str:
        brut = n.to_bytes(32, "big")
        return base64.urlsafe_b64encode(brut).decode().rstrip("=")

    return {"keys": [{"kty": "EC", "crv": "P-256", "alg": "ES256",
                      "use": "sig", "kid": KID,
                      "x": b64(nombres.x), "y": b64(nombres.y)}]}


def jeton(sub="11111111-1111-1111-1111-111111111111", **remplace) -> str:
    maintenant = int(time.time())
    charge = {"sub": sub, "aud": "authenticated", "email": "a@orbit.test",
              "iat": maintenant, "exp": maintenant + 3600}
    charge.update(remplace)
    cle = remplace.pop("_cle", CLE_PRIVEE)
    return jwt.encode(charge, cle, algorithm="ES256", headers={"kid": KID})


class BaseAuth(unittest.TestCase):
    def setUp(self):
        auth.reinitialiser_cache()
        self.addCleanup(auth.reinitialiser_cache)
        p = mock.patch.dict("os.environ",
                            {"SUPABASE_URL": "https://exemple.supabase.co"})
        p.start()
        self.addCleanup(p.stop)
        # Le JWKS est servi hors ligne : `PyJWKClient` va chercher une URL,
        # on lui rend le document sans toucher au réseau.
        faux = mock.MagicMock()
        faux.read.return_value = json.dumps(_jwks()).encode()
        faux.__enter__ = lambda s: faux
        faux.__exit__ = lambda *a: None
        u = mock.patch("jwt.jwks_client.urllib.request.urlopen", return_value=faux)
        u.start()
        self.addCleanup(u.stop)


class TestUnJetonValidePasse(BaseAuth):
    def test_le_porteur_est_identifie(self):
        u = auth.verifier(jeton())
        self.assertEqual(u.id, "11111111-1111-1111-1111-111111111111")
        self.assertEqual(u.email, "a@orbit.test")

    def test_deux_utilisateurs_sont_DISTINGUES(self):
        """La base même de l'isolation : deux jetons, deux identités."""
        a = auth.verifier(jeton(sub="aaaaaaaa-0000-0000-0000-000000000001"))
        b = auth.verifier(jeton(sub="bbbbbbbb-0000-0000-0000-000000000002"))
        self.assertNotEqual(a.id, b.id)


class TestLesJetonsHostilesSontREFUSES(BaseAuth):
    def _refuse(self, valeur, libelle):
        with self.subTest(cas=libelle):
            with self.assertRaises(HTTPException) as c:
                auth.verifier(valeur)
            self.assertEqual(c.exception.status_code, 401)

    def test_absent_vide_ou_malforme(self):
        for v, nom in (("", "vide"), ("pas.un.jeton", "malformé"),
                       ("a" * 500, "charabia"), ("...", "points seuls")):
            self._refuse(v, nom)

    def test_expire(self):
        maintenant = int(time.time())
        self._refuse(jeton(exp=maintenant - 60, iat=maintenant - 3600), "expiré")

    def test_signature_dune_AUTRE_cle(self):
        """Le cas du jeton fabriqué par quelqu'un d'autre."""
        faux = jwt.encode(
            {"sub": "x", "aud": "authenticated", "exp": int(time.time()) + 60},
            AUTRE_PRIVEE, algorithm="ES256", headers={"kid": KID})
        self._refuse(faux, "signé par une autre clé")

    def test_alg_none(self):
        """⚠️ L'attaque canonique : pas de signature du tout."""
        import base64
        entete = base64.urlsafe_b64encode(
            json.dumps({"alg": "none", "typ": "JWT", "kid": KID}).encode()
        ).decode().rstrip("=")
        charge = base64.urlsafe_b64encode(
            json.dumps({"sub": "attaquant", "aud": "authenticated",
                        "exp": int(time.time()) + 3600}).encode()
        ).decode().rstrip("=")
        self._refuse(f"{entete}.{charge}.", "alg=none")

    def test_confusion_dalgorithme_HS256_avec_la_cle_PUBLIQUE(self):
        """⚠️ La faille qui a marqué cette famille : l'attaquant signe en
        symétrique avec la clé PUBLIQUE — qu'il peut lire, elle est publique.
        Elle ne marche que si le vérificateur lit l'`alg` du jeton ; c'est
        pour ça que `ALGORITHMES` est une liste close et fermée."""
        # ⚠️ Le jeton est fabriqué À LA MAIN : PyJWT refuse d'encoder du
        # HS256 avec une clé asymétrique (« should not be used as an HMAC
        # secret »). Passer par lui aurait donc testé SA protection à
        # l'encodage, pas la nôtre au DÉCODAGE — le test aurait été vert sans
        # rien prouver de ce module.
        import base64
        import hashlib
        import hmac

        from cryptography.hazmat.primitives import serialization

        pem = CLE_PUBLIQUE.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo)

        def b64(brut: bytes) -> str:
            return base64.urlsafe_b64encode(brut).decode().rstrip("=")

        entete = b64(json.dumps({"alg": "HS256", "typ": "JWT",
                                 "kid": KID}).encode())
        charge = b64(json.dumps({"sub": "attaquant", "aud": "authenticated",
                                 "exp": int(time.time()) + 3600}).encode())
        signe = f"{entete}.{charge}".encode()
        signature = b64(hmac.new(pem, signe, hashlib.sha256).digest())
        self._refuse(f"{entete}.{charge}.{signature}",
                     "HS256 avec la clé publique")

    def test_mauvaise_audience(self):
        """Un jeton émis pour un autre usage n'est pas une session."""
        self._refuse(jeton(aud="autre-chose"), "audience étrangère")

    def test_sans_sub(self):
        self._refuse(jeton(sub=None), "sans sujet")

    def test_sans_expiration(self):
        """Un jeton sans `exp` ne périme jamais : `require` l'exige."""
        maintenant = int(time.time())
        charge = {"sub": "x", "aud": "authenticated", "iat": maintenant}
        sans = jwt.encode(charge, CLE_PRIVEE, algorithm="ES256",
                          headers={"kid": KID})
        self._refuse(sans, "sans expiration")

    def test_le_message_ne_TRAHIT_rien(self):
        """Distinguer « expiré » de « signature fausse » donne un oracle."""
        maintenant = int(time.time())
        messages = set()
        for v in (jeton(exp=maintenant - 60, iat=maintenant - 120),
                  jeton(aud="autre"),
                  "pas.un.jeton"):
            try:
                auth.verifier(v)
            except HTTPException as e:
                messages.add(e.detail)
        self.assertEqual(len(messages), 1, f"messages distincts : {messages}")


class TestLesDeuxPortes(BaseAuth):
    """Public et privé ne se confondent pas."""

    def _appel(self, coroutine):
        import asyncio
        return asyncio.run(coroutine)

    def test_requis_refuse_labsence_de_jeton(self):
        with self.assertRaises(HTTPException) as c:
            self._appel(auth.utilisateur_requis(authorization=None))
        self.assertEqual(c.exception.status_code, 401)

    def test_optionnel_accepte_labsence_de_jeton(self):
        """ORBIT reste explorable sans compte — c'est la vitrine du produit."""
        self.assertIsNone(self._appel(auth.utilisateur_optionnel(authorization=None)))

    def test_optionnel_REFUSE_un_jeton_present_mais_invalide(self):
        """⚠️ Le traiter comme un visiteur anonyme masquerait une session
        expirée : l'utilisateur se croirait connecté et ne comprendrait pas
        la disparition de ses données."""
        with self.assertRaises(HTTPException):
            self._appel(auth.utilisateur_optionnel(authorization="Bearer périmé"))

    def test_le_schema_Bearer_est_exige(self):
        for entete in ("Basic abc", jeton(), "Bearer", "bearerabc"):
            with self.subTest(entete=entete[:12]):
                with self.assertRaises(HTTPException):
                    self._appel(auth.utilisateur_requis(authorization=entete))

    def test_bearer_est_insensible_a_la_CASSE(self):
        """La norme HTTP le veut ; le refuser casserait des clients légitimes."""
        u = self._appel(auth.utilisateur_requis(authorization=f"bEaReR {jeton()}"))
        self.assertTrue(u.id)


class TestLaConfiguration(unittest.TestCase):
    def setUp(self):
        auth.reinitialiser_cache()
        self.addCleanup(auth.reinitialiser_cache)

    def test_sans_SUPABASE_URL_cest_un_503_pas_un_401(self):
        """Un défaut de configuration est la faute du SERVEUR. Le rendre en
        401 enverrait l'utilisateur chercher un problème chez lui."""
        import asyncio
        with mock.patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(HTTPException) as c:
                asyncio.run(auth.utilisateur_requis(authorization="Bearer x"))
            self.assertEqual(c.exception.status_code, 503)

    def test_lalgorithme_nest_JAMAIS_lu_dans_le_jeton(self):
        """Le contrôle porte sur la LISTE close, pas sur une chaîne trouvée
        dans le code : accepter l'`alg` annoncé est LA faille de cette
        famille."""
        self.assertNotIn("HS256", auth.ALGORITHMES)
        self.assertNotIn("none", auth.ALGORITHMES)
        self.assertEqual(set(auth.ALGORITHMES), {"ES256", "RS256"})

    def test_le_JWKS_est_mis_en_CACHE(self):
        """Sans cache, chaque requête authentifiée paie un aller-retour HTTP
        vers Supabase avant de commencer à travailler."""
        self.assertGreaterEqual(auth.duree_de_vie_du_cache(), 60)


if __name__ == "__main__":
    unittest.main()
