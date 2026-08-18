"""Le registre des expériences, tenu en accord avec le dépôt.

Un index qui n'est pas vérifié devient faux en deux semaines, et un index faux
est pire qu'aucun index : il donne l'impression d'une vue d'ensemble tout en
en cachant les trous. C'est exactement ce qui est arrivé au README du projet,
resté sur « 21 périodes sur 31 » longtemps après la fin de la collecte.

Ces tests vérifient que le registre pointe vers des choses qui existent, qu'il
n'oublie aucun script d'analyse, et surtout — c'est la règle scientifique —
qu'aucune expérience en cours n'avance sans préenregistrement.

Aucun accès réseau, aucun appel de modèle.
"""

import os
import re
import unittest

PROJET = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTRE = os.path.join(PROJET, "experiments", "README.md")
PREENREGISTREMENTS = os.path.join(PROJET, "experiments", "preenregistrements")

# Scripts qui produisent un résultat d'expérience et doivent donc figurer au
# registre. `refresh_*` et `collect_*` sont de l'outillage, pas des analyses :
# ils déplacent des données, ils ne répondent à aucune question.
SUFFIXES_ANALYSE = ("_sensitivity.py", "_analysis.py", "_calibration.py")
ANALYSES_SUPPLEMENTAIRES = ("ablation_agents.py",)


def _texte_du_registre() -> str:
    with open(REGISTRE, encoding="utf-8") as f:
        return f.read()


def _scripts_danalyse():
    """Les analyses, cherchées LÀ OÙ ELLES VIVENT.

    ⚠️ Ce balayage lisait la racine du dépôt, et il ne trouvait plus rien
    depuis le regroupement du Python dans `backend/` (2026-08-06) : zéro
    script sur huit. Le test passait donc au vert en ne vérifiant rien —
    exactement le mode de panne que le reste de cette suite traque, arrivé au
    garde lui-même. Trouvé le 2026-08-13 en ajoutant une neuvième analyse.

    Le remède n'est pas seulement de corriger le chemin : c'est de rendre le
    silence IMPOSSIBLE. `test_le_balayage_trouve_reellement_les_analyses`
    ci-dessous échoue si ce générateur redevient vide.
    """
    for nom in sorted(os.listdir(os.path.join(PROJET, "backend"))):
        if nom.endswith(SUFFIXES_ANALYSE) or nom in ANALYSES_SUPPLEMENTAIRES:
            yield nom


class TestLeRegistreExiste(unittest.TestCase):

    def test_le_registre_est_present(self):
        self.assertTrue(os.path.exists(REGISTRE),
                        "experiments/README.md est la vue d'ensemble du rapport.")

    def test_il_annonce_le_gel_de_la_strategie_publiee(self):
        """Le gel est la décision qui empêche le projet de dériver vers
        « essaie un paramètre, regarde le résultat, publie le meilleur »."""
        texte = _texte_du_registre()
        self.assertIn("gel", texte.lower())
        self.assertIn("test_resultats_publies.py", texte)


class TestLeRegistreEstAJour(unittest.TestCase):
    """Il pointe : encore faut-il que les cibles existent."""

    def setUp(self):
        self.texte = _texte_du_registre()

    def test_le_balayage_trouve_reellement_les_analyses(self):
        """Un test qui ne balaie RIEN passe au vert et ne protège personne.

        C'est arrivé ici même : le balayage a cherché à la racine pendant une
        semaine après que le Python a déménagé dans `backend/`. Il annonçait
        « aucune analyse oubliée » sur zéro analyse examinée. Ce contrôle est
        le témoin qui rend ce silence impossible.
        """
        trouves = list(_scripts_danalyse())
        self.assertGreaterEqual(
            len(trouves), 6,
            f"Le balayage ne trouve que {trouves} : il cherche au mauvais "
            "endroit, et le test suivant ne vérifie plus rien.",
        )
        self.assertIn("ablation_agents.py", trouves)

    def test_aucun_script_danalyse_nest_oublie(self):
        oublies = [s for s in _scripts_danalyse() if s not in self.texte]
        self.assertEqual(
            oublies, [],
            f"Ces analyses ne figurent pas au registre : {oublies}. "
            "Une expérience absente de l'index est une expérience qu'on "
            "oubliera de citer — ou qu'on refera.",
        )

    def test_les_sorties_json_citees_existent(self):
        cites = set(re.findall(r"`([a-z_]+\.json)`", self.texte))
        manquants = [j for j in sorted(cites) if not os.path.exists(os.path.join(PROJET, j))]
        self.assertEqual(manquants, [],
                         f"Sorties citées mais absentes du dépôt : {manquants}")

    def test_les_liens_vers_les_notes_de_contexte_resolvent(self):
        liens = set(re.findall(r"\]\(\.\./(docs/research/[a-z0-9-]+\.md)\)", self.texte))
        self.assertGreater(len(liens), 4, "Le registre a perdu ses renvois.")
        casses = [x for x in sorted(liens)
                  if not os.path.exists(os.path.join(PROJET, x))]
        self.assertEqual(casses, [], f"Liens morts : {casses}")

    def test_les_scripts_cites_existent(self):
        cites = set(re.findall(r"`([a-z_]+\.py)`", self.texte))
        cites |= set(re.findall(r"`(tests/[a-z_]+\.py)`", self.texte))
        # Un script du registre vit dans `backend/` depuis le regroupement du
        # code ; ceux de `tests/` sont cités avec leur dossier. On cherche donc
        # aux DEUX endroits plutôt que d'exiger que le registre préfixe chaque
        # nom — un document de méthode nomme un script, pas un chemin.
        def existe(nom):
            return (os.path.exists(os.path.join(PROJET, nom))
                    or os.path.exists(os.path.join(PROJET, "backend", nom)))

        manquants = [s for s in sorted(cites) if not existe(s)]
        self.assertEqual(manquants, [], f"Scripts cités mais absents : {manquants}")


class TestPreenregistrement(unittest.TestCase):
    """LA règle scientifique du registre.

    Poser la prédiction après avoir vu le résultat produit une histoire qui
    s'ajuste — et ni le lecteur ni l'auteur ne peuvent plus faire la
    différence. Une expérience en cours sans préenregistrement est donc un
    défaut, pas un oubli de paperasse.
    """

    def setUp(self):
        self.texte = _texte_du_registre()

    def test_le_dossier_des_preenregistrements_existe(self):
        self.assertTrue(os.path.isdir(PREENREGISTREMENTS))

    def test_chaque_preenregistrement_cite_est_present(self):
        cites = set(re.findall(r"\((preenregistrements/[a-z0-9-]+\.md)\)", self.texte))
        self.assertGreater(len(cites), 0, "Aucun préenregistrement référencé.")
        manquants = [c for c in sorted(cites)
                     if not os.path.exists(os.path.join(PROJET, "experiments", c))]
        self.assertEqual(manquants, [], f"Préenregistrements manquants : {manquants}")

    def test_chaque_experience_en_cours_a_son_preenregistrement(self):
        """La section « en cours » est celle où la tentation est la plus forte.

        ⚠ **Le compteur de santé ne porte PAS sur cette section.** Une version
        précédente exigeait au moins une expérience en cours — c'était la garde
        contre une extraction cassée, adossée au mauvais chiffre. Le 2026-08-06
        la douzième expérience a été tranchée, la section est légitimement
        VIDE, et le test a échoué sur un dépôt parfaitement sain. Un registre
        sans travail en cours est un état normal ; un registre dont le parseur
        ne trouve plus rien ne l'est pas. La santé de l'extraction se vérifie
        donc sur la table des expériences TRANCHÉES, qui ne se vide jamais.
        """
        debut = self.texte.index("## Expériences en cours")
        fin = self.texte.index("## Ce qui n'a pas été tenté")
        section = self.texte[debut:fin]

        tranchees = self.texte[self.texte.index("## Expériences tranchées"):debut]
        acquises = [x for x in tranchees.splitlines()
                    if x.startswith("| ") and not x.startswith("| №") and "---" not in x]
        self.assertGreater(len(acquises), 5,
                           "Le parseur ne retrouve plus les expériences "
                           "tranchées : le contrôle ci-dessous ne prouverait "
                           "plus rien.")

        lignes = [x for x in section.splitlines()
                  if x.startswith("| ") and not x.startswith("| №") and "---" not in x]
        for ligne in lignes:
            self.assertIn("preenregistrements/", ligne,
                          f"Expérience en cours sans préenregistrement :\n{ligne}")

    def test_chaque_preenregistrement_porte_une_prediction_falsifiable(self):
        """Une prédiction sans critère de réfutation n'est pas une prédiction."""
        for nom in sorted(os.listdir(PREENREGISTREMENTS)):
            if not nom.endswith(".md"):
                continue
            with open(os.path.join(PREENREGISTREMENTS, nom), encoding="utf-8") as f:
                contenu = f.read().lower()
            with self.subTest(preenregistrement=nom):
                self.assertIn("prédiction", contenu)
                self.assertIn("réfuterait", contenu,
                              "Il manque ce qui réfuterait la prédiction.")
                self.assertIn("ne pourra pas", contenu,
                              "Il manque ce que l'expérience ne pourra PAS dire.")


if __name__ == "__main__":
    unittest.main()
