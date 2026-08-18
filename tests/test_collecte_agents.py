"""La collecte du bras multi-agents, pour la partie qui se teste hors ligne.

Ce script coûtera deux à trois jours de quota Groq à faire tourner. Une
erreur de structure découverte à la fin de la collecte imposerait de tout
recommencer — c'est exactement ce qui s'est produit avec les confiances
absentes de la campagne v1.

Les tests portent donc sur tout ce qui n'appelle aucun modèle : la grille de
dates, la reprise, l'extraction des champs, et surtout le rejet des périodes
incomplètes. L'appel LLM lui-même est déjà exercé par `agents/run_agents.py`.
"""

import contextlib
import io
import json
import os
import tempfile
import unittest

from backend import collect_agents_campaign as collecte

TICKERS = ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "USDT-USD"]


def _plan(**kwargs):
    """`collecter(dry_run=True)`, sans déverser son plan dans la sortie des tests.

    Le plan fait 40 lignes et trois tests l'appellent : sans ça, la sortie du
    filet devient illisible, et un filet illisible est un filet qu'on ne lit
    plus. La fonction imprime volontairement — c'est son intérêt en usage
    réel — donc c'est au test de se taire, pas à elle.
    """
    with contextlib.redirect_stdout(io.StringIO()):
        return collecte.collecter(dry_run=True, **kwargs)


def _rapport_agents(date="2024-01-01", complet=True):
    """Rapport minimal au format de `agents/run_agents.run`."""
    agents_actifs = [
        {
            "ticker": t, "agent": f"agent_{t[:3].lower()}", "vue_moyenne_pct": 3.0 + i,
            "dispersion_pct": 0.5, "confiance": 0.8, "echantillons_pct": [3.0 + i] * 3,
            "n_echantillons_reussis": 3, "signal_majoritaire": "haussier",
            "modele": "llama-3.1-8b",
        }
        for i, t in enumerate(TICKERS if complet else TICKERS[:2])
    ]
    return {
        "genere_le": "2026-08-03 10:00:00",
        "mode": "backtest",
        "date_analyse": date,
        "allocation": {t: 0.2 for t in TICKERS} if complet else {},
        "agents_actifs": agents_actifs,
        "vues_consolidees": {
            t: {"vue_pct": 2.0, "confiance": 0.7, "source": "arbitrage agent mère",
                "vue_specialiste_pct": 3.0, "vue_proposee_pct": 2.0, "attenuation": 0.667}
            for t in TICKERS
        },
        "macro": {"regime": "neutre"},
        "agent_mere": {"niveau_de_conviction": "moyen"},
        "fournisseurs": {"modele_vues": "llama-3.1-8b"},
        "duree_execution_s": 142.0,
        "erreurs": [],
        "bl_diagnostics": {
            "risk_aversion_delta": 2.5,
            "horizon_days": 30,
            "scale": 1.0,
            "covariance": {a: {b: (0.02 if a == b else 0.01) for b in TICKERS}
                           for a in TICKERS},
            "per_asset": {
                t: {"prior": 0.04, "view": 0.02, "posterior": 0.03,
                    "confidence": 0.7, "market_cap": 1e12, "volatility": 0.14}
                for t in TICKERS
            },
        },
    }


# Grille de référence : la vraie porte `naive_views`, recopiées du bras A.
GRILLE = {"rebalance_date": "2024-01-01", "next_date": "2024-01-31",
          "lookback_days": 180, "horizon_days": 30,
          "naive_views": {t: 0.01 for t in TICKERS}}


class TestGrilleDeDates(unittest.TestCase):
    """La grille doit être celle du bras A, pas une grille régénérée."""

    def test_la_grille_reprend_exactement_les_dates_publiees(self):
        grille = collecte.charger_grille()
        with open(collecte.PROGRESS_SOURCE) as f:
            source = json.load(f)
        self.assertEqual(len(grille), len(source))
        self.assertEqual(
            [g["rebalance_date"] for g in grille],
            sorted(p["rebalance_date"] for p in source),
            "Deux bras évalués sur des dates différentes ne se comparent pas.",
        )

    def test_la_grille_est_triee(self):
        grille = collecte.charger_grille()
        dates = [g["rebalance_date"] for g in grille]
        self.assertEqual(dates, sorted(dates))

    def test_une_grille_de_campagne_v1_est_refusee(self):
        """v1 ne stockait ni lookback ni horizon : s'y caler serait faux."""
        with tempfile.TemporaryDirectory() as dossier:
            chemin = os.path.join(dossier, "v1.json")
            with open(chemin, "w") as f:
                json.dump([{"rebalance_date": "2024-01-01", "next_date": "2024-01-31"}], f)
            with self.assertRaises(collecte.GrilleIndisponible) as ctx:
                collecte.charger_grille(chemin)
            self.assertIn("v1", str(ctx.exception))

    def test_un_fichier_absent_est_refuse_avec_un_message_utile(self):
        with self.assertRaises(collecte.GrilleIndisponible) as ctx:
            collecte.charger_grille("/nexiste/pas.json")
        self.assertIn("/nexiste/pas.json", str(ctx.exception),
                      "Le message doit nommer le fichier cherché : c'est la seule "
                      "façon de voir qu'on regarde au mauvais endroit.")


class TestIndependanceAuDossierCourant(unittest.TestCase):
    """Le script se lance par chemin absolu, depuis n'importe où.

    Régression réelle : lancé depuis le dossier PARENT du projet, il annonçait
    « le bras A n'existe pas » alors que le fichier était bien là — les chemins
    étaient résolus depuis le terminal, pas depuis le script.
    """

    def test_les_chemins_sont_absolus(self):
        self.assertTrue(os.path.isabs(collecte.PROGRESS_SOURCE))
        self.assertTrue(os.path.isabs(collecte.OUTPUT_FILE))

    def test_la_grille_se_charge_depuis_un_dossier_etranger(self):
        origine = os.getcwd()
        with tempfile.TemporaryDirectory() as ailleurs:
            try:
                os.chdir(ailleurs)
                grille = collecte.charger_grille()
            finally:
                os.chdir(origine)
        self.assertEqual(len(grille), 31)

    def test_le_plan_saffiche_depuis_un_dossier_etranger(self):
        """Le chemin complet, `collecter()` compris — pas seulement le chargement."""
        origine = os.getcwd()
        with tempfile.TemporaryDirectory() as ailleurs:
            try:
                os.chdir(ailleurs)
                resultat = _plan()
            finally:
                os.chdir(origine)
        self.assertEqual(resultat["grille"], 31)


class TestRepriseApresInterruption(unittest.TestCase):
    """Le quota s'épuise en cours de route : c'est le cas normal."""

    def test_aller_retour_sur_disque(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = os.path.join(dossier, "campagne.json")
            periodes = {
                "2024-03-01": {"rebalance_date": "2024-03-01", "weights": {}},
                "2024-01-01": {"rebalance_date": "2024-01-01", "weights": {}},
            }
            collecte.enregistrer(periodes, chemin)
            relu = collecte.charger_deja_collecte(chemin)
            self.assertEqual(set(relu), set(periodes))

    def test_le_fichier_est_ecrit_trie(self):
        """Un fichier dans le désordre rendrait le max drawdown faux, comme
        dans le bras A où le tri est refait à l'évaluation."""
        with tempfile.TemporaryDirectory() as dossier:
            chemin = os.path.join(dossier, "campagne.json")
            collecte.enregistrer({
                "2024-03-01": {"rebalance_date": "2024-03-01"},
                "2024-01-01": {"rebalance_date": "2024-01-01"},
            }, chemin)
            with open(chemin) as f:
                dates = [p["rebalance_date"] for p in json.load(f)]
            self.assertEqual(dates, sorted(dates))

    def test_aucun_fichier_donne_une_reprise_vide(self):
        self.assertEqual(collecte.charger_deja_collecte("/nexiste/pas.json"), {})

    def test_aucun_temporaire_ne_survit(self):
        """L'écriture est atomique : pas de .tmp abandonné."""
        with tempfile.TemporaryDirectory() as dossier:
            chemin = os.path.join(dossier, "campagne.json")
            collecte.enregistrer({"2024-01-01": {"rebalance_date": "2024-01-01"}}, chemin)
            self.assertEqual(os.listdir(dossier), ["campagne.json"])


class TestExtraction(unittest.TestCase):
    """Ce qu'on garde décide de ce qu'on pourra analyser plus tard."""

    def setUp(self):
        self.grille = dict(GRILLE)
        self.periode = collecte.extraire_periode(_rapport_agents(), self.grille)

    def test_les_vues_par_specialiste_sont_conservees(self):
        """LE point de ce script.

        Sans ce bloc, l'ablation « agent mère contre moyenne arithmétique »
        resterait impossible et imposerait une troisième collecte — le piège
        exact des confiances absentes de v1.
        """
        specialistes = self.periode["vues_par_specialiste"]
        self.assertEqual(set(specialistes), set(TICKERS))
        for _t, bloc in specialistes.items():
            self.assertIn("vue_pct", bloc)
            self.assertIn("echantillons_pct", bloc)
            self.assertIn("dispersion_pct", bloc)
            self.assertIn("confiance", bloc)

    def test_larbitrage_de_lagent_mere_est_traçable(self):
        """Ce qu'il a proposé, ce qui a été appliqué, et le facteur retenu."""
        for _t, bloc in self.periode["arbitrage_agent_mere"].items():
            self.assertIn("vue_proposee_pct", bloc)
            self.assertIn("vue_appliquee_pct", bloc)
            self.assertIn("attenuation", bloc)

    def test_le_format_est_celui_du_bras_a(self):
        """Les deux campagnes doivent s'évaluer avec le même code."""
        for cle in ("rebalance_date", "next_date", "lookback_days", "horizon_days",
                    "weights", "ai_views", "ai_confidences"):
            self.assertIn(cle, self.periode)

    def test_les_vues_sont_converties_en_decimal(self):
        """Le bras A stocke des décimaux, la chaîne d'agents des points de %.

        Mélanger les deux unités donnerait des vues cent fois trop grandes —
        le genre d'erreur qui ne se voit qu'au moment où l'allocation devient
        inexplicable.
        """
        for _t, v in self.periode["ai_views"].items():
            self.assertAlmostEqual(v, 0.02, places=9)


class TestEntreesDuModeleConservees(unittest.TestCase):
    """LE point qui a failli coûter une seconde campagne.

    Stocker les poids sans les entrées qui les ont produits, c'est garder la
    réponse et jeter l'énoncé. Toute question posée après la collecte — « et si
    la confiance valait 0,20 ? », « quels poids donnerait la moyenne des
    spécialistes ? » — exigerait alors de rappeler Binance, Kraken et CoinGecko
    des mois plus tard, sur une machine qui n'a peut-être plus les clés.

    C'est le piège des confiances absentes de v1, déplacé d'un cran : v1 avait
    gardé les sorties et perdu la mesure ; ici on garderait la sortie et on
    perdrait les ENTRÉES.
    """

    def setUp(self):
        self.periode = collecte.extraire_periode(_rapport_agents(), dict(GRILLE))

    def test_les_capitalisations_et_volatilites_sont_conservees(self):
        par_actif = self.periode["bl_diagnostics"]["per_asset"]
        self.assertEqual(set(par_actif), set(TICKERS))
        for t, bloc in par_actif.items():
            self.assertIsNotNone(bloc["market_cap"], f"{t} sans capitalisation")
            self.assertIsNotNone(bloc["volatility"], f"{t} sans volatilité")

    def test_la_matrice_de_covariance_est_conservee(self):
        """La diagonale ne suffit pas : sans les corrélations, rejouer BL hors
        ligne obligerait à reconstituer R depuis les rendements RÉALISÉS —
        donc avec du futur par rapport à la période testée."""
        cov = self.periode["bl_diagnostics"]["covariance"]
        self.assertEqual(set(cov), set(TICKERS))
        for a in TICKERS:
            self.assertEqual(set(cov[a]), set(TICKERS))
            self.assertAlmostEqual(cov[a][a], cov[a][a])  # diagonale présente

    def test_une_covariance_partielle_declenche_une_recollecte(self):
        p = collecte.extraire_periode(_rapport_agents(), dict(GRILLE))
        del p["bl_diagnostics"]["covariance"]["SOL-USD"]
        self.assertIn("covariance", collecte.motif_de_recollecte(p))

    def test_les_parametres_du_modele_sont_conserves(self):
        """Sans delta ni horizon, la chaîne prior -> Idzorek n'est pas rejouable."""
        diagnostics = self.periode["bl_diagnostics"]
        self.assertIn("risk_aversion_delta", diagnostics)
        self.assertIn("horizon_days", diagnostics)

    def test_les_vues_naives_viennent_du_bras_a(self):
        """`evaluate_backtest_loop` les lit en dur : sans elles, KeyError.

        Les recopier n'est pas une contamination — elles sont une fonction
        déterministe du prix, identique pour tous les bras.
        """
        self.assertEqual(self.periode["naive_views"], GRILLE["naive_views"])

    def test_la_grille_transporte_les_vues_naives(self):
        grille = collecte.charger_grille()
        self.assertTrue(
            all(g["naive_views"] for g in grille),
            "Le bras A les stocke : les perdre au chargement serait absurde.",
        )


class TestRecollecteDesPeriodesIncompletes(unittest.TestCase):
    """Une période collectée avant ce correctif doit se refaire toute seule.

    La reprise ne peut pas se contenter de « cette date est déjà là » : une
    période sans les entrées du modèle est de la donnée morte, et la garder
    condamnerait toute la campagne à ne s'analyser qu'avec le réseau.
    """

    def _valide(self):
        return collecte.extraire_periode(_rapport_agents(), dict(GRILLE))

    def test_une_periode_complete_ne_declenche_rien(self):
        self.assertIsNone(collecte.motif_de_recollecte(self._valide()))

    def test_une_periode_sans_diagnostics_est_refaite(self):
        p = self._valide()
        del p["bl_diagnostics"]
        self.assertIn("bl_diagnostics", collecte.motif_de_recollecte(p))

    def test_une_capitalisation_manquante_est_detectee(self):
        """Le bloc peut être là et vide de ce qui compte."""
        p = self._valide()
        p["bl_diagnostics"]["per_asset"]["SOL-USD"]["market_cap"] = None
        self.assertIn("SOL-USD", collecte.motif_de_recollecte(p))

    def test_une_volatilite_manquante_est_detectee(self):
        p = self._valide()
        p["bl_diagnostics"]["per_asset"]["XRP-USD"]["volatility"] = None
        self.assertIn("XRP-USD", collecte.motif_de_recollecte(p))

    def test_des_vues_naives_absentes_sont_detectees(self):
        p = self._valide()
        p["naive_views"] = None
        self.assertIn("naive_views", collecte.motif_de_recollecte(p))

    def test_la_reprise_replanifie_reellement_une_periode_morte(self):
        """Le comportement de bout en bout, pas seulement le prédicat.

        Une période périmée sur disque doit RÉAPPARAÎTRE dans les restantes.
        C'est ce qui transforme un correctif en sauvetage de campagne.
        """
        morte = self._valide()
        morte["rebalance_date"] = "2024-01-01"
        del morte["bl_diagnostics"]

        with tempfile.TemporaryDirectory() as dossier:
            chemin = os.path.join(dossier, "campagne.json")
            collecte.enregistrer({"2024-01-01": morte}, chemin)
            original = collecte.OUTPUT_FILE
            try:
                collecte.OUTPUT_FILE = chemin
                plan = _plan()
            finally:
                collecte.OUTPUT_FILE = original

        self.assertEqual(plan["deja"], 0, "La période morte a été comptée comme acquise.")
        self.assertEqual(plan["restantes"], 31, "Elle n'a pas été replanifiée.")

    def test_periode_exploitable_rejette_aussi_ces_cas(self):
        """Les deux contrôles doivent être cohérents, sinon une période
        passerait la collecte pour être rejetée à l'analyse."""
        p = self._valide()
        del p["bl_diagnostics"]
        self.assertIsNotNone(collecte.periode_exploitable(p, TICKERS))


class TestRejetDesPeriodesIncompletes(unittest.TestCase):
    """Une période partielle stockée en silence fabrique un trou invisible."""

    def _periode(self, **surcharges):
        base = collecte.extraire_periode(_rapport_agents(), dict(GRILLE))
        base.update(surcharges)
        return base

    def test_une_periode_complete_est_acceptee(self):
        self.assertIsNone(collecte.periode_exploitable(self._periode(), TICKERS))

    def test_une_allocation_vide_est_rejetee(self):
        motif = collecte.periode_exploitable(self._periode(weights={}), TICKERS)
        self.assertIsNotNone(motif)

    def test_un_actif_manquant_dans_lallocation_est_rejete(self):
        motif = collecte.periode_exploitable(
            self._periode(weights={t: 0.25 for t in TICKERS[:4]}), TICKERS
        )
        self.assertIn("absents", motif)

    def test_des_poids_qui_ne_somment_pas_a_un_sont_rejetes(self):
        motif = collecte.periode_exploitable(
            self._periode(weights={t: 0.1 for t in TICKERS}), TICKERS
        )
        self.assertIn("somment", motif)

    def test_labsence_de_vues_de_specialistes_est_rejetee(self):
        """Sans elles, la période ne sert pas l'objectif du script."""
        motif = collecte.periode_exploitable(self._periode(vues_par_specialiste={}), TICKERS)
        self.assertIn("ablation", motif)

    def test_un_specialiste_manquant_est_rejete(self):
        partielle = collecte.extraire_periode(
            _rapport_agents(complet=False), dict(GRILLE)
        )
        partielle["weights"] = {t: 0.2 for t in TICKERS}
        motif = collecte.periode_exploitable(partielle, TICKERS)
        self.assertIn("spécialistes manquants", motif)


class TestPlanSansAppel(unittest.TestCase):

    def test_le_dry_run_nappelle_aucun_modele(self):
        """Il doit pouvoir tourner sans clé d'API ni réseau."""
        resultat = _plan()
        self.assertTrue(resultat["dry_run"])
        self.assertEqual(resultat["grille"], 31)

    def test_le_plan_reste_coherent_pendant_la_collecte(self):
        """Invariant, pas photographie d'un instant.

        Écrire « restantes == 31 » ferait échouer le filet dès la première
        période collectée — un test rouge par construction pendant les deux ou
        trois jours de campagne, donc un test qu'on finirait par ignorer.
        """
        resultat = _plan()
        self.assertEqual(resultat["restantes"] + resultat["deja"], resultat["grille"])


if __name__ == "__main__":
    unittest.main()


class TestLaCampagneConserveLePourquoi(unittest.TestCase):
    """Les six questions du relecteur : quel agent, quelle date, quelle vue,
    quelle confiance, quelle allocation, quel rendement — **et pourquoi**.

    Les cinq premières se répondent par des nombres, et elles étaient déjà
    couvertes. La sixième ne se reconstitue par aucun calcul : le raisonnement
    d'un spécialiste n'existe que dans `agents_report.json`, qui ne garde que
    la DERNIÈRE exécution et sera écrasé par la période suivante quelques
    minutes plus tard.

    Sans cette copie, un écart entre les bras C et D se constate sans jamais
    pouvoir s'expliquer.
    """

    @classmethod
    def setUpClass(cls):
        racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(racine, "agents_report.json")) as f:
            cls.rapport = json.load(f)
        cls.grille = collecte.charger_grille()[0]
        cls.periode = collecte.extraire_periode(cls.rapport, cls.grille)

    def test_le_raisonnement_de_chaque_specialiste_est_conserve(self):
        specialistes = self.periode["vues_par_specialiste"]
        self.assertTrue(specialistes)
        for ticker, bloc in specialistes.items():
            with self.subTest(ticker=ticker):
                self.assertIn("raisonnement", bloc)
                self.assertIn("risque_principal", bloc)

    def test_la_note_macro_complete_est_conservee(self):
        """C'est l'entrée COMMUNE aux cinq spécialistes et à l'agent mère.
        Réduite à son étiquette, elle ne permet plus de distinguer « ils ont lu
        le même contexte » de « ils ont lu le même mot »."""
        macro = self.periode.get("macro")
        if self.rapport.get("macro"):
            self.assertIsNotNone(macro)
            self.assertIn("synthese", macro)
            self.assertIn("facteurs_favorables", macro)

    def test_ce_que_lagent_mere_a_ecrit_est_conserve(self):
        """Le composant dont le bras D mesure l'apport."""
        if self.rapport.get("agent_mere"):
            mere = self.periode.get("agent_mere")
            self.assertIsNotNone(mere)
            self.assertIn("lecture_globale", mere)
            self.assertIn("desaccords_notables", mere)

    def test_les_six_questions_du_relecteur_trouvent_leur_reponse(self):
        """Le contrôle d'ensemble, formulé comme la demande l'a été."""
        p = self.periode
        self.assertTrue(p["vues_par_specialiste"], "quel agent")
        self.assertTrue(p["rebalance_date"], "quelle date")
        self.assertTrue(p["ai_views"], "quelle vue")
        self.assertTrue(p["ai_confidences"], "quelle confiance")
        self.assertTrue(p["weights"], "quelle allocation")
        # « Quel rendement » se calcule depuis `next_date` et les prix : c'est
        # `evaluate_backtest_loop` qui le fait, avec les mêmes dates que le
        # bras A. La période doit donc porter sa date de fin.
        self.assertTrue(p["next_date"], "quel rendement")
        pourquoi = [b.get("raisonnement") for b in p["vues_par_specialiste"].values()]
        self.assertTrue(any(pourquoi), "pourquoi")
