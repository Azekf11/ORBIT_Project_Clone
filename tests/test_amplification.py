"""L'amplification vers les SOURCES — ce qu'un visiteur peut faire subir aux tiers.

⚠️ Le défaut, mesuré le 2026-08-11. `etat_du_jour` appelle directement
`fetch_all_prices` (Binance + Kraken) et `fetch_market_caps_coingecko` : il
n'emprunte pas le cache de `market_snapshot`. Et `today_cache` était VIDÉ avant
chaque écriture, donc il ne gardait qu'une entrée.

Deux valeurs de paramètre alternées suffisaient donc à faire manquer le cache à
CHAQUE requête, et chaque manque repartait sur le réseau. Le limiteur borne à
60 requêtes/minute et par adresse — soit **3 600 allers vers les sources par
heure et par visiteur**, sur des paliers gratuits dont l'un impose déjà 1,5 s
entre appels.

Ce que ce fichier protège n'est donc PAS la mémoire du serveur : c'est la clé
d'API du propriétaire, et le droit de continuer à utiliser ces sources.

**Mesuré : 40 requêtes alternées passent de 40 allers réseau à 2.**

Aucun accès réseau ici : `black_litterman` est remplacé par un double qui
COMPTE les appels. C'est la seule façon de mesurer une amplification sans la
provoquer.
"""

import sys
import types
import unittest
from unittest import mock

import numpy as np
import pandas as pd

from backend.service import etat


def _double_du_moteur(appels_prix: list, appels_caps: list, appels_prior: list):
    """Un faux `black_litterman` qui compte ses appels et ne calcule rien de vrai.

    Les valeurs qu'il rend n'ont aucune importance — aucun chiffre publié n'est
    en jeu ici. Ce qui compte, c'est COMBIEN de fois on l'appelle.
    """
    faux = types.SimpleNamespace()

    def prix(tickers, debut, fin, strict=True):
        appels_prix.append((tuple(tickers), debut, fin))
        index = pd.date_range(end=fin, periods=200, freq="D")
        return pd.DataFrame(
            {t: np.linspace(100.0, 110.0, len(index)) for t in tickers}, index=index)

    def caps(tickers):
        appels_caps.append(tuple(tickers))
        return {t: 1e9 for t in tickers}

    def prior(prix_, caps_, horizon_days):
        appels_prior.append(horizon_days)
        colonnes = list(prix_.columns)
        return (
            pd.DataFrame(np.eye(len(colonnes)) * 0.04,
                         index=colonnes, columns=colonnes),
            pd.Series({c: 0.01 for c in colonnes}),
        )

    faux.fetch_all_prices = prix
    faux.fetch_market_caps_coingecko = caps
    faux.prior_de_marche = prior
    faux.TICKERS = ["BTC-USD", "ETH-USD", "USDT-USD"]
    faux.RISK_AVERSION_DELTA = 2.5
    faux.USDT_TICKER = "USDT-USD"
    faux.USDT_MAX_WEIGHT = 0.30
    return faux


class TestAmplificationVersLesSources(unittest.TestCase):
    def setUp(self):
        self.appels_prix: list = []
        self.appels_caps: list = []
        self.appels_prior: list = []
        self.faux = _double_du_moteur(
            self.appels_prix, self.appels_caps, self.appels_prior)
        # ⚠️ **Patcher `sys.modules` NE SUFFIT PAS**, et le rater fait partir
        # ce test sur le VRAI réseau — dans une suite hors ligne par principe.
        # `etat_du_jour` fait `from .. import black_litterman`, ce qui lit
        # l'ATTRIBUT `black_litterman` du paquet `backend` dès qu'un autre test
        # l'a importé avant. En isolation le test passait (le module n'était pas
        # encore chargé) ; dans la suite complète il collectait vraiment des
        # prix, et la suite passait de 12 à 205 secondes. On patche donc les
        # DEUX : l'attribut du paquet, et l'entrée de `sys.modules`.
        import backend
        for patcheur in (
            mock.patch.object(backend, "black_litterman", self.faux, create=True),
            mock.patch.dict(sys.modules, {"backend.black_litterman": self.faux}),
        ):
            patcheur.start()
            self.addCleanup(patcheur.stop)
        etat.vider_les_caches()
        self.addCleanup(etat.vider_les_caches)

    def test_alterner_deux_parametres_ne_repart_PAS_sur_le_reseau(self):
        """Le scénario exact que le limiteur de débit n'arrête pas : il compte
        les requêtes, il ne regarde pas leurs paramètres."""
        for i in range(40):
            etat.etat_du_jour(30, 180 + (i % 2))
        # Deux fenêtres réellement distinctes = deux collectes, puis plus rien.
        self.assertEqual(len(self.appels_prix), 2,
                         "chaque requête repart sur Binance et Kraken.")
        self.assertEqual(len(self.appels_caps), 1,
                         "les capitalisations ne dépendent d'AUCUN paramètre : "
                         "une seule visite chez CoinGecko par jour.")
        # ⚠️ Et le RECALCUL, pas seulement le réseau. `today_cache` était vidé
        # avant chaque écriture — il ne gardait qu'une entrée, donc alterner
        # deux paramètres rejouait Ledoit-Wolf et le prior d'équilibre à chaque
        # requête, sur une instance à un seul worker. C'est du CPU, pas de la
        # bande passante, et rien ne le signalait.
        self.assertEqual(len(self.appels_prior), 2,
                         "le cache du jour ne retient qu'une entrée : chaque "
                         "alternance refait tout le calcul.")

    def test_les_capitalisations_sont_UNE_visite_par_jour(self):
        """Ni l'horizon ni le lookback n'entrent dans le calcul des
        capitalisations. Trente paramètres distincts ne doivent donc pas
        produire trente visites — c'est la source la plus fragile des trois
        (palier gratuit, espacement imposé)."""
        for i in range(12):
            etat.etat_du_jour(1 + i, 100 + i)
        self.assertEqual(len(self.appels_caps), 1)

    def test_les_caches_sont_BORNES(self):
        """Un processus qui tourne des semaines ne doit pas grossir. Le
        plafond compte plus que sa valeur."""
        for i in range(12):
            etat.etat_du_jour(30, 100 + i)
        for nom, cache in (("today", etat.today_cache), ("prix", etat.prix_cache),
                           ("caps", etat.caps_cache)):
            with self.subTest(cache=nom):
                self.assertLessEqual(len(cache), etat.MAX_ENTREES_CACHE)

    def test_le_changement_de_jour_efface_la_veille(self):
        """Un cache qui garderait hier rendrait le rafraîchissement invisible —
        c'est le défaut n°1 du projet, sous une autre forme."""
        etat.etat_du_jour(30, 180)
        etat.etat_du_jour(30, 181)
        self.assertGreaterEqual(len(etat.prix_cache), 2)
        with mock.patch.object(etat, "date_du_jour", lambda: "2099-01-01"):
            etat.etat_du_jour(30, 180)
        for nom, cache in (("today", etat.today_cache), ("prix", etat.prix_cache),
                           ("caps", etat.caps_cache)):
            with self.subTest(cache=nom):
                self.assertEqual(len(cache), 1, "la veille survit au cache.")
                self.assertEqual(next(iter(cache))[0], "2099-01-01")

    def test_la_memoisation_est_a_cle_EXACTE(self):
        """⚠️ Une version « on tranche une fenêtre plus large » a été écartée :
        elle supposerait que `fetch_all_prices` rend exactement les mêmes lignes
        qu'un appel direct, ce qui n'est vérifiable qu'AVEC le réseau — et cette
        suite est hors ligne par principe. Deux fenêtres différentes font donc
        deux appels, et c'est voulu."""
        etat.etat_du_jour(30, 180)
        etat.etat_du_jour(30, 200)
        self.assertEqual(len(self.appels_prix), 2)
        debuts = {debut for _t, debut, _f in self.appels_prix}
        self.assertEqual(len(debuts), 2,
                         "deux lookbacks distincts doivent viser deux fenêtres.")

    def test_prix_memoises_ne_collecte_QUUNE_fois(self):
        """Le point d'accès unique aux prix. Deux appels identiques = une
        collecte ; une fenêtre différente = une seconde."""
        etat.prix_memoises(["BTC-USD"], "2026-08-11", "2026-02-12")
        etat.prix_memoises(["BTC-USD"], "2026-08-11", "2026-02-12")
        self.assertEqual(len(self.appels_prix), 1)
        etat.prix_memoises(["BTC-USD"], "2026-08-11", "2026-02-11")
        self.assertEqual(len(self.appels_prix), 2)

    def test_le_posterior_ne_RECOLLECTE_pas_les_prix(self):
        """⚠️ Deux appels IDENTIQUES à `/api/today` rendaient des posteriors
        DIFFÉRENTS — mesuré sur le conteneur de production, écarts de ~1e-8 en
        relatif. Le bloc `marche` était stable ; c'est `_posterior_du_jour` qui
        refaisait un aller vers Binance et Kraken, non mémoïsé, et la dernière
        bougie bougeait entre les deux.

        Sur un produit dont l'argument est la reproductibilité, deux réponses
        différentes à la même question est un défaut de fond — et accessoirement
        une collecte de prix en trop par requête.

        Le contrôle est SOURCE : la route ne doit plus appeler la collecte en
        direct. Le comportement, lui, a été vérifié dans l'image de production
        contre les vraies sources (deux appels, réponses identiques au bit)."""
        import inspect
        import re

        from backend.service.routes import marche

        code = inspect.getsource(marche)
        code = re.sub(r'"""..*?"""', " ", code, flags=re.DOTALL)
        code = re.sub(r"^\s*#.*$", " ", code, flags=re.MULTILINE)
        self.assertNotIn("bl.fetch_all_prices", code,
                         "la route recollecte les prix : deux requêtes "
                         "identiques peuvent rendre deux réponses.")
        self.assertIn("etat.prix_memoises(", code)

    def test_le_resultat_est_IDENTIQUE_avec_et_sans_cache(self):
        """La borne ne doit RIEN changer au contenu servi — c'est la condition
        pour qu'elle touche un chemin qui alimente des chiffres affichés."""
        premier = etat.etat_du_jour(30, 180)
        etat.vider_les_caches()
        second = etat.etat_du_jour(30, 180)
        self.assertEqual(premier, second)


if __name__ == "__main__":
    unittest.main()
