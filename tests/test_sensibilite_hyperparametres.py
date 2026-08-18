"""L'expérience 16 — et d'abord l'erreur qui a invalidé son premier balayage.

Note complète :
[`docs/research/sensibilite-hyperparametres.md`](../docs/research/sensibilite-hyperparametres.md).

**Ce que ce fichier protège en priorité n'est pas un résultat, c'est un
CONTRÔLE.** Le premier balayage rendait un pic parfait sur la valeur par
défaut du projet — le tableau le plus convaincant qu'on puisse produire, et
entièrement faux. Deux causes se masquaient l'une l'autre :

1. une erreur d'unité d'un facteur 100 (`echantillons_pct` est en POINTS, la
   formule veut σ en DÉCIMAL) ;
2. un court-circuit qui renvoyait les confiances STOCKÉES au défaut et les
   RECALCULAIT ailleurs — donc le défaut était le seul point juste, ce qui
   fabriquait le pic.

Les tests ci-dessous rendent les deux impossibles à réintroduire en silence.
"""

import unittest

from backend import hyperparam_sensitivity as hp
from backend.noyau import config as cfg


class TestLUniteDeLaDispersion(unittest.TestCase):
    """σ en DÉCIMAL, jamais en points — l'erreur qui a coûté un balayage."""

    # Un couple réel de la campagne : trois échantillons en points de
    # pourcentage, et la confiance que la collecte en a tirée.
    ECHANTILLONS = [1.0, 2.0, 2.0]
    CONFIANCE_STOCKEE = 0.9719

    def test_le_recalcul_reproduit_la_confiance_stockee(self):
        obtenue = hp.confiance_depuis_echantillons(
            self.ECHANTILLONS, cfg.LLM_CONFIDENCE_SCALE, 1
        )
        self.assertAlmostEqual(obtenue, self.CONFIANCE_STOCKEE, places=4)

    def test_lunite_en_points_serait_grossierement_fausse(self):
        """Le témoin : en points, la confiance s'effondre à ~0,26.

        Sans ce test, réintroduire l'erreur ne casserait rien d'évident — elle
        produit des nombres parfaitement plausibles.
        """
        obtenue = hp.confiance_depuis_echantillons(
            self.ECHANTILLONS, cfg.LLM_CONFIDENCE_SCALE, 1
        )
        self.assertGreater(
            obtenue, 0.9,
            "la confiance recalculée s'effondre : σ est probablement traité "
            "en POINTS de pourcentage au lieu de décimal",
        )

    def test_une_dispersion_nulle_donne_une_confiance_de_un(self):
        self.assertEqual(hp.confiance_depuis_echantillons([2.0, 2.0, 2.0], 5.0, 1), 1.0)

    def test_moins_de_deux_echantillons_ne_rend_RIEN(self):
        """`None`, jamais une valeur inventée — principe n°1."""
        self.assertIsNone(hp.confiance_depuis_echantillons([], 5.0, 1))
        self.assertIsNone(hp.confiance_depuis_echantillons([1.0], 5.0, 1))
        # ddof qui consomme tous les degrés de liberté : pas de repli non plus.
        self.assertIsNone(hp.confiance_depuis_echantillons([1.0, 2.0], 5.0, 2))

    def test_une_echelle_plus_grande_baisse_la_confiance(self):
        """Le SENS de la formule, pas seulement sa valeur en un point."""
        faible = hp.confiance_depuis_echantillons(self.ECHANTILLONS, 1.0, 1)
        forte = hp.confiance_depuis_echantillons(self.ECHANTILLONS, 20.0, 1)
        self.assertGreater(faible, forte)


class TestAucunCourtCircuitSurLeDefaut(unittest.TestCase):
    """Le défaut doit être calculé comme les autres points, sinon il ment."""

    def test_la_source_ne_renvoie_pas_les_confiances_stockees_au_defaut(self):
        """Par l'ARBRE SYNTAXIQUE : un commentaire citant le motif ne compte pas.

        La première version portait
        `if (echelle, ddof) == (DEFAUTS[...], DEFAUTS[...]): return vues, stockees`.
        C'est exactement cette forme qui a fabriqué un pic sur la valeur du
        projet.
        """
        import ast
        import inspect
        import textwrap

        arbre = ast.parse(
            textwrap.dedent(inspect.getsource(hp._vues_et_confiances_c))
        )
        for noeud in ast.walk(arbre):
            if not isinstance(noeud, ast.If):
                continue
            condition = ast.unparse(noeud.test)
            corps = " ".join(ast.unparse(n) for n in noeud.body)
            interdit = (
                "echelle" in condition
                and "ddof" in condition
                and "return" in corps
            )
            self.assertFalse(
                interdit,
                "un raccourci renvoie les confiances stockées quand les "
                "paramètres valent le défaut : le point par défaut ne serait "
                "plus comparable aux autres.",
            )


class TestLesDefautsViennentDuMoteur(unittest.TestCase):
    """Des copies dériveraient, et le balayage parlerait d'un autre modèle."""

    def test_les_valeurs_de_reference_sont_celles_du_moteur(self):
        self.assertEqual(
            hp.DEFAUTS["echelle_confiance"], float(cfg.LLM_CONFIDENCE_SCALE)
        )
        self.assertEqual(hp.DEFAUTS["tau"], float(cfg.TAU_BLACK_LITTERMAN))
        self.assertEqual(hp.DEFAUTS["plafond_usdt"], float(cfg.USDT_MAX_WEIGHT))

    def test_les_defauts_sont_LUS_du_moteur_et_non_recopies(self):
        """L'égalité de valeur ne suffit pas — c'est la LECTURE qu'on exige.

        ⚠️ Ce test existe parce qu'une mutation a SURVÉCU : remplacer
        `float(LLM_CONFIDENCE_SCALE)` par le littéral `5.0` passait le test
        ci-dessus, puisque les deux valent 5,0 aujourd'hui. Une copie ne
        diverge qu'au jour où le moteur bouge — et ce jour-là, le balayage
        parlerait d'un modèle que plus personne n'exécute. On interroge donc
        l'ARBRE SYNTAXIQUE : `DEFAUTS` doit contenir des NOMS, pas des nombres.
        """
        import ast
        import inspect

        arbre = ast.parse(inspect.getsource(hp))
        defauts = next(
            (
                n.value
                for n in ast.walk(arbre)
                if isinstance(n, ast.Assign)
                and any(
                    isinstance(c, ast.Name) and c.id == "DEFAUTS" for c in n.targets
                )
            ),
            None,
        )
        self.assertIsNotNone(defauts, "DEFAUTS introuvable")
        attendus = {
            "echelle_confiance": "LLM_CONFIDENCE_SCALE",
            "tau": "TAU_BLACK_LITTERMAN",
            "plafond_usdt": "USDT_MAX_WEIGHT",
        }
        valeurs = {
            cle.value: ast.unparse(v)
            for cle, v in zip(defauts.keys, defauts.values, strict=True)
            if isinstance(cle, ast.Constant)
        }
        for cle, nom_attendu in attendus.items():
            with self.subTest(parametre=cle):
                self.assertIn(
                    nom_attendu, valeurs.get(cle, ""),
                    f"`DEFAUTS[{cle!r}]` vaut `{valeurs.get(cle)}` : c'est une "
                    f"COPIE, pas une lecture de `{nom_attendu}`.",
                )

    def test_chaque_plage_contient_la_valeur_du_projet(self):
        """Un balayage qui saute son propre point de référence ne se lit pas."""
        for nom, defaut in (
            ("echelle_confiance", hp.DEFAUTS["echelle_confiance"]),
            ("tau", hp.DEFAUTS["tau"]),
            ("plafond_usdt", hp.DEFAUTS["plafond_usdt"]),
            ("ddof", hp.DEFAUTS["ddof"]),
        ):
            with self.subTest(parametre=nom):
                self.assertIn(defaut, hp.PLAGES[nom])


class TestLeModuleEstHorsLigne(unittest.TestCase):
    """Une expérience qui exigerait le réseau ne serait pas reproductible."""

    def test_aucun_appel_reseau_ni_de_modele_dans_la_source(self):
        import inspect
        import re

        source = inspect.getsource(hp)
        sans_commentaires = "\n".join(
            ligne for ligne in source.splitlines()
            if not ligne.lstrip().startswith("#")
        )
        for motif in (r"\brequests\.", r"\burlopen\b", r"\bChatGroq\b",
                      r"\bChatGoogleGenerativeAI\b", r"\bcall_structured\b"):
            with self.subTest(motif=motif):
                self.assertIsNone(
                    re.search(motif, sans_commentaires),
                    f"`{motif}` apparaît : l'expérience ne serait plus hors ligne.",
                )


if __name__ == "__main__":
    unittest.main()
