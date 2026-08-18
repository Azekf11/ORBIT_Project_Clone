"""Pourquoi ETH et SOL peuvent être à zéro — le MÉCANISME, épinglé.

Question posée en revue de stage : *« il n'y a jamais ETH ni SOL dans le
portefeuille »*. L'analyse complète, avec ses mesures, est dans
[`docs/architecture/open-questions.md`](../docs/architecture/open-questions.md).
Verdict : ce n'est **pas** un défaut — c'est la conséquence d'un `max_sharpe`
long-only nourri de vues systématiquement baissières sur ces deux actifs.

**Ce fichier ne teste PAS que ETH vaut zéro.** Ce serait épingler un résultat
qui dépend des vues du jour, donc un test qui casserait à la première course
d'agents — et qui, pire, empêcherait l'allocation d'évoluer. Il épingle les
quatre affirmations de la note qui, si elles devenaient fausses en silence,
rendraient l'explication mensongère :

1. ETH et SOL sont dans l'univers — l'explication « ils sont éligibles, ils
   perdent la comparaison » suppose qu'ils soient candidats ;
2. les bornes sont long-only, borne INFÉRIEURE à zéro — c'est ce qui rend un
   poids nul atteignable, et donc la solution en coin possible ;
3. aucun actif n'est exclu par défaut ;
4. le garde-fou redistribue au PRORATA, donc **il ne ressuscite jamais un
   actif que l'optimiseur a mis à zéro**. C'est l'affirmation la plus
   surprenante de la note, et la seule qui explique pourquoi le zéro survit
   aux trois profils.
"""

import ast
import inspect
import textwrap
import unittest

from backend import chemins
from backend import contraintes as ct
from backend import risk_guard as rg
from backend.noyau import config as cfg
from backend.noyau import optimiseur


class TestLUniversContientETHEtSOL(unittest.TestCase):
    """L'explication tombe si les deux actifs ne sont plus candidats."""

    def test_eth_et_sol_sont_dans_lunivers(self):
        self.assertIn("ETH-USD", cfg.TICKERS)
        self.assertIn("SOL-USD", cfg.TICKERS)

    def test_les_cinq_actifs_du_projet_sont_declares(self):
        # Le rapport cite cinq actifs : un sixième ajouté sans que la
        # documentation suive rendrait tous les chiffres publiés ambigus.
        self.assertEqual(
            cfg.TICKERS,
            ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "USDT-USD"],
        )

    def test_aucun_actif_nest_exclu_par_defaut(self):
        """Sans contrainte utilisateur, l'ensemble des exclus est VIDE.

        Si une exclusion par défaut apparaissait, « ETH n'est pas filtré »
        deviendrait faux sans qu'aucun autre test ne bronche.
        """
        vides = ct.ContraintesUtilisateur()
        self.assertEqual(list(vides.exclus), [])


class TestLesBornesSontLongOnly(unittest.TestCase):
    """La borne INFÉRIEURE à zéro est ce qui autorise un poids nul."""

    def test_la_borne_basse_est_zero_pour_tous_les_actifs(self):
        """Par l'ARBRE SYNTAXIQUE, jamais par une recherche de texte.

        ⚠️ Première version de ce test : elle filtrait les LIGNES contenant
        « weight_bounds ». Or l'affectation ouvre une compréhension sur
        plusieurs lignes, et la borne d'USDT vit deux lignes plus bas — le
        test accusait un code parfaitement sain. On interroge donc
        l'EXPRESSION affectée, pas la ligne où le nom apparaît.
        """
        arbre = ast.parse(textwrap.dedent(inspect.getsource(optimiseur.optimizer_node)))
        expressions = [
            ast.unparse(noeud.value)
            for noeud in ast.walk(arbre)
            if isinstance(noeud, ast.Assign)
            and any(
                isinstance(c, ast.Name) and c.id == "weight_bounds"
                for c in noeud.targets
            )
        ]
        self.assertTrue(expressions, "aucune affectation de weight_bounds")
        assemble = " ".join(expressions)
        # Les commentaires ont disparu à l'analyse : ce qui reste EST du code.
        self.assertIn("(0, 1)", assemble)
        self.assertIn("USDT_MAX_WEIGHT", assemble)
        # Aucune borne basse négative : autoriser la vente à découvert
        # changerait complètement la lecture d'un poids nul.
        self.assertNotIn("(-1", assemble)

    def test_le_plafond_usdt_est_une_borne_HAUTE_seulement(self):
        """USDT est le seul actif borné par le haut, et jamais par le bas."""
        self.assertGreater(cfg.USDT_MAX_WEIGHT, 0.0)
        self.assertLess(cfg.USDT_MAX_WEIGHT, 1.0)


class TestLeGardeFouNeRessusciteJamaisUnZero(unittest.TestCase):
    """La propriété qui explique pourquoi le zéro survit aux trois profils.

    Le plafond par actif redistribue l'excédent **au prorata des lignes encore
    sous leur plafond**. Une ligne à zéro reçoit donc `0 × quelque chose = 0`.
    Le garde-fou BORNE une conviction ; il n'en fabrique pas.
    """

    def test_un_actif_a_zero_reste_a_zero_sur_les_trois_profils(self):
        # Allocation volontairement concentrée : le plafond MORD sur les trois
        # profils, donc une redistribution a bien lieu — sans quoi le test
        # passerait au vert sans avoir rien exercé.
        poids = {
            "BTC-USD": 0.80,
            "ETH-USD": 0.0,
            "SOL-USD": 0.0,
            "XRP-USD": 0.10,
            "USDT-USD": 0.10,
        }
        for nom, limites in rg.PROFILS.items():
            with self.subTest(profil=nom):
                res = rg.enforce(poids, limites)
                apres = res["poids_apres"]
                self.assertTrue(
                    res["journal"],
                    f"le garde-fou n'a rien corrigé sur « {nom} » : "
                    "le test ne prouverait rien",
                )
                self.assertEqual(apres.get("ETH-USD", 0.0), 0.0)
                self.assertEqual(apres.get("SOL-USD", 0.0), 0.0)
                # Et la redistribution a bien eu lieu ailleurs.
                self.assertLess(apres["BTC-USD"], poids["BTC-USD"])
                self.assertAlmostEqual(sum(apres.values()), 1.0, places=9)

    def test_le_garde_fou_redistribue_bien_au_prorata(self):
        """Deux lignes non nulles gardent leur rapport après redistribution.

        C'est la propriété DONT découle « zéro reste zéro » : si la
        redistribution devenait uniforme, un actif à zéro recevrait une part
        et l'explication de la note tomberait.
        """
        poids = {"BTC-USD": 0.80, "ETH-USD": 0.14, "SOL-USD": 0.06}
        avant = poids["ETH-USD"] / poids["SOL-USD"]
        res = rg.enforce(poids, rg.PROFILS["modere"])
        apres = res["poids_apres"]
        self.assertTrue(res["journal"], "le plafond n'a pas mordu")
        self.assertAlmostEqual(apres["ETH-USD"] / apres["SOL-USD"], avant, places=6)


class TestCeQueLEcranAFFIRME(unittest.TestCase):
    """L'atelier explique un zéro, et son explication porte un CHIFFRE.

    La phrase affichée dit : *« over the 31 published periods, every one of the
    five is held at some point »*. C'est une affirmation sur les données
    gelées, donc elle se vérifie contre elles — sinon l'écran raconterait une
    histoire que le dépôt dément, exactement ce que le projet s'interdit.
    """

    @classmethod
    def setUpClass(cls):
        import json

        # `chemin()` et jamais un `os.path.join` maison : c'est le point
        # UNIQUE qui décide où vivent les données, et `test_chemins.py`
        # interdit à tout module d'en redériver un second.
        with open(chemins.chemin("backtest_progress.json"), encoding="utf-8") as f:
            cls.periodes = json.load(f)

    def test_chacun_des_cinq_actifs_est_detenu_au_moins_une_fois(self):
        for t in cfg.TICKERS:
            with self.subTest(actif=t):
                tenu = sum(
                    1
                    for p in self.periodes
                    if (p.get("weights") or {}).get(t, 0.0) >= 0.005
                )
                self.assertGreater(
                    tenu, 0,
                    f"{t} n'est détenu sur AUCUNE des {len(self.periodes)} "
                    "périodes : la phrase de l'atelier devient fausse.",
                )

    def test_latelier_explique_les_lignes_a_zero(self):
        """La ligne à zéro doit porter une explication, pas rien.

        On interroge l'USAGE — le rendu conditionnel — et non la seule
        présence du mot : le piège de la présence contre l'usage a déjà été
        payé plusieurs fois ici.
        """
        from pathlib import Path

        source = Path(
            chemins.chemin(
                "frontend", "src", "components", "recommandation",
                "atelier-recommandation.tsx",
            )
        ).read_text(encoding="utf-8")
        sans_commentaires = "\n".join(
            ligne for ligne in source.splitlines()
            if not ligne.lstrip().startswith(("//", "*", "/*"))
        )
        # ⚠️ Ce contrôle épinglait `l.poids < 0.0005 &&` — une TOURNURE, pas
        # un contrat. Il a rougi le jour où le seuil est devenu une fonction
        # nommée (`estAZero`), sur du code strictement meilleur. La règle du
        # dépôt est stable : un test fige un CONTRAT, jamais une écriture.
        #
        # Le contrat est : un zéro porte une explication, et l'écran distingue
        # les DEUX causes possibles.
        self.assertIn("estAZero", sans_commentaires)
        self.assertIn("considered", sans_commentaires)
        # Le mécanisme du modèle est dit une fois, sous le tableau.
        self.assertIn("aZero.length > 0 &&", sans_commentaires)
        self.assertIn("not an omission", sans_commentaires)

        # ⚠️ **Et la distinction qui manquait.** Un actif à zéro parce que
        # l'UTILISATEUR l'a exclu recevait le même texte qu'un actif que
        # l'optimiseur n'a pas voulu — et la phrase du mécanisme attribuait
        # donc à l'optimiseur ce qu'une règle de l'utilisateur avait fait.
        # C'est la pire forme du reproche déjà reçu sur les préférences : non
        # seulement l'écran n'aidait pas à voir qu'elles avaient mordu, il
        # disait le contraire.
        self.assertIn("exclusParLutilisateur", sans_commentaires)
        self.assertIn("not by the model", sans_commentaires)
        # La liste vient des contraintes RÉELLEMENT appliquées, transportées
        # par la réponse — jamais des préférences courantes du profil, qui ont
        # pu changer depuis le calcul.
        self.assertIn("contraintes_utilisateur", sans_commentaires)
        # Et les exclusions SORTENT du décompte du mécanisme, sinon la phrase
        # « l'optimiseur n'en a pas voulu » les nomme encore.
        self.assertIn("!exclusParLutilisateur.has(l.ticker)", sans_commentaires)

    def test_latelier_explique_aussi_les_PRESENCES(self):
        """⚠️ L'écran expliquait les absences et jamais les présences.

        La vue de l'IA n'était rendue que sous la garde du zéro : on lisait
        BTC à 45 % sans un mot sur ce qui l'avait poussé là, alors que la
        donnée est dans la réponse pour CHAQUE actif. Une ligne à 45 % n'est
        pas plus évidente qu'une ligne à 0 %.
        """
        from pathlib import Path

        source = Path(
            chemins.chemin(
                "frontend", "src", "components", "recommandation",
                "atelier-recommandation.tsx",
            )
        ).read_text(encoding="utf-8")
        sans_commentaires = "\n".join(
            ligne for ligne in source.splitlines()
            if not ligne.lstrip().startswith(("//", "*", "/*"))
        )
        bloc = sans_commentaires.split("{lignes.map((l) => (")[1][:2000]
        # Le sous-libellé n'est plus sous la garde du zéro.
        self.assertIn("AI view ${formatPercentPlain(l.vue.vue, 1)}", bloc)
        self.assertNotIn("{l.poids < 0.0005 && (", bloc)


if __name__ == "__main__":
    unittest.main()
