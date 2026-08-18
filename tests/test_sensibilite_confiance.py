"""La sensibilité du portefeuille à la confiance accordée aux vues.

C'est le trou le plus attaquable du projet : les confiances observées valent
0,90-0,98, la calibration a démontré qu'elles ne mesurent pas la fiabilité, et
dans Black-Litterman ce sont elles qui décident de l'arbitrage entre le prior
de marché et la vue. Le portefeuille publié repose donc sur un nombre dont on
sait qu'il ne mesure pas ce qu'il prétend.

Les tests portent sur la mécanique, pas sur le chiffre : ce qui doit être
verrouillé, c'est que le balayage mesure bien ce qu'il annonce — et notamment
que `part_du_chemin_vers_la_vue` soit MONOTONE et bornée, parce que c'est elle
qui portera la phrase du rapport.

Aucun appel de modèle, aucun accès réseau : les entrées sont synthétiques.
"""

import contextlib
import inspect
import io
import json
import os
import tempfile
import unittest

import numpy as np
import pandas as pd

from backend import confidence_sensitivity as sensibilite
from backend.market_cap_sensitivity import allocation_pour

TICKERS = ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "USDT-USD"]
CAPS = dict(zip(TICKERS, [1.2e12, 2.2e11, 4.2e10, 6.6e10, 1.8e11], strict=True))


def _covariance():
    sigma = np.array([0.14, 0.18, 0.25, 0.20, 0.01])
    correl = np.full((5, 5), 0.4)
    np.fill_diagonal(correl, 1.0)
    correl[4, :] = correl[:, 4] = 0.01
    correl[4, 4] = 1.0
    return pd.DataFrame(np.outer(sigma, sigma) * correl, index=TICKERS, columns=TICKERS)


COV = _covariance()
# Vues franchement différentes du prior, sinon il n'y a aucun chemin à parcourir.
VUES = {"BTC-USD": 0.12, "ETH-USD": -0.05, "SOL-USD": 0.20,
        "XRP-USD": 0.02, "USDT-USD": 0.0005}


def _periode(date="2026-07-30", confiances=None):
    return {
        "rebalance_date": date,
        "ai_views": dict(VUES),
        "ai_confidences": confiances or {t: 0.95 for t in TICKERS},
        "weights": {t: 0.2 for t in TICKERS},
        "bl_diagnostics": {
            "risk_aversion_delta": 2.5,
            "horizon_days": 30,
            "covariance": {a: {b: float(COV.loc[a, b]) for b in TICKERS} for a in TICKERS},
            "per_asset": {
                t: {"market_cap": CAPS[t], "volatility": float(np.sqrt(COV.loc[t, t]))}
                for t in TICKERS
            },
        },
    }


class TestUnSeulSolveur(unittest.TestCase):
    """Deux fonctions calculent la même allocation : elles ne doivent JAMAIS
    diverger sans qu'un test le dise."""

    def test_resoudre_donne_les_memes_poids_que_lanalyse_de_market_cap(self):
        confiances = {t: 0.7 for t in TICKERS}
        mien = sensibilite.resoudre(CAPS, COV, VUES, confiances, 2.5)["poids"]
        autre = allocation_pour(CAPS, COV, VUES, confiances, 2.5)
        for t in TICKERS:
            self.assertAlmostEqual(
                mien[t], autre[t], places=6,
                msg=f"{t} : deux chemins d'optimisation ont divergé.",
            )

    def test_le_prior_et_le_posterior_sont_renvoyes(self):
        """C'est la seule raison d'avoir une seconde fonction : mesurer à quel
        point la vue écrase le prior demande les deux."""
        solution = sensibilite.resoudre(CAPS, COV, VUES, {t: 0.5 for t in TICKERS}, 2.5)
        self.assertEqual(set(solution["prior"]), set(TICKERS))
        self.assertEqual(set(solution["posterior"]), set(TICKERS))


class TestPartDuCheminVersLaVue(unittest.TestCase):
    """La mesure qui portera la phrase du rapport.

    Elle doit être GLOBALE, pas actif par actif : Black-Litterman est
    multivarié, une vue sur un actif déplace les autres par la covariance, et
    le ratio par actif atteint des valeurs absurdes — 1809 % constaté sur les
    données réelles du projet.
    """

    def _part(self, confiance):
        solution = sensibilite.resoudre(CAPS, COV, VUES, {t: confiance for t in TICKERS}, 2.5)
        return sensibilite.part_du_chemin_vers_la_vue(
            solution["prior"], VUES, solution["posterior"])

    def test_elle_croit_avec_la_confiance(self):
        """Le sens même de la confiance dans Idzorek : plus elle est haute,
        plus le posterior se rapproche de la vue."""
        parts = [self._part(c) for c in sensibilite.NIVEAUX]
        for precedent, suivant in zip(parts, parts[1:], strict=False):  # décalage d'un cran, voulu
            self.assertLessEqual(precedent, suivant + 1e-9,
                                 f"Non monotone : {parts}")

    def test_une_confiance_faible_laisse_le_prior_dominer(self):
        self.assertLess(self._part(0.05), 0.35)

    def test_une_confiance_haute_ecrase_le_prior(self):
        """LE chiffre du rapport : dans le régime réellement observé
        (0,90-0,98), le prior de marché ne pèse presque plus."""
        self.assertGreater(self._part(0.95), 0.75)

    def test_elle_reste_bornee(self):
        """Contrairement au ratio par actif, qui explose."""
        for confiance in sensibilite.NIVEAUX:
            part = self._part(confiance)
            self.assertGreaterEqual(part, -0.05)
            self.assertLessEqual(part, 1.05)

    def test_une_vue_egale_au_prior_ne_produit_pas_de_division_par_zero(self):
        solution = sensibilite.resoudre(CAPS, COV, VUES, {t: 0.5 for t in TICKERS}, 2.5)
        part = sensibilite.part_du_chemin_vers_la_vue(
            solution["prior"], solution["prior"], solution["posterior"])
        self.assertTrue(np.isnan(part))


class TestBalayage(unittest.TestCase):

    def setUp(self):
        self.lignes = sensibilite.balayer([_periode()], TICKERS)

    def test_tous_les_niveaux_sont_couverts(self):
        self.assertEqual([x["confiance"] for x in self.lignes], list(sensibilite.NIVEAUX))

    def test_lecart_a_lallocation_publiee_croit_quand_on_seloigne_du_regime(self):
        """Les confiances de référence valent 0,95 : l'écart doit être quasi
        nul à 0,95 et important à 0,05."""
        par_niveau = {x["confiance"]: x["ecart_a_lallocation_publiee"] for x in self.lignes}
        self.assertLess(par_niveau[0.95], 0.02)
        self.assertGreater(par_niveau[0.05], par_niveau[0.95])

    def test_lallocation_change_reellement_avec_la_confiance(self):
        """Si rien ne bougeait, l'analyse ne mesurerait rien."""
        basse = self.lignes[0]["allocation_moyenne"]
        haute = self.lignes[-1]["allocation_moyenne"]
        ecart = sensibilite.ecart_allocation(basse, haute)
        self.assertGreater(ecart, 0.05,
                           "Le portefeuille est insensible à la confiance : "
                           "soit les vues sont trop proches du prior, soit le "
                           "balayage ne fait pas ce qu'il annonce.")

    def test_le_nombre_effectif_dactifs_est_plausible(self):
        for ligne in self.lignes:
            self.assertGreaterEqual(ligne["nombre_effectif_actifs"], 1.0)
            self.assertLessEqual(ligne["nombre_effectif_actifs"], len(TICKERS))


class TestEcartAllocation(unittest.TestCase):

    def test_la_convention_est_la_demi_somme(self):
        """« 68 % du portefeuille a changé de ligne ». À NE PAS confondre avec
        la convention de turnover du backtest, qui ne divise pas par deux."""
        a = {"BTC-USD": 1.0, "ETH-USD": 0.0}
        b = {"BTC-USD": 0.0, "ETH-USD": 1.0}
        self.assertAlmostEqual(sensibilite.ecart_allocation(a, b), 1.0)

    def test_deux_allocations_identiques_donnent_zero(self):
        a = {"BTC-USD": 0.6, "ETH-USD": 0.4}
        self.assertAlmostEqual(sensibilite.ecart_allocation(a, dict(a)), 0.0)


class TestHonnetetéDeLaPortee(unittest.TestCase):
    """Une seule date est une illustration, 31 périodes un résultat. Le
    rapport doit dire lequel des deux il produit — sinon la lecture est
    faussée dans le sens le plus flatteur."""

    def test_une_source_sans_covariance_est_refusee_avec_la_marche_a_suivre(self):
        periode = _periode()
        del periode["bl_diagnostics"]["covariance"]
        with self.assertRaises(sensibilite.DonneesIndisponibles) as ctx:
            sensibilite.entrees(periode, TICKERS)
        message = str(ctx.exception)
        self.assertIn("backend.refresh_bl_diagnostics", message,
                      "Le message doit dire comment débloquer, pas seulement "
                      "constater le blocage.")

    def test_une_campagne_partielle_ne_passe_pas_pour_un_resultat(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = os.path.join(dossier, "campagne.json")
            with open(chemin, "w") as f:
                json.dump([_periode("2024-01-01")], f)
            original = sensibilite.CAMPAGNE_FILE
            try:
                sensibilite.CAMPAGNE_FILE = chemin
                with contextlib.redirect_stdout(io.StringIO()):
                    _, _, complet = sensibilite.choisir_la_source()
            finally:
                sensibilite.CAMPAGNE_FILE = original
        self.assertFalse(complet, "Une période a été présentée comme la campagne.")

    def test_les_confiances_mesurees_sont_rapportees(self):
        """Publier un balayage sans dire où se situe le portefeuille réel
        laisserait croire que tous les niveaux se valent."""
        mesurees = sensibilite.confiances_observees([_periode()], TICKERS)
        self.assertAlmostEqual(mesurees["moyenne"], 0.95)
        self.assertEqual(mesurees["n"], len(TICKERS))


class TestLeTemoinDesConfiancesMesurees(unittest.TestCase):
    """Le balayage impose une confiance UNIFORME ; la campagne en porte une par
    couple actif-période. Sans le témoin, le tableau ne répond pas à sa propre
    question — « la dispersion mesurée sert-elle à quelque chose ? » — et le
    lecteur compare des niveaux uniformes entre eux sans jamais voir le
    portefeuille réellement produit.

    Deux modes de panne visés, aucun ne lève d'erreur :

    - le témoin calculé avec une AUTRE comptabilité que le balayage : les deux
      chiffres seraient alors incomparables tout en s'affichant côte à côte ;
    - le témoin qui existe mais n'est plus BRANCHÉ à l'affichage, donc un
      tableau qui redevient muet sur la seule comparaison qui compte.
    """

    def test_le_temoin_partage_la_comptabilite_du_balayage(self):
        """Même barème, même convention de turnover, mêmes rendements réalisés.
        C'est la condition pour que la comparaison veuille dire quelque chose —
        et elle se vérifie sur la SOURCE, pas sur une intention."""
        source = inspect.getsource(sensibilite.performance_des_confiances_mesurees)
        self.assertIn("bl.TRANSACTION_FEE_RATE + bl.SLIPPAGE_RATE", source)
        self.assertIn("bl.compute_turnover", source)
        self.assertIn('detail["actual_returns"]', source)

    def test_une_source_a_une_seule_date_ne_produit_pas_de_temoin(self):
        """Une date ne se chaîne pas : renvoyer un rendement cumulé sur un
        point serait un chiffre faux, pas une approximation."""
        self.assertIsNone(
            sensibilite.performance_des_confiances_mesurees([_periode()], TICKERS))

    def test_laffichage_montre_le_temoin_et_son_ecart(self):
        """Le témoin calculé mais non affiché est le mode de panne le plus
        probable de cette fonctionnalité."""
        source = inspect.getsource(sensibilite.afficher)
        self.assertIn("performance_des_confiances_mesurees", source)
        self.assertIn("TÉMOIN", source)
        self.assertIn("seuil de détection", source,
                      "L'écart est affiché sans rappeler qu'il ne tranche "
                      "rien : c'est exactement la surinterprétation que le "
                      "projet s'interdit.")

    def test_le_marqueur_nomme_la_campagne_quil_situe(self):
        """⚠ Le marqueur ← situe le régime de la campagne PUBLIÉE (bras B,
        0,90-0,98). Depuis que le balayage tourne sur le bras C — confiances
        mesurées de 0,40 à 1,00 — deux régimes cohabitent à l'écran. Ne pas
        nommer celui que le marqueur désigne laisserait lire « la campagne se
        situe à 0,90-0,98 » sur un tableau calculé à partir d'une campagne qui
        descend à 0,40."""
        source = inspect.getsource(sensibilite.afficher)
        self.assertIn("campagne PUBLIÉE (bras B)", source)


if __name__ == "__main__":
    unittest.main()
