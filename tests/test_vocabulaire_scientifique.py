"""Les formulations que le projet s'interdit, épinglées dans le dépôt entier.

Le danger historique de ce projet n'a jamais été de se tromper de calcul :
c'est de laisser circuler une affirmation plus forte que ce que les données
soutiennent. Les 21 périodes partielles, puis les chiffres v1, ont déjà
circulé après avoir été invalidés.

Trois surinterprétations ont été relevées en revue et corrigées le
2026-08-03. Elles reviendront si rien ne les en empêche, parce que ce sont
les formulations les plus naturelles — les plus percutantes, aussi. D'où ce
test : il échoue si l'une d'elles réapparaît, où que ce soit.

Aucun accès réseau, aucun appel de modèle : il lit des fichiers texte.
"""

import os
import unicodedata
import unittest

PROJET = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Dossiers hors périmètre : rien qui soit produit par un outil ou par une
# installation. `tests/` en fait partie — ce fichier cite les formulations
# fautives pour les interdire.
EXCLUS = {".git", "node_modules", ".next", "__pycache__", ".venv", "tests"}

EXTENSIONS = (".md", ".py", ".ts", ".tsx", ".sql")


# Chaque entrée : (fragment interdit, pourquoi, formulation à employer).
#
# Les fragments sont cherchés en minuscules et sans accents de casse. Ils sont
# choisis assez SPÉCIFIQUES pour ne pas attraper une discussion du problème —
# ce fichier et README.md citent les formulations fautives pour les interdire,
# et doivent pouvoir le faire.
INTERDITS = [
    (
        "sont la source du rendement",
        "(a) Causalité non établie. L'expérience λ fait varier un paramètre sur "
        "UN chemin de prix, sans contrefactuel. Un mécanisme concurrent n'est "
        "pas écarté : à λ < 1 le portefeuille reste collé aux poids précédents, "
        "donc le coût vient peut-être du retard de suivi, pas de la transaction.",
        "« aucune fraction du turnover ne s'est révélée supprimable sans coût, "
        "sur ce chemin de prix »",
    ),
    (
        "il est le rendement",
        "(a) Même identité causale, formulée en titre.",
        "« réduire le turnover n'a isolé aucun bruit supprimable »",
    ),
    (
        "genere donc bien de l'alpha",
        "(b) Pose la démonstration alors que l'écart vaut +0,20 pt sur 31 "
        "périodes et que le bootstrap ne le distingue pas de zéro.",
        "« le classement brut s'inverse en sa faveur — un écart que le "
        "bootstrap ne distingue pas de zéro »",
    ),
    (
        "sans detruire l'alpha",
        "(b) Suppose l'alpha acquis.",
        "« sans coûter plus de rendement brut qu'il n'économise de frais »",
    ),
    (
        "perte d'alpha",
        "(b) Idem.",
        "« perte de rendement brut »",
    ),
    (
        "le signal existe",
        "(b) Affirme l'existence du signal, que le bootstrap ne permet pas "
        "d'établir.",
        "« l'écart brut observé est positif, mais du même ordre que le bruit "
        "d'échantillonnage »",
    ),
    (
        "la confiance mesure la fiabilite",
        "(d) Exactement ce que la calibration a REFUTE : rho = -0,046 "
        "(p = 0,61) une fois l'ampleur de la vue neutralisee. Ce que la mesure "
        "1/(1+5*dispersion) capture est la CONSISTANCE des reponses.",
        "« la consistance mesure la stabilite des reponses, pas la fiabilite "
        "de la vue »",
    ),
    (
        "confiance mesuree par dispersion predit",
        "(d) Meme surinterpretation, formulee autrement.",
        "« la consistance ne predit pas l'erreur realisee sur ce corpus »",
    ),
    (
        "pas de walk-forward",
        "(c) Faux DANS LES DEUX SENS : la ré-estimation à origine glissante est "
        "bien faite (fenêtre de 180 j recalculée à chacune des 31 dates). Ce "
        "qui manque est une seconde fenêtre indépendante.",
        "« une seule fenêtre historique ; la ré-estimation à origine glissante, "
        "elle, est faite »",
    ),
    # ── (e) Les formulations que l'ablation du bras C rend tentantes ──────
    #
    # Ajoutées le 2026-08-06, sur retour de revue externe. Le bras C affiche
    # +38,13 % net contre +32,38 % pour B′ — un écart bien réel dans les
    # données, et 24 fois SOUS le seuil de détection statistique. Toutes les
    # phrases ci-dessous transforment un classement observé en conclusion sur
    # l'architecture, ce que 31 périodes ne permettent pas.
    (
        "la meilleure architecture",
        "(e) Aucun des 36 duels n'est décidable. « Meilleure » énonce une "
        "propriété de l'architecture ; les données ne portent qu'un rang "
        "observé sur un chemin de prix.",
        "« le bras C obtient le rendement net cumulé le plus élevé des neuf "
        "sur ce chemin historique »",
    ),
    (
        "chaine multi-agents bat",
        "(e) L'écart C − B′ vaut +0,137 % par période pour un seuil de "
        "détection de 3,26 %. P(C devant B′) = 53,6 %, soit un tirage sur deux.",
        "« l'écart est positif et n'est pas distinguable du bruit "
        "d'échantillonnage »",
    ),
    (
        "l'agent mere ameliore le rendement",
        "(e) C − D vaut +21 pts cumulés mais +0,534 %/période contre un seuil "
        "de 1,86 %. Et l'atténuation qui produit cet écart est une CONSIGNE de "
        "prompt, donc pas une propriété émergente de l'architecture.",
        "« retirer l'agent mère fait baisser le rendement observé, sous une "
        "consigne d'atténuation donnée, et l'écart n'est pas décidable »",
    ),
    (
        "demontre que l'architecture multi-agents",
        "(e) Le dispositif ne pouvait pas démontrer un effet de cette taille : "
        "c'est une propriété du plan (expérience 13), pas une information sur "
        "l'architecture.",
        "« le dispositif ne pouvait pas détecter un effet de cette taille »",
    ),
]

# Fichiers autorisés à contenir ces fragments, parce qu'ils les CITENT pour
# les interdire. Sans cette liste, la règle s'auto-violerait.
CITATIONS_AUTORISEES = {
    os.path.join("docs", "research", "audit-des-parametres.md"),
    # Cette note OPPOSE explicitement la formulation exacte au chiffre près à
    # celle qui est défendable — c'est sa fonction. Sans le droit de citer, il
    # faudrait paraphraser l'interdit, et une interdiction paraphrasée
    # n'apprend à personne quelle phrase ne pas écrire.
    os.path.join("docs", "research", "ablation-multi-agents.md"),
}


def _fichiers_du_projet():
    for racine, dossiers, fichiers in os.walk(PROJET):
        dossiers[:] = [d for d in dossiers if d not in EXCLUS]
        for nom in fichiers:
            if nom.endswith(EXTENSIONS):
                chemin = os.path.join(racine, nom)
                yield os.path.relpath(chemin, PROJET), chemin


def _normaliser(texte: str) -> str:
    """Minuscules, apostrophes et ACCENTS uniformisés.

    Les accents ne sont pas un détail cosmétique ici : sans cette
    normalisation, « sans détruire l'alpha » échappait à la règle qui interdit
    « sans detruire l'alpha ». Constaté en validant ce test par mutation — la
    faute réintroduite passait sans être vue.
    """
    sans_accent = unicodedata.normalize("NFD", texte)
    sans_accent = "".join(c for c in sans_accent if unicodedata.category(c) != "Mn")
    return sans_accent.lower().replace("’", "'")


class TestFormulationsInterdites(unittest.TestCase):
    """Une affirmation plus forte que les données ne se voit pas à la relecture.

    Elle se voit ici.
    """

    def test_aucune_surinterpretation_ne_circule(self):
        fautes = []
        for relatif, chemin in _fichiers_du_projet():
            if relatif in CITATIONS_AUTORISEES:
                continue
            try:
                with open(chemin, encoding="utf-8") as f:
                    contenu = _normaliser(f.read())
            except (UnicodeDecodeError, OSError):
                continue
            for fragment, pourquoi, remplacement in INTERDITS:
                cible = _normaliser(fragment)
                if cible in contenu:
                    ligne = next(
                        (i for i, texte in enumerate(contenu.splitlines(), 1) if cible in texte),
                        0,
                    )
                    fautes.append(
                        f"\n  {relatif}:{ligne}\n"
                        f"    interdit  : « {fragment} »\n"
                        f"    pourquoi  : {pourquoi}\n"
                        f"    à écrire  : {remplacement}"
                    )
        self.assertEqual(
            fautes, [],
            "Des formulations que le projet s'interdit ont réapparu :"
            + "".join(fautes)
            + "\n\nSi la formulation est redevenue défendable parce que de "
            "nouvelles données l'établissent, retire-la de INTERDITS — "
            "délibérément, pas par contournement.",
        )


class TestLaRegleSeTeste(unittest.TestCase):
    """Un test qui n'a jamais échoué ne prouve rien."""

    def test_la_detection_attrape_bien_une_faute(self):
        for fragment, _, _ in INTERDITS:
            self.assertIn(_normaliser(fragment),
                          _normaliser(f"Texte avec {fragment} dedans."))

    def test_les_accents_ne_font_pas_echapper_une_faute(self):
        """La mutation qui passait : « sans détruire l'alpha » avec l'accent
        échappait à la règle écrite sans accent."""
        self.assertIn(_normaliser("sans detruire l'alpha"),
                      _normaliser("ce coût n'est pas réductible sans détruire l'alpha"))
        self.assertIn(_normaliser("genere donc bien de l'alpha"),
                      _normaliser("le modèle génère donc bien de l'alpha"))

    def test_les_fragments_sont_assez_specifiques(self):
        """Trop court, un fragment attraperait des phrases légitimes.

        Deux façons d'être discriminant, et la seconde compte autant que la
        première : trois mots suffisent d'ordinaire, mais « alpha » suffit à
        lui seul — le projet a décidé de ne plus employer ce mot comme un
        acquis, donc toute occurrence est à revoir quelle que soit la phrase
        autour.
        """
        TERMES_PROSCRITS = ("alpha",)
        for fragment, _, _ in INTERDITS:
            discriminant = (
                len(fragment.split()) >= 3
                or any(terme in fragment for terme in TERMES_PROSCRITS)
            )
            self.assertTrue(discriminant, f"Fragment trop vague : {fragment!r}")

    def test_les_fichiers_du_projet_sont_bien_parcourus(self):
        """Le témoin : sans lui, un balayage qui ne lirait plus rien passerait
        au vert en ne vérifiant aucune phrase."""
        relatifs = {r for r, _ in _fichiers_du_projet()}
        self.assertIn("README.md", relatifs)
        self.assertIn("backend/black_litterman.py", relatifs)
        self.assertIn(os.path.join("docs", "architecture.md"), relatifs)
        self.assertGreater(len(relatifs), 150,
                           "Le balayage ne lit presque plus rien.")


if __name__ == "__main__":
    unittest.main()
