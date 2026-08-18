"""Ce que le backtest teste — et ce qu'il ne teste pas.

Le projet contient deux systèmes de production de vues : un analyste LLM
unique échantillonné dix fois (`black_litterman.py`), et une chaîne de dix
agents (`agents/`). **Seul le premier a produit les 31 périodes publiées.**

Cette distinction est facile à perdre : la chaîne d'agents est la partie la
plus visible du projet, et rien dans les chiffres n'indique qu'elle n'est pas
celle qui les produit. Ces tests épinglent la frontière pour qu'un import
ajouté par commodité ne la brouille pas en silence — et pour que
`docs/research/ce-que-le-backtest-teste-vraiment.md` reste exact.
"""

import ast
import pathlib
import unittest

RACINE = pathlib.Path(__file__).resolve().parent.parent


def _imports_de(chemin: pathlib.Path) -> set:
    """Modules importés par un fichier, sans l'exécuter."""
    arbre = ast.parse(chemin.read_text())
    modules = set()
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Import):
            modules.update(alias.name.split(".")[0] for alias in noeud.names)
        elif isinstance(noeud, ast.ImportFrom) and noeud.module:
            modules.add(noeud.module.split(".")[0])
    return modules


class TestFrontiereEntreLesDeuxSystemes(unittest.TestCase):

    def test_le_coeur_quantitatif_nimporte_pas_la_chaine_dagents(self):
        """LE test de cette page.

        Si le moteur se mettait à importer `agents/`, la frontière deviendrait
        floue et la phrase « le backtest n'utilise pas les agents » deviendrait
        fausse sans que rien ne le signale.

        **Le contrôle porte sur TOUT le paquet `noyau/`, pas seulement sur la
        façade.** Depuis le découpage, `black_litterman.py` ne contient plus
        que des ré-exports : vérifier ce seul fichier laisserait dix modules
        libres d'importer ce qu'ils veulent, et le test le plus important du
        projet ne protégerait plus rien.
        """
        fichiers = [RACINE / "backend" / "black_litterman.py"]
        fichiers += sorted((RACINE / "backend" / "noyau").glob("*.py"))
        self.assertGreater(len(fichiers), 5, "Le paquet noyau/ est introuvable.")

        for chemin in fichiers:
            with self.subTest(fichier=chemin.name):
                self.assertNotIn(
                    "agents", _imports_de(chemin),
                    f"{chemin.name} importe agents/ : le backtest et la chaîne "
                    "multi-agents ne sont plus séparés, et la documentation "
                    "qui l'affirme est devenue fausse.",
                )

    def test_le_graphe_du_backtest_a_bien_trois_noeuds(self):
        """3 nœuds : data_fetcher -> ai_analyst -> optimizer.

        Pas dix agents. C'est ce graphe qui a produit les 31 périodes.
        """
        # `build_graph` vit dans `noyau/graphe.py` depuis le découpage.
        source = (RACINE / "backend" / "noyau" / "graphe.py").read_text()
        debut = source.index("def build_graph(")
        corps = source[debut:debut + 900]
        noeuds = [ligne for ligne in corps.splitlines() if "graph.add_node(" in ligne]
        self.assertEqual(
            len(noeuds), 3,
            f"Le graphe du backtest compte {len(noeuds)} nœuds au lieu de 3 : "
            "mettre à jour docs/research/ce-que-le-backtest-teste-vraiment.md.",
        )
        for attendu in ("data_fetcher", "ai_analyst", "optimizer"):
            self.assertTrue(any(f'"{attendu}"' in n for n in noeuds), attendu)

    def test_les_deux_systemes_nechantillonnent_pas_pareil(self):
        """10 échantillons pour l'analyste unique, 3 par actif pour les agents.

        Cet écart fait partie de ce qui rend les deux bras non comparables en
        l'état : une ablation devra le neutraliser ou le documenter.
        """
        import backend.black_litterman as bl
        from backend.agents import config

        self.assertEqual(bl.N_LLM_SAMPLES, 10)
        self.assertEqual(config.N_SAMPLES_PER_ASSET, 3)
        self.assertNotEqual(bl.N_LLM_SAMPLES, config.N_SAMPLES_PER_ASSET)


class TestCeQueContiennentLesFichiers(unittest.TestCase):
    """Les données disponibles limitent les ablations possibles."""

    def test_le_rapport_dagents_ne_couvre_quune_seule_date(self):
        """Il n'y a donc aucune série temporelle du bras multi-agents."""
        import json
        import os

        if not os.path.exists(RACINE / "agents_report.json"):
            self.skipTest("agents_report.json absent.")
        with open(RACINE / "agents_report.json") as f:
            rapport = json.load(f)

        self.assertIsInstance(rapport.get("allocation"), dict)
        self.assertIn("date_analyse", rapport)

    def test_les_vues_par_specialiste_ne_sont_pas_stockees_dans_le_backtest(self):
        """Ce qui rend l'ablation « agent mère contre moyenne » impossible.

        Même piège que les confiances absentes de la campagne v1, qui avaient
        rendu la calibration impossible avant recollecte. Le test existe pour
        que la limite soit connue AVANT de lancer une campagne, pas après.
        """
        import json
        import os

        chemin = RACINE / "backtest_progress.json"
        if not os.path.exists(chemin):
            self.skipTest("backtest_progress.json absent.")
        with open(chemin) as f:
            periodes = json.load(f)

        premiere = periodes[0]
        self.assertNotIn(
            "vues_par_specialiste", premiere,
            "Les vues par spécialiste sont désormais stockées : l'ablation "
            "« agent mère contre moyenne arithmétique » devient possible, et "
            "docs/research/ce-que-le-backtest-teste-vraiment.md doit être revu.",
        )
        # Ce qui EST stocké : les vues consolidées, une par actif.
        self.assertIn("ai_views", premiere)
        self.assertIn("ai_confidences", premiere)


if __name__ == "__main__":
    unittest.main()
