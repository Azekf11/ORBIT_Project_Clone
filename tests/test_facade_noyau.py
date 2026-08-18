"""Le découpage du moteur, et les invariants qui le rendent sûr.

`black_litterman.py` faisait 3 050 lignes ; il en fait 205, et le moteur vit
dans `noyau/`. **Un découpage de cette taille est sûr ou il ne sert à rien** :
onze fichiers du dépôt lisent des dizaines d'attributs de ce module, et la
plupart des fonctions déplacées touchent le réseau — donc aucun test hors
ligne ne les exécute. Une fonction perdue en route ne se verrait qu'au
prochain lancement d'une collecte, des semaines plus tard.

Ce fichier tient les quatre invariants qui rendent le découpage réversible et
vérifiable :

  1. **la façade ré-exporte tout** ce que le paquet contient publiquement ;
  2. **aucun cycle** entre les modules — un cycle transformerait le premier
     import du projet en erreur incompréhensible ;
  3. **la façade ne contient aucune logique** : sa valeur tient entièrement à
     ce qu'elle soit vide ;
  4. **les chemins restent ancrés sur la RACINE du projet**, pas sur `noyau/`.
     C'est le piège que le déplacement crée mécaniquement, et il est
     silencieux : l'archive USDT serait cherchée dans `noyau/data/`, une
     collecte démarrerait, brûlerait du quota Groq, puis échouerait.

Aucun réseau, aucun appel de modèle.
"""

import ast
import importlib
import os
import pathlib
import unittest

RACINE = pathlib.Path(__file__).resolve().parent.parent
PAQUET = RACINE / "backend" / "noyau"

MODULES = [
    "config", "schemas", "sources", "vues", "optimiseur",
    "evaluation", "graphe", "benchmarks", "metriques", "backtest",
]


def _noms_publics(module) -> set:
    """Ce qu'un `import *` ramènerait de ce module."""
    return {n for n in dir(module) if not n.startswith("_")}


def _imports_internes(chemin: pathlib.Path) -> set:
    """Les modules du paquet qu'un fichier importe."""
    arbre = ast.parse(chemin.read_text(encoding="utf-8"))
    cibles = set()
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.ImportFrom):
            if noeud.level == 1 and noeud.module in MODULES:
                cibles.add(noeud.module)
            elif noeud.module and noeud.module.startswith("noyau."):
                cibles.add(noeud.module.split(".", 1)[1])
    return cibles


class TestLaFacadeNeCachRien(unittest.TestCase):
    """Tout ce que le paquet expose doit rester atteignable par l'ancien nom."""

    @classmethod
    def setUpClass(cls):
        cls.facade = importlib.import_module("backend.black_litterman")

    def test_chaque_nom_public_du_paquet_est_sur_la_facade(self):
        manquants = {}
        for nom in MODULES:
            module = importlib.import_module(f"backend.noyau.{nom}")
            absents = sorted(
                n for n in _noms_publics(module)
                if not hasattr(self.facade, n)
            )
            if absents:
                manquants[nom] = absents
        self.assertEqual(
            manquants, {},
            f"Des noms du paquet ne sont plus atteignables via "
            f"`import black_litterman as bl` : {manquants}. Onze fichiers du "
            "dépôt les lisent, et rien ne les préviendra avant l'exécution.",
        )

    def test_les_symboles_les_plus_lus_repondent_toujours(self):
        """Un contrôle nommément explicite en plus du contrôle exhaustif.

        Le test précédent compare des ensembles ; celui-ci nomme ce que le
        reste du dépôt appelle vraiment. Si le paquet cessait d'exporter l'un
        de ces noms, le message d'échec dirait lequel, au lieu d'afficher une
        différence d'ensembles.
        """
        attendus = [
            "TICKERS", "USDT_TICKER", "RISK_AVERSION_DELTA", "CRYPTO_DAYS_PER_YEAR",
            "N_LLM_SAMPLES", "BACKTEST_LOOKBACK_DAYS", "BACKTEST_REBALANCE_FREQUENCY_DAYS",
            "TRANSACTION_FEE_RATE", "SLIPPAGE_RATE", "STRATEGY_LABELS",
            "prior_de_marche", "optimizer_node", "ai_analyst_node", "data_fetcher_node",
            "build_graph", "fetch_all_prices", "fetch_market_caps_coingecko",
            "compute_performance_metrics", "compute_turnover", "drift_weights",
            "compute_markowitz_weights", "compute_risk_parity_weights",
            "evaluate_backtest_loop", "run_backtest_loop", "run_full_backtest",
            "compute_naive_baseline_views", "evaluate_predictions",
            "AssetView", "PortfolioViews", "PortfolioState", "GroqDailyQuotaExceeded",
        ]
        for nom in attendus:
            with self.subTest(nom=nom):
                self.assertTrue(
                    hasattr(self.facade, nom),
                    f"`bl.{nom}` a disparu de la façade.",
                )

    def test_la_facade_ne_contient_aucune_logique(self):
        """Sa valeur tient entièrement à ce qu'elle soit vide.

        Une fonction ajoutée ici échapperait au découpage, et personne ne
        saurait plus où chercher. Seul `main` a le droit d'y rester : c'est le
        point d'entrée en ligne de commande, il n'appartient à aucun module du
        moteur.
        """
        arbre = ast.parse((RACINE / "backend" / "black_litterman.py").read_text(encoding="utf-8"))
        definis = [
            n.name for n in arbre.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        ]
        self.assertEqual(
            definis, ["main"],
            f"La façade définit {definis} au lieu du seul `main`. "
            "Déplacer ces définitions dans le module du paquet qui les concerne.",
        )

    def test_la_facade_reste_courte(self):
        """Un seuil grossier, mais il attrape la dérive.

        On ne remet pas 3 000 lignes d'un coup ; on en remet quarante, puis
        soixante. La borne existe pour que la deuxième fois échoue.
        """
        lignes = (RACINE / "backend" / "black_litterman.py").read_text(encoding="utf-8").splitlines()
        self.assertLess(
            len(lignes), 320,
            f"La façade fait {len(lignes)} lignes. Elle est censée ne rien "
            "contenir : ce qui a été ajouté appartient à un module du paquet.",
        )


class TestLeGrapheDesDependances(unittest.TestCase):
    """Les dépendances vont dans un seul sens."""

    def test_aucun_cycle_entre_les_modules(self):
        arcs = {nom: _imports_internes(PAQUET / f"{nom}.py") for nom in MODULES}

        # Parcours en profondeur avec pile : le premier cycle rencontré est
        # nommé en entier, parce qu'« il y a un cycle » n'aide personne.
        etat = {}

        def descendre(noeud, chemin):
            etat[noeud] = "en cours"
            for suivant in sorted(arcs.get(noeud, ())):
                if etat.get(suivant) == "en cours":
                    boucle = chemin[chemin.index(suivant):] + [suivant]
                    self.fail("Cycle d'imports : " + " → ".join(boucle))
                if suivant not in etat:
                    descendre(suivant, chemin + [suivant])
            etat[noeud] = "fini"

        for nom in MODULES:
            if nom not in etat:
                descendre(nom, [nom])

    def test_config_ne_depend_de_personne(self):
        """C'est ce qui garantit qu'on peut lire un paramètre sans réveiller
        pandas, le réseau, ni le graphe."""
        self.assertEqual(_imports_internes(PAQUET / "config.py"), set())

    def test_le_module_des_vues_nimporte_pas_loptimiseur(self):
        """Le principe central du projet, rendu structurel : l'IA produit des
        opinions, les mathématiques allouent. Si le module des vues importait
        l'optimiseur, plus rien n'empêcherait une vue de décider d'un poids."""
        self.assertNotIn("optimiseur", _imports_internes(PAQUET / "vues.py"))

    def test_loptimiseur_nimporte_pas_le_module_des_vues(self):
        """Et réciproquement : Black-Litterman n'a pas à savoir d'où vient une
        vue. Il en reçoit une, il alloue."""
        self.assertNotIn("vues", _imports_internes(PAQUET / "optimiseur.py"))


class TestLesCheminsRestentAncresALaRacine(unittest.TestCase):
    """Le piège que le déplacement crée mécaniquement, et qui est silencieux."""

    def test_la_racine_du_projet_est_bien_la_racine(self):
        from backend.noyau import config

        self.assertEqual(
            pathlib.Path(config.RACINE_PROJET).resolve(), RACINE,
            "RACINE_PROJET pointe sur le paquet et non sur le projet : tous "
            "les chemins de données sont décalés d'un dossier.",
        )

    def test_larchive_usdt_est_cherchee_a_la_racine(self):
        """`data/` n'est pas versionné, donc absent d'un clone frais, et les
        25 premières périodes sur 31 passent obligatoirement par cette
        archive. Un chemin décalé ferait démarrer une collecte, brûler du
        quota Groq, puis échouer."""
        from backend.noyau import sources

        attendu = os.path.join(str(RACINE), "data", "usdt_usd_daily_archive.csv")
        self.assertEqual(os.path.abspath(sources.USDT_ARCHIVE_CSV), attendu)
        self.assertNotIn(
            os.sep + "noyau" + os.sep, sources.USDT_ARCHIVE_CSV,
            "Le chemin de l'archive suit le paquet au lieu du projet.",
        )

    def test_aucun_module_du_paquet_nancre_un_chemin_sur_lui_meme(self):
        """`__file__` dans `noyau/` désigne le paquet. Tout chemin de données
        doit passer par `RACINE_PROJET`, jamais par `__file__` local."""
        for nom in MODULES:
            source = (PAQUET / f"{nom}.py").read_text(encoding="utf-8")
            with self.subTest(module=nom):
                if nom == "config":
                    continue  # c'est lui qui définit RACINE_PROJET
                self.assertNotIn(
                    "__file__", source,
                    f"noyau/{nom}.py ancre un chemin sur son propre "
                    "emplacement : utiliser RACINE_PROJET.",
                )


if __name__ == "__main__":
    unittest.main()
