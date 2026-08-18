"""`GET /api/history` — la série de prix que le site produit a le droit de tracer.

La règle du projet est « aucune donnée inventée ». Un graphique de prix côté
web ne peut donc venir que d'une source que le backend calcule RÉELLEMENT :
la fenêtre d'estimation de `market_snapshot`, la même qui nourrit
`/api/today` et `/api/recommend`. Ces tests vérifient trois choses :

1. le CONTRAT — dates ISO, une série par ticker, longueurs alignées : un
   décalage d'un point entre `dates` et `prix` tracerait une courbe fausse
   sans erreur nulle part ;
2. les trous deviennent `null`, jamais 0 ni NaN — un zéro tracerait un krach
   qui n'a pas eu lieu, et un NaN casserait les trois clients JSON d'un coup ;
3. l'échec renvoie l'enveloppe `{"error": ...}` que lisent les quatre clients,
   jamais une trace nue.

Aucun réseau : `market_snapshot` est remplacé par un instantané fabriqué.
"""

import json
import math
import os
import unittest
from unittest import mock

import pandas as pd

from backend.service import etat as service_etat
from backend.service.routes import marche

TICKERS = ["BTC-USD", "ETH-USD", "USDT-USD"]


def _prix(avec_trou: bool = False) -> pd.DataFrame:
    index = pd.date_range("2026-06-01", periods=5, freq="D")
    df = pd.DataFrame(
        {
            "BTC-USD": [100.0, 101.0, 99.0, 102.0, 103.0],
            "ETH-USD": [10.0, 10.2, 9.9, 10.4, 10.5],
            "USDT-USD": [1.0, 1.0, 1.0, 1.0, 1.0],
        },
        index=index,
    )
    if avec_trou:
        df.loc[index[2], "ETH-USD"] = math.nan
    return df


def _appeler(avec_trou: bool = False):
    with mock.patch.object(
        service_etat, "market_snapshot", lambda: (_prix(avec_trou), {}, 30)
    ):
        reponse = marche.historique()
    # Les OCTETS réellement envoyés, pas le dictionnaire d'avant rendu : c'est
    # la seule lecture qui attrape ce que la sérialisation perdrait (NaN
    # compris — `ReponseJSON` les refuse en nommant le champ).
    return reponse.status_code, json.loads(bytes(reponse.body))


class TestContratDeLHistorique(unittest.TestCase):
    def test_dates_iso_et_series_alignees(self):
        code, corps = _appeler()
        self.assertEqual(code, 200, corps)
        self.assertEqual(corps["dates"][0], "2026-06-01")
        self.assertEqual(corps["fenetre"],
                         {"debut": "2026-06-01", "fin": "2026-06-05", "jours": 5})
        self.assertEqual(corps["horizon_jours"], 30)
        self.assertEqual(corps["tickers"], TICKERS)
        for t in TICKERS:
            with self.subTest(ticker=t):
                self.assertEqual(len(corps["prix"][t]), len(corps["dates"]),
                                 "Série et dates désalignées : la courbe "
                                 "serait fausse sans erreur nulle part.")

    def test_un_trou_devient_null_jamais_zero(self):
        code, corps = _appeler(avec_trou=True)
        self.assertEqual(code, 200, corps)
        self.assertIsNone(corps["prix"]["ETH-USD"][2])
        self.assertNotIn(0.0, corps["prix"]["ETH-USD"],
                         "Un trou de cotation rendu 0 tracerait un krach qui "
                         "n'a pas eu lieu.")

    def test_lechec_porte_lenveloppe_derreur(self):
        def _casse():
            raise RuntimeError("agents_report.json is missing: run ...")

        with mock.patch.object(service_etat, "market_snapshot", _casse):
            reponse = marche.historique()
        corps = json.loads(bytes(reponse.body))
        self.assertEqual(reponse.status_code, 500)
        self.assertIn("error", corps)

    def test_la_route_ne_touche_ni_modele_ni_optimiseur(self):
        """Même posture que la sonde de santé : le fait, pas l'intention.

        `historique` sert une lecture du cache — y brancher un jour
        l'optimiseur ou un appel de modèle en ferait une route de calcul non
        limitée en débit, exactement la surface que l'audit sécurité borne.
        """
        import inspect

        source = inspect.getsource(marche.historique)
        for interdit in ("optimizer_node", "run_agents", "black_litterman"):
            self.assertNotIn(interdit, source)


class TestLesDeuxGenerationsDeRapport(unittest.TestCase):
    """`fraicheur_des_vues` lit les deux formes de rapport — pas une seule.

    Les rapports récents de la chaîne live ne portent plus `ai_views` /
    `ai_confidences` mais `vues_consolidees` (en POINTS de pourcentage). Avec
    la seule lecture historique, `valeurs` valait {} et le posterior du jour
    n'était jamais calculé — constaté en PRODUCTION le 2026-08-10, sans un
    message nulle part, parce que l'écran tolère un posterior absent.
    """

    def _rapport_moderne(self):
        return {
            "date_analyse": "2026-08-05",
            "mode": "live",
            "horizon_jours": 30,
            "vues_consolidees": {
                "BTC-USD": {"vue_pct": -2.83, "confiance": 0.95},
                "USDT-USD": {"vue_pct": 0.10, "confiance": 0.95},
            },
        }

    def test_vues_consolidees_remplit_valeurs_en_decimal(self):
        bloc = service_etat.fraicheur_des_vues(
            self._rapport_moderne(), "2026-08-10", 30)["vues"]
        # L'ÉCHELLE est le piège : `vue_pct` est en points de pourcentage,
        # `optimizer_node` attend du décimal — la même conversion que
        # `/api/recompute`. Sans elle, une vue de −2,83 % deviendrait −283 %.
        self.assertAlmostEqual(bloc["valeurs"]["BTC-USD"], -0.0283)
        self.assertAlmostEqual(bloc["confiances"]["BTC-USD"], 0.95)

    def test_la_forme_historique_garde_la_priorite(self):
        rapport = self._rapport_moderne()
        rapport["ai_views"] = {"BTC-USD": 0.04}
        rapport["ai_confidences"] = {"BTC-USD": 0.9}
        bloc = service_etat.fraicheur_des_vues(rapport, "2026-08-10", 30)["vues"]
        self.assertEqual(bloc["valeurs"], {"BTC-USD": 0.04})

    def test_le_rapport_versionne_du_depot_produit_des_valeurs(self):
        """Le fichier RÉEL, pas une fixture : c'est lui que la production
        sert, et c'est sur lui que la panne est passée inaperçue."""
        chemin = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "agents_report.json")
        with open(chemin) as f:
            rapport = json.load(f)
        bloc = service_etat.fraicheur_des_vues(rapport, "2026-08-10", 30)["vues"]
        self.assertTrue(bloc["valeurs"],
                        "Le rapport versionné ne produit aucune vue : le "
                        "posterior du jour redeviendra silencieusement absent.")
        for t, v in bloc["valeurs"].items():
            with self.subTest(ticker=t):
                self.assertLess(abs(v), 1.0,
                                "Une vue au-delà de ±100 % sur 30 jours signe "
                                "une erreur d'échelle (points de pourcentage "
                                "injectés comme du décimal).")


if __name__ == "__main__":
    unittest.main()
