"""Les chiffres du rapport, épinglés.

Deux garde-fous complémentaires :

1. **Cohérence** — le code doit savoir reproduire `backtest_results.json` à
   partir de son propre contenu. Si quelqu'un modifie le modèle de coût ou
   le calcul des métriques sans régénérer le fichier, ça se voit ici.

2. **Stabilité** — les chiffres effectivement cités dans `README.md` et le
   rapport sont écrits en dur ci-dessous. Ce test échoue si la campagne
   publiée change. **C'est voulu.** L'historique du projet montre que le
   danger n'est pas de se tromper de calcul, mais de laisser circuler des
   chiffres d'une campagne périmée : les 21 périodes partielles, puis v1
   après la correction d'horizon. Un basculement de campagne est une
   décision délibérée ; ce test force à mettre à jour les constantes ET la
   documentation dans le même mouvement.

Aucun accès réseau : tout part de `backtest_results.json`.
"""

import json
import os
import unittest

import pandas as pd

from backend import black_litterman as bl

RESULTS_FILE = "backtest_results.json"

# Campagne publiée. À ne changer qu'en même temps que README.md et
# docs/research/backtest-31-31-resultat-final.md — jamais séparément.
CAMPAGNE_ATTENDUE = {
    "n_periodes": 31,
    "mae_ia": 0.1806,
    "mae_naive": 0.2130,
    "hit_rate": 0.4710,
}

# Rendements NETS cumulés, campagne v2 (horizon corrigé), barème 0,15 %.
NETS_ATTENDUS = {
    "btc_hold": 0.3565,
    "risk_parity": 0.3430,
    "ia": 0.3237,
    "ia_partial": 0.3026,
    "equal_weight": 0.2956,
    "sixty_forty": 0.1136,
    "markowitz": 0.0449,
    "eth_hold": -0.3167,
    "momentum": -0.3626,
}

# Le rendement BRUT de l'IA est le chiffre le plus cité du projet — et le
# plus fragile : il ne devance BTC achat-conservation que de 0,20 point.
BRUT_IA_ATTENDU = 0.3606
BRUT_BTC_ATTENDU = 0.3586

TOLERANCE_PUBLIEE = 5e-5   # les chiffres sont cités à 2 décimales de pourcent
TOLERANCE_REJEU = 1e-9     # le rejeu utilise le même code, il doit coller


def _charger():
    if not os.path.exists(RESULTS_FILE):
        raise unittest.SkipTest(f"{RESULTS_FILE} absent — lancer refresh_backtest_results.py.")
    with open(RESULTS_FILE) as f:
        return json.load(f)


class TestChiffresPublies(unittest.TestCase):
    """Ce que le rapport annonce doit être ce que le fichier contient."""

    @classmethod
    def setUpClass(cls):
        cls.resultats = _charger()

    def test_campagne_complete_et_sans_trou(self):
        self.assertEqual(self.resultats["n_periods_collected"], CAMPAGNE_ATTENDUE["n_periodes"])
        self.assertEqual(self.resultats["n_periods_planned"], CAMPAGNE_ATTENDUE["n_periodes"])
        self.assertEqual(
            self.resultats["gaps"], [],
            "Des trous entre périodes rendent le cumulé et le max drawdown "
            "trompeurs : ils enjambent les intervalles manquants.",
        )

    def test_neuf_strategies_comparees(self):
        self.assertEqual(len(self.resultats["metrics_by_strategy"]), 9)
        self.assertEqual(set(self.resultats["metrics_by_strategy"]), set(NETS_ATTENDUS))

    def test_rendements_nets_conformes_au_memoire(self):
        for nom, attendu in NETS_ATTENDUS.items():
            obtenu = self.resultats["metrics_by_strategy"][nom]["cumulative_return"]
            self.assertAlmostEqual(
                obtenu, attendu, delta=TOLERANCE_PUBLIEE,
                msg=(f"{nom} : {obtenu:+.4%} au lieu de {attendu:+.4%}. Si le "
                     "basculement de campagne est volontaire, mettre à jour "
                     "NETS_ATTENDUS, README.md et docs/research/ ensemble."),
            )

    def test_avantage_brut_de_lia_reste_derisoire(self):
        """L'IA a le meilleur brut des neuf — de 0,20 point seulement.

        Ce test existe pour que la marge reste sous les yeux : c'est elle qui
        justifie l'avertissement de README.md contre la citation isolée de
        « meilleur rendement brut des neuf ».
        """
        metriques = self.resultats["metrics_by_strategy"]
        brut_ia = metriques["ia"]["gross_cumulative_return"]
        brut_btc = metriques["btc_hold"]["gross_cumulative_return"]

        self.assertAlmostEqual(brut_ia, BRUT_IA_ATTENDU, delta=TOLERANCE_PUBLIEE)
        self.assertAlmostEqual(brut_btc, BRUT_BTC_ATTENDU, delta=TOLERANCE_PUBLIEE)

        self.assertGreater(brut_ia, brut_btc, "L'IA doit rester première en brut.")
        self.assertLess(
            brut_ia - brut_btc, 0.005,
            "La marge brute sur BTC dépasse 0,5 pt : l'avertissement de "
            "README.md sur son caractère dérisoire n'est plus à jour.",
        )

    def test_lia_reste_troisieme_en_net(self):
        classement = sorted(
            self.resultats["metrics_by_strategy"],
            key=lambda n: -self.resultats["metrics_by_strategy"][n]["cumulative_return"],
        )
        self.assertEqual(classement[:3], ["btc_hold", "risk_parity", "ia"])

    def test_qualite_predictive_des_vues(self):
        self.assertAlmostEqual(
            self.resultats["mae_ai"], CAMPAGNE_ATTENDUE["mae_ia"], delta=TOLERANCE_PUBLIEE
        )
        self.assertAlmostEqual(
            self.resultats["mae_naive"], CAMPAGNE_ATTENDUE["mae_naive"], delta=TOLERANCE_PUBLIEE
        )
        self.assertLess(
            self.resultats["mae_ai"], self.resultats["mae_naive"],
            "Les vues IA doivent rester meilleures que l'extrapolation naïve.",
        )

    def test_direction_reste_celle_du_hasard(self):
        """47,1 % — sous le pile ou face, et c'est un résultat, pas un bug.

        Épinglé parce que la lecture honnête du projet en dépend : l'avantage
        de l'IA ne vient pas de la justesse de ses prédictions.
        """
        self.assertAlmostEqual(
            self.resultats["hit_rate"], CAMPAGNE_ATTENDUE["hit_rate"], delta=TOLERANCE_PUBLIEE
        )
        self.assertLess(self.resultats["hit_rate"], 0.55)

    def test_bareme_de_frais_documente(self):
        couts = self.resultats["cost_assumptions"]
        self.assertAlmostEqual(couts["transaction_fee_rate"], 0.0010, places=12)
        self.assertAlmostEqual(couts["slippage_rate"], 0.0005, places=12)


class TestRejeuDuModeleDeCout(unittest.TestCase):
    """Le code doit savoir reproduire ses propres résultats publiés.

    C'est le test qui attrape une modification du modèle de coût ou du calcul
    des métriques faite sans régénérer `backtest_results.json`. Il rejoue les
    31 périodes à partir des poids et rendements stockés, avec les fonctions
    vivantes de `black_litterman.py`.
    """

    @classmethod
    def setUpClass(cls):
        cls.resultats = _charger()
        cls.details = sorted(cls.resultats["period_details"], key=lambda d: d["rebalance_date"])
        cls.tickers = cls.resultats.get("tickers", bl.TICKERS)

    def _rejouer(self):
        taux = bl.TRANSACTION_FEE_RATE + bl.SLIPPAGE_RATE
        strategies = list(self.details[0]["weights"])
        nets = {n: [] for n in strategies}
        bruts = {n: [] for n in strategies}
        turnovers = {n: [] for n in strategies}
        precedents, realise_precedent, durees = {}, {}, []

        for detail in self.details:
            realise = detail["actual_returns"]
            for nom in strategies:
                poids = detail["weights"][nom]
                brut = sum(poids.get(t, 0.0) * realise[t] for t in self.tickers)
                turnover = bl.compute_turnover(
                    precedents.get(nom), poids, realise_precedent, self.tickers
                )
                bruts[nom].append(brut)
                nets[nom].append(brut - turnover * taux)
                turnovers[nom].append(turnover)
                precedents[nom] = poids
            realise_precedent = realise
            durees.append(
                (pd.Timestamp(detail["next_date"]) - pd.Timestamp(detail["rebalance_date"])).days
            )

        par_an = 365.25 / (sum(durees) / len(durees))
        return {
            nom: {
                **bl.compute_performance_metrics(nets[nom], par_an),
                "avg_turnover": sum(turnovers[nom]) / len(turnovers[nom]),
            }
            for nom in strategies
        }

    def test_le_rejeu_retrouve_les_metriques_publiees(self):
        rejeu = self._rejouer()
        publie = self.resultats["metrics_by_strategy"]
        for nom, attendu in publie.items():
            for cle in ("cumulative_return", "sharpe_ratio", "max_drawdown", "avg_turnover"):
                self.assertAlmostEqual(
                    rejeu[nom][cle], attendu[cle], delta=TOLERANCE_REJEU,
                    msg=(f"{nom}.{cle} diverge : le modèle de coût ou le calcul "
                         "des métriques a changé sans que backtest_results.json "
                         "soit régénéré."),
                )

    def test_les_frais_ne_peuvent_qu_amputer_le_rendement(self):
        """Invariant structurel : net ≤ brut, pour les neuf stratégies."""
        for nom, m in self.resultats["metrics_by_strategy"].items():
            self.assertLessEqual(
                m["cumulative_return"], m["gross_cumulative_return"] + 1e-12,
                f"{nom} : le net dépasse le brut, ce qui est impossible.",
            )

    def test_le_turnover_de_lia_reste_le_probleme(self):
        """58,8 % par rebalancement — la cause de tout l'écart brut/net."""
        metriques = self.resultats["metrics_by_strategy"]
        self.assertAlmostEqual(metriques["ia"]["avg_turnover"], 0.5878, delta=1e-3)
        self.assertGreater(
            metriques["ia"]["avg_turnover"], metriques["btc_hold"]["avg_turnover"] * 10,
            "L'IA doit rester une stratégie bien plus active que l'achat-conservation.",
        )


class TestLeClassementRejoueTientLesChiffresPublies(unittest.TestCase):
    """La scène du classement recompose les neuf stratégies période par
    période, dans le navigateur.

    Sans ce test, le tableau pourrait dériver des chiffres publiés sans que
    rien ne le signale : il afficherait des valeurs plausibles, dans le bon
    ordre de grandeur, et personne ne compterait. C'est exactement le mode de
    défaillance historique du projet — pas un calcul faux, un chiffre périmé
    qui circule.

    La composition porte sur `period_details.returns`, qui est **net de
    frais** : c'est la même convention que le classement publié.
    """

    @classmethod
    def setUpClass(cls):
        racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(racine, "backtest_results.json")) as f:
            cls.backtest = json.load(f)

        # Ce contrôle confronte le Python à une scène du SITE. Là où il n'y a
        # pas de site — l'image Docker de l'API n'embarque pas `frontend/`, et c'est
        # voulu : elle sert le backend — il n'y a rien à confronter, et échouer
        # serait une fausse alerte. On distingue donc les deux cas :
        #
        #   `frontend/` absent  → rien à vérifier, on saute en le disant ;
        #   `frontend/` présent mais la scène manquante → ÉCHEC, c'est une vraie
        #                     régression et le test doit crier.
        #
        # Sans cette distinction, la seule commande qui prouve que l'image sert
        # bien les chiffres du rapport serait rouge pour une raison qui n'a
        # rien à voir avec les chiffres.
        if not os.path.isdir(os.path.join(racine, "frontend")):
            raise unittest.SkipTest(
                "`frontend/` absent (image d'exécution du backend) : le contrat "
                "avec le site ne s'applique pas ici.")
        with open(os.path.join(
            racine, "frontend", "src", "components", "scroll", "classement-scene.tsx"
        )) as f:
            cls.js = f.read()

    def _cumuls(self):
        """La formule du front, réécrite à l'identique."""
        cles = list(self.backtest["metrics_by_strategy"])
        cumuls = {c: 1.0 for c in cles}
        etapes = []
        for periode in self.backtest["period_details"]:
            for c in cles:
                cumuls[c] *= 1 + periode["returns"].get(c, 0.0)
            etapes.append(dict(cumuls))
        return cles, etapes

    def test_la_derniere_periode_reproduit_le_classement_publie(self):
        cles, etapes = self._cumuls()
        final = etapes[-1]
        for cle in cles:
            with self.subTest(strategie=cle):
                self.assertAlmostEqual(
                    final[cle] - 1.0,
                    self.backtest["metrics_by_strategy"][cle]["cumulative_return"],
                    places=9,
                    msg=f"Le tableau afficherait pour {cle} une valeur finale "
                        "différente du classement publié.",
                )

    def test_les_chiffres_de_trajectoire_sont_ceux_annonces(self):
        """Les quatre nombres affichés sous le tableau. Ils résument la scène,
        donc une dérive s'y verrait avant de se voir dans les barres."""
        cles, etapes = self._cumuls()
        meneurs, rangs_ia = [], []
        for cumuls in etapes:
            ordre = sorted(cles, key=lambda c: -cumuls[c])
            meneurs.append(ordre[0])
            rangs_ia.append(ordre.index("ia") + 1)

        changements = sum(1 for i in range(1, len(meneurs)) if meneurs[i] != meneurs[i - 1])
        self.assertEqual(changements, 10, "changements de tête")
        self.assertEqual(len(set(meneurs)), 6, "stratégies ayant mené")
        self.assertEqual(sum(1 for r in rangs_ia if r == 1), 5, "périodes où l'IA mène")
        self.assertEqual(rangs_ia[-1], 3, "rang final de l'IA")

    def test_le_front_compose_bien_les_rendements_periode_par_periode(self):
        """Un changement de convention côté front doit échouer ici plutôt que
        de dériver en silence."""
        self.assertIn("periode.returns[cle]", self.js)
        # L'étiquette AFFICHÉE, traduite avec la scène. Ce qu'elle protège est
        # inchangé : `period_details.returns` porte des rendements NETS, et
        # une scène qui les annoncerait bruts inverserait le sens du tableau
        # sans qu'aucune valeur ne soit fausse.
        self.assertIn("net of fees", self.js)

    def test_le_classement_est_bien_decroissant(self):
        """Contrôle TEXTUEL, et c'est assumé.

        Les tests précédents réimplémentent la composition en Python : ils
        vérifient donc la formule, pas le tri qui la suit. Inverser le sens du
        tri afficherait un classement à l'envers — la pire stratégie en tête —
        sans qu'aucune valeur ne soit fausse, et sans qu'aucun de ces tests ne
        bronche. Constaté en validant ce fichier par mutation.

        Exécuter le JS depuis la suite Python coûterait une dépendance et un
        moteur ; épingler l'expression coûte une ligne et attrape la faute.
        """
        self.assertIn("cumuls.get(b)! - cumuls.get(a)!", self.js,
                      "Le tri du classement doit rester décroissant.")


if __name__ == "__main__":
    unittest.main()
