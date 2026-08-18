"""Importer un module du backend ne doit RIEN faire.

## D'où vient ce fichier

`backend/complete_backtest.py` exécutait son travail au niveau du module.
Trois effets partaient donc au simple `import` :

1. `os.chdir(RACINE_PROJET)` — le répertoire courant du PROCESSUS change, pour
   tout le monde, et rien ne le dit ;
2. une boucle `while True` — l'import ne rend jamais la main ;
3. et cette boucle **collecte** : elle dépense du quota Groq et réécrit
   `backtest_progress.json` puis `backtest_results.json`, les fichiers GELÉS
   que le rapport cite.

Aucun module ne l'importait — c'était une arme chargée, pas un coup parti.
Mais elle était à un `import` de réécrire des chiffres publiés : un balayage
de modules, un outil d'analyse, un IDE qui indexe le projet. Le dépôt a déjà
payé cette classe exacte de dégât, quand un rejeu d'ablation a écrasé un
rapport à neuf bras par un rapport à un bras, code de sortie 0, sans un
message.

## La règle générale, et pourquoi elle vaut mieux qu'un correctif

Corriger ce module seul laisserait le suivant libre de refaire la même chose.
La règle est donc posée pour tout `backend/` : **un effet n'est protégé que
s'il n'est atteignable que depuis le point d'entrée réel** — la même
formulation qui protège déjà `archive_marche.armer()` (appelée par
`api.main()` et par rien d'autre) et `service.prechauffage`.

Analyse par AST : on lit la STRUCTURE, jamais du texte. Un module qui cite
`os.chdir` dans un commentaire pour expliquer pourquoi il ne l'appelle pas ne
doit pas faire rougir le contrôle — le piège de la citation, payé huit fois
dans ce dépôt.
"""

import ast
import os
import unittest

from backend import chemins

BACKEND = chemins.chemin("backend")

# Un `for` de haut niveau qui construit une table de constantes est légitime et
# fréquent ; un `while` de haut niveau ne l'est jamais dans ce dépôt — il n'a
# aucune raison d'exister ailleurs que dans une boucle de travail.
APPELS_INTERDITS_AU_MODULE = {
    ("os", "chdir"),
    ("time", "sleep"),
}


def _modules():
    """Tous les fichiers Python de `backend/`, chemin relatif et AST."""
    for dossier, _sous, fichiers in os.walk(BACKEND):
        for nom in sorted(fichiers):
            if not nom.endswith(".py"):
                continue
            chemin = os.path.join(dossier, nom)
            with open(chemin, encoding="utf-8") as f:
                source = f.read()
            yield os.path.relpath(chemin, BACKEND), ast.parse(source)


def _appel_qualifie(noeud: ast.Call) -> "tuple[str, str] | None":
    """`os.chdir(...)` → ('os', 'chdir'). Les autres formes → None."""
    f = noeud.func
    if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
        return (f.value.id, f.attr)
    return None


def _est_garde_main(noeud: ast.stmt) -> bool:
    """`if __name__ == "__main__":` — du code qui ne s'exécute PAS à l'import."""
    if not isinstance(noeud, ast.If):
        return False
    test = noeud.test
    return (isinstance(test, ast.Compare)
            and isinstance(test.left, ast.Name)
            and test.left.id == "__name__")


def _executé_a_limport(arbre: ast.Module):
    """Les nœuds réellement évalués au CHARGEMENT du module.

    ⚠️ La première version faisait `ast.walk` sur chaque nœud de premier
    niveau — donc elle descendait DANS les corps de fonctions et accusait
    quatorze `time.sleep()` parfaitement légitimes. Le contrôle mesurait la
    mauvaise chose : une définition de fonction ne s'exécute pas, elle se
    déclare. On saute donc les `def`, les `class` et la garde `__main__`, et
    on parcourt tout le reste — un `if` de premier niveau, lui, s'exécute
    bel et bien.
    """
    for noeud in arbre.body:
        if isinstance(noeud, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if _est_garde_main(noeud):
            continue
        yield from ast.walk(noeud)


class TestLeBalayageTrouveReellementLesModules(unittest.TestCase):
    """⚠️ Le témoin. Tout ce fichier itère sur `_modules()` : s'il rendait une
    liste vide — un dossier déplacé, comme lors du regroupement dans
    `backend/` — chaque contrôle passerait au vert en n'examinant rien. C'est
    le défaut exact trouvé sur le registre des analyses, qui balayait 0 script
    sur 8 et se déclarait satisfait."""

    def test_il_trouve_les_modules_connus(self):
        noms = {n for n, _ in _modules()}
        self.assertGreaterEqual(len(noms), 20, f"Seulement {len(noms)} modules.")
        for attendu in ("api.py", "complete_backtest.py", "risk_guard.py",
                        "contraintes.py"):
            with self.subTest(module=attendu):
                self.assertIn(attendu, noms)


class TestAucunTravailAuNiveauDuMODULE(unittest.TestCase):

    def test_aucune_boucle_while_de_haut_niveau(self):
        """⚠️ Le défaut de `complete_backtest.py` : l'import ne rendait jamais
        la main, et pendant ce temps la boucle collectait."""
        fautifs = [nom for nom, arbre in _modules()
                   if any(isinstance(n, ast.While) for n in arbre.body)]
        self.assertEqual(fautifs, [],
                         "Boucle `while` au niveau du module : " + ", ".join(fautifs))

    def test_aucun_effet_de_PROCESSUS_au_niveau_du_module(self):
        """`os.chdir` change le répertoire courant pour TOUT le processus, et
        `time.sleep` fait attendre un import. Les deux sont légitimes dans une
        fonction, jamais au chargement."""
        fautifs = []
        for nom, arbre in _modules():
            for noeud in _executé_a_limport(arbre):
                if isinstance(noeud, ast.Call):
                    qualifie = _appel_qualifie(noeud)
                    if qualifie in APPELS_INTERDITS_AU_MODULE:
                        fautifs.append(f"{nom} : {qualifie[0]}.{qualifie[1]}()")
        self.assertEqual(fautifs, [], "\n  ".join([""] + fautifs))

    def test_le_decoupage_voit_ENCORE_le_corps_des_modules(self):
        """Le témoin du contrôle précédent : après avoir exclu les fonctions,
        les classes et la garde `__main__`, il doit RESTER quelque chose à
        examiner — sinon « aucun effet interdit » serait vrai pour la plus
        mauvaise des raisons."""
        vus = sum(1 for _, arbre in _modules()
                  for _ in _executé_a_limport(arbre))
        self.assertGreater(vus, 500, f"Seulement {vus} nœuds examinés.")

    def test_le_travail_de_complete_backtest_est_DERRIERE_sa_garde(self):
        """Le module qui a motivé ce fichier, épinglé nommément : le contrôle
        générique ci-dessus se contournerait en renommant une boucle."""
        with open(os.path.join(BACKEND, "complete_backtest.py"),
                  encoding="utf-8") as f:
            source = f.read()
        arbre = ast.parse(source)
        noms = {n.name for n in arbre.body if isinstance(n, ast.FunctionDef)}
        self.assertIn("main", noms, "Le travail n'est pas dans une fonction.")
        self.assertIn('if __name__ == "__main__"', source)

    def test_limport_est_REELLEMENT_inerte(self):
        """Le témoin par l'exécution, et non par la lecture : on importe pour
        de vrai et on vérifie que le répertoire courant n'a pas bougé.

        ⚠️ Avant le correctif, ce test n'aurait pas échoué — il n'aurait
        jamais RENDU, la boucle `while True` ne s'arrêtant pas. C'est ce qui
        rend le contrôle par AST ci-dessus indispensable : il attrape la faute
        sans avoir à la subir.
        """
        avant = os.getcwd()
        import backend.complete_backtest  # noqa: F401  (importé pour l'EFFET)

        self.assertEqual(os.getcwd(), avant,
                         "L'import a déplacé le répertoire courant du processus.")


if __name__ == "__main__":
    unittest.main()
