"""`pyproject.toml` et `requirements.txt` déclarent la MÊME chose.

Le projet tolère deux déclarations d'une même vérité à une seule condition :
qu'un test épingle leur égalité. C'est la règle appliquée partout ailleurs —
`chemins.py` pour les chemins, `_bareme_tout_compris` pour le barème,
`GET /api/profiles` pour les bornes de risque.

Ici, la supprimer demanderait d'effacer `requirements.txt`, cité par la CI,
par le message d'erreur de `preflight`, par README.md et par la mémoire
musculaire de qui travaille sur le dépôt. On garde donc les deux, et c'est ce
fichier qui les tient ensemble.

**Le mode de défaillance visé n'est pas une erreur.** Ajouter une dépendance
d'un seul côté ne casse rien tout de suite : ça marche sur la machine où on
l'a installée à la main, et ça échoue chez le suivant — ou dans le conteneur,
avec un `ModuleNotFoundError` au démarrage que personne n'associe au commit
qui l'a causé.

Aucun réseau, aucune installation : on lit deux fichiers texte.
"""

import os
import re
import unittest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _lire(nom: str) -> str:
    with open(os.path.join(RACINE, nom), encoding="utf-8") as f:
        return f.read()


def _normaliser(nom: str) -> str:
    """Le nom canonique d'un paquet, au sens de la PEP 503.

    `PyPortfolioOpt`, `pyportfolioopt` et `python-dateutil` vs
    `python_dateutil` désignent le même paquet ; comparer les chaînes brutes
    ferait échouer ce test sur une différence qui n'en est pas une.
    """
    return re.sub(r"[-_.]+", "-", nom).lower()


def _exigence(ligne: str) -> "tuple[str, str] | None":
    """(paquet normalisé, spécificateur) — ou None si la ligne n'en est pas une."""
    ligne = ligne.split("#")[0].strip().strip('",')
    if not ligne:
        return None
    correspondance = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)\s*(.*)$", ligne)
    if not correspondance:
        return None
    nom, contrainte = correspondance.groups()
    return _normaliser(nom), contrainte.replace(" ", "")


def _du_requirements() -> dict:
    exigences = {}
    for ligne in _lire("requirements.txt").splitlines():
        trouve = _exigence(ligne)
        if trouve:
            exigences[trouve[0]] = trouve[1]
    return exigences


def _du_pyproject() -> dict:
    """Le bloc `dependencies = [...]` de `[project]`.

    Lu par expression régulière et non par `tomllib` : ce module n'existe qu'à
    partir de Python 3.11, ce qui va — mais la vraie raison est ailleurs. On
    veut lire ce que le FICHIER déclare, pas ce qu'un analyseur en déduit, et
    la liste est un littéral plat de quatorze lignes. Une dépendance ajoutée
    dans un groupe optionnel ne doit surtout pas être comptée ici.
    """
    source = _lire("pyproject.toml")
    bloc = re.search(r"^dependencies = \[(.*?)^\]", source,
                     re.MULTILINE | re.DOTALL)
    assert bloc, "Le bloc `dependencies` de [project] est introuvable."
    exigences = {}
    for ligne in bloc.group(1).splitlines():
        trouve = _exigence(ligne)
        if trouve:
            exigences[trouve[0]] = trouve[1]
    return exigences


class TestLesDeuxDeclarationsCoincident(unittest.TestCase):

    def setUp(self):
        self.requirements = _du_requirements()
        self.pyproject = _du_pyproject()

    def test_aucune_des_deux_nest_vide(self):
        """Un analyseur cassé rendrait deux dictionnaires vides, donc égaux :
        le test « passerait » en ne comparant rien."""
        self.assertGreaterEqual(len(self.requirements), 10)
        self.assertGreaterEqual(len(self.pyproject), 10)

    def test_les_memes_paquets_des_deux_cotes(self):
        seulement_req = sorted(set(self.requirements) - set(self.pyproject))
        seulement_pyp = sorted(set(self.pyproject) - set(self.requirements))
        self.assertEqual(
            seulement_req, [],
            f"Déclarés dans requirements.txt seulement : {seulement_req}. "
            "Une installation par `pip install .` ou par uv les manquerait, "
            "et l'erreur tomberait au démarrage du conteneur.")
        self.assertEqual(
            seulement_pyp, [],
            f"Déclarés dans pyproject.toml seulement : {seulement_pyp}. "
            "La CI installe `-r requirements.txt` : elle testerait un "
            "environnement différent de celui qui est livré.")

    def test_les_memes_bornes_des_deux_cotes(self):
        """Le cas vicieux : le paquet est des deux côtés, mais pas la borne.

        Un plancher relevé d'un seul côté laisse la CI valider une version que
        l'image ne contiendra jamais — ou l'inverse.
        """
        for paquet in sorted(set(self.requirements) & set(self.pyproject)):
            with self.subTest(paquet=paquet):
                self.assertEqual(
                    self.requirements[paquet], self.pyproject[paquet],
                    f"`{paquet}` : requirements.txt dit "
                    f"{self.requirements[paquet]!r}, pyproject.toml dit "
                    f"{self.pyproject[paquet]!r}.")

    def test_les_dependances_de_lapi_sont_declarees(self):
        """`preflight.MODULES_API` désigne des MODULES, pas des paquets.

        Le lien entre les deux est `preflight._NOM_PIP`. Ce test le suit pour
        vérifier que chaque module exigé au démarrage a bien un paquet à
        installer — sinon le message « pip install X » nommerait un paquet qui
        n'existe pas, ce qui est le mauvais conseil que ce module existe
        justement pour ne plus donner.
        """
        from backend import preflight

        # `dateutil` est tiré par pandas mais listé explicitement, et
        # `json`/`os` ne sont pas des dépendances : on ne teste que ce que
        # `MODULES_API` déclare réellement.
        for module in preflight.MODULES_API:
            paquet = _normaliser(preflight._NOM_PIP.get(module, module))
            with self.subTest(module=module):
                self.assertIn(
                    paquet, self.requirements,
                    f"`{module}` est exigé au démarrage de l'API mais son "
                    f"paquet ({paquet}) n'est pas déclaré : "
                    "`pip install -r requirements.txt` laisserait "
                    "l'environnement cassé tout en ayant l'air d'avoir "
                    "réussi.")


if __name__ == "__main__":
    unittest.main()
