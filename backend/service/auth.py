"""La vérification d'identité — côté SERVEUR, et nulle part ailleurs.

**Le principe, et il n'a pas d'exception** : l'identité de l'appelant vient
d'un jeton VÉRIFIÉ cryptographiquement, jamais d'un `user_id` posé dans un
corps de requête, un en-tête ou un paramètre. Le navigateur peut écrire ce
qu'il veut ; seule une signature qu'il ne peut pas produire fait autorité.

**Pourquoi le JWKS plutôt qu'un secret partagé.** Ce projet Supabase signe en
**ES256** (courbe P-256) : la clé PRIVÉE ne quitte jamais Supabase, et la
vérification n'a besoin que de la clé PUBLIQUE, servie sur
`${SUPABASE_URL}/auth/v1/.well-known/jwks.json`. Conséquence concrète : lire
toute la configuration de ce backend — variables, journaux, couches Docker —
ne permet de forger AUCUN jeton. Avec l'ancien schéma symétrique, le secret
de vérification était aussi celui de signature, et la moindre fuite donnait le
pouvoir de se faire passer pour n'importe qui.

⚠️ **L'algorithme est ÉPINGLÉ, jamais lu dans l'en-tête du jeton.** Accepter
l'`alg` annoncé par le jeton est la faille classique de cette famille : un
attaquant le passe à `none` (plus de signature) ou à `HS256` en signant avec
la clé publique — qui est publique. `ALGORITHMES` ci-dessous est la liste
close de ce qu'on accepte, et elle ne dépend d'aucune donnée entrante.

Le moteur quantitatif ignore tout de ce module : il reçoit des nombres, pas
des identités. C'est ce qui permet de le tester hors ligne et de garder les
chiffres publiés reproductibles.
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from typing import Optional

import jwt
from fastapi import Header, HTTPException
from jwt import PyJWKClient

# Ce que ce backend accepte comme signature. ES256 est ce que Supabase émet
# depuis le passage aux clés asymétriques ; RS256 couvre les projets plus
# anciens sans rouvrir la porte à `none` ni aux algorithmes symétriques.
ALGORITHMES = ("ES256", "RS256")

# L'audience que GoTrue place dans ses jetons d'utilisateur connecté. La
# vérifier empêche qu'un jeton émis pour un AUTRE usage (rafraîchissement,
# invitation) passe pour une session.
AUDIENCE = "authenticated"

# Tolérance d'horloge. Sans elle, un serveur en avance de deux secondes
# refuse des jetons parfaitement valides — panne intermittente et
# incompréhensible côté utilisateur.
DERIVE_HORLOGE_S = 10


class AuthNonConfiguree(RuntimeError):
    """`SUPABASE_URL` absent : le backend ne peut vérifier aucune identité.

    Distincte d'un jeton invalide, et c'est important : un défaut de
    configuration doit se voir comme un 503 côté serveur, jamais comme un 401
    qui ferait chercher le problème à l'utilisateur.
    """


@dataclass(frozen=True)
class Utilisateur:
    """Ce qu'on sait de l'appelant APRÈS vérification. Rien d'autre n'entre.

    `id` est le `sub` du jeton : c'est lui, et lui seul, qui est comparé au
    `user_id` des lignes — exactement ce que fait `auth.uid()` dans les
    politiques RLS. Les deux couches parlent donc de la même identité.
    """

    id: str
    email: Optional[str] = None


_verrou = threading.Lock()
_client_jwks: Optional[PyJWKClient] = None
_url_jwks: Optional[str] = None


def _client() -> PyJWKClient:
    """Le client JWKS, construit une fois et réutilisé.

    ⚠️ Il MET EN CACHE les clés : sans cela, chaque requête authentifiée
    déclencherait un aller-retour HTTP vers Supabase avant même de commencer
    à travailler — une amplification réseau du même genre que celle mesurée
    sur les sources de marché, et sur le chemin le plus fréquent du produit.
    `lifespan` borne le cache pour qu'une rotation de clés soit prise en
    compte sans redémarrage.
    """
    global _client_jwks, _url_jwks
    base = (os.environ.get("SUPABASE_URL") or "").rstrip("/")
    if not base:
        raise AuthNonConfiguree(
            "SUPABASE_URL n'est pas définie : aucune identité ne peut être "
            "vérifiée.")
    url = f"{base}/auth/v1/.well-known/jwks.json"
    with _verrou:
        if _client_jwks is None or _url_jwks != url:
            _client_jwks = PyJWKClient(url, cache_keys=True, lifespan=3600)
            _url_jwks = url
        return _client_jwks


def reinitialiser_cache() -> None:
    """Point UNIQUE de remise à zéro — pour les tests, jamais pour la prod."""
    global _client_jwks, _url_jwks
    with _verrou:
        _client_jwks = None
        _url_jwks = None


def verifier(jeton: str) -> Utilisateur:
    """Vérifie un jeton et rend son porteur. Lève `HTTPException` sinon.

    Toutes les causes de rejet rendent le MÊME message. Distinguer « signature
    invalide » de « jeton expiré » de « audience fausse » donnerait à un
    attaquant un oracle pour affiner ses tentatives — le projet applique déjà
    cette règle au jeton de `/api/agents/run`.
    """
    if not jeton:
        raise HTTPException(status_code=401, detail="Authentication required.")
    try:
        cle = _client().get_signing_key_from_jwt(jeton)
        charge = jwt.decode(
            jeton,
            cle.key,
            algorithms=list(ALGORITHMES),
            audience=AUDIENCE,
            leeway=DERIVE_HORLOGE_S,
            options={"require": ["exp", "sub"]},
        )
    except AuthNonConfiguree:
        raise
    except Exception:
        # ⚠️ On n'expose NI l'exception NI sa classe : « Signature has
        # expired » et « Invalid audience » renseignent l'attaquant sur ce
        # qui manque à son jeton. Le message est constant.
        raise HTTPException(status_code=401, detail="Invalid or expired token.") from None

    sub = charge.get("sub")
    if not sub or not isinstance(sub, str):
        raise HTTPException(status_code=401, detail="Invalid or expired token.")
    courriel = charge.get("email")
    return Utilisateur(id=sub, email=courriel if isinstance(courriel, str) else None)


def _jeton_de(entete: Optional[str]) -> str:
    """Extrait le jeton d'un en-tête `Authorization: Bearer …`."""
    if not entete:
        return ""
    morceaux = entete.split(None, 1)
    if len(morceaux) != 2 or morceaux[0].lower() != "bearer":
        return ""
    return morceaux[1].strip()


# ─────────────────────────────────────────────────────────────────────────
# Les deux dépendances FastAPI — et la distinction compte
# ─────────────────────────────────────────────────────────────────────────
#
# ORBIT reste explorable SANS compte : le récit, les marchés, le backtest et
# la recommandation anonyme sont la vitrine du produit et doivent le rester.
# `utilisateur_optionnel` sert ces routes-là ; `utilisateur_requis` sert
# celles qui touchent des données personnelles. Confondre les deux est
# exactement ce qui produit soit un mur devant un visiteur, soit une fuite.


async def utilisateur_requis(
    authorization: Optional[str] = Header(default=None),
) -> Utilisateur:
    """L'appelant DOIT être authentifié. 401 sinon."""
    try:
        return verifier(_jeton_de(authorization))
    except AuthNonConfiguree as e:
        # 503 et non 401 : c'est le serveur qui n'est pas prêt, pas
        # l'utilisateur qui a tort.
        raise HTTPException(
            status_code=503,
            detail="Authentication is not configured on this server.") from e


async def utilisateur_optionnel(
    authorization: Optional[str] = Header(default=None),
) -> Optional[Utilisateur]:
    """L'appelant PEUT être authentifié ; sinon on sert l'expérience publique.

    ⚠️ Un jeton PRÉSENT mais invalide lève quand même. Le traiter comme un
    visiteur anonyme masquerait une session expirée : l'utilisateur croirait
    être connecté et verrait les données publiques sans comprendre pourquoi
    les siennes ont disparu.
    """
    jeton = _jeton_de(authorization)
    if not jeton:
        return None
    try:
        return verifier(jeton)
    except AuthNonConfiguree:
        return None


def duree_de_vie_du_cache() -> int:
    """Lue par les tests : une valeur nulle rouvrirait l'amplification."""
    return 3600
