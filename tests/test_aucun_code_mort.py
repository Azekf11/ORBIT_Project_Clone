"""Rien d'exporté qui ne serve, rien de déclaré qui ne s'affiche.

## D'où vient ce fichier

Le dépôt a déjà retiré `header.tsx` — importé nulle part, et qui portait la
formulation exacte que le principe n°4 interdit. La leçon écrite alors était :
**du code mort qui porte une affirmation fausse est pire que pas de code.**

L'audit en a retrouvé une couche entière, et elle raconte la même histoire :

| ce qui traînait | ce qu'il affirmait |
|---|---|
| `glass-card.tsx` | « la brique de base de toute l'interface » |
| `AssetTag` | « l'assemblage le plus utilisé dans les tableaux » |
| `.glass-edge`, `.glow-up`, `.glow-down` | le « verre » et ses halos |
| `.saisie-site.mjs` | une sonde qui ne mesurait plus rien |

Aucun de ces éléments n'était employé. Et les deux premiers ne se contentaient
pas de dormir : ils DÉCRIVAIENT l'interface au futur lecteur, dans les termes
d'une direction visuelle **abandonnée** — le produit a depuis pour règle
explicite « pas de boîte : un filet d'un pixel ou du vide, jamais un rectangle
arrondi bordé ». Quelqu'un qui découvrait le dépôt par ces fichiers apprenait
un design qui n'existe plus.

⚠️ **Un export mort n'est pas toujours à supprimer.** `libelleProfil` était
inemployé pendant que son expression EXACTE était recopiée à la main dans
l'atelier : le mort était le bon, et c'est l'appelant qu'il fallait corriger.
Mesurer d'abord, décider ensuite.

Aucun réseau : on lit `frontend/src`.
"""

import os
import re
import unittest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(RACINE, "frontend", "src")


def _sources() -> "dict[str, str]":
    fichiers = {}
    for dossier, _sous, noms in os.walk(WEB):
        if "node_modules" in dossier:
            continue
        for nom in sorted(noms):
            if nom.endswith((".ts", ".tsx")):
                chemin = os.path.join(dossier, nom)
                with open(chemin, encoding="utf-8") as f:
                    fichiers[chemin] = f.read()
    return fichiers


class TestLeBalayageLitReellementLeFront(unittest.TestCase):
    """⚠️ Le témoin. Sans lui, un dossier déplacé rendrait « aucun code mort »
    vrai pour la pire des raisons — le défaut trouvé sur le registre des
    analyses, qui balayait 0 script sur 8."""

    def test_il_trouve_les_fichiers(self):
        self.assertGreater(len(_sources()), 50)


# ⚠️ **La seule exemption, et elle est motivée — pas une commodité.**
#
# `Slider` n'a aucun consommateur aujourd'hui, et je l'ai supprimé avant de me
# rendre compte que c'était une erreur : `test_contrat_web` l'épingle, et ce
# qu'il protège est une décision de conception COURANTE — un curseur se
# construit sur un `<input type="range">` natif, qui apporte le clavier, le
# tactile et l'ARIA gratuitement ; le réécrire à la main donne un contrôle qui
# marche à la souris et devient inutilisable au clavier.
#
# C'est la différence avec `glass-card.tsx`, supprimé sans hésiter : celui-là
# décrivait une direction visuelle ABANDONNÉE. Celui-ci décrit la bonne
# manière de faire, et le supprimer retirerait le garde-fou qui empêche
# quelqu'un d'improviser un curseur demain.
#
# Une exemption d'UN nom, nommée ici avec sa raison : le jour où elle
# s'allongerait, ce serait le signe que ce contrôle ne sert plus.
PRIMITIVES_DE_REFERENCE = {"Slider"}


class TestAucunExportNeDortDansLeFront(unittest.TestCase):

    def test_lexemption_reste_UNIQUE_et_reellement_epinglee(self):
        """Le témoin de l'exemption : elle n'est acceptable que parce qu'un
        test protège ce qu'elle laisse vivre. Sans cela, ce serait un trou."""
        self.assertEqual(len(PRIMITIVES_DE_REFERENCE), 1)
        with open(os.path.join(RACINE, "tests", "test_contrat_web.py"),
                  encoding="utf-8") as f:
            contrat = f.read()
        self.assertIn('type="range"', contrat,
                      "Plus rien n'épingle le curseur : l'exemption n'a plus "
                      "de raison d'être.")

    def test_tout_export_est_EMPLOYE_quelque_part(self):
        sources = _sources()
        exports = {}
        for chemin, src in sources.items():
            for motif in (r"^export\s+(?:async\s+)?(?:function|const|class)\s+(\w+)",
                          r"^export\s+(?:type|interface)\s+(\w+)"):
                for m in re.finditer(motif, src, re.M):
                    exports.setdefault(m.group(1), chemin)

        self.assertGreater(len(exports), 40, "Aucun export trouvé — balayage cassé.")

        morts = []
        for nom, source in exports.items():
            ailleurs = any(re.search(rf"\b{re.escape(nom)}\b", txt)
                           for chemin, txt in sources.items() if chemin != source)
            if ailleurs:
                continue
            # Employé dans son propre fichier, ailleurs que sa déclaration ?
            if len(re.findall(rf"\b{re.escape(nom)}\b", sources[source])) <= 1:
                if nom in PRIMITIVES_DE_REFERENCE:
                    continue
                morts.append(f"{os.path.relpath(source, WEB)} : {nom}")
        self.assertEqual(sorted(morts), [], "\n  ".join([""] + sorted(morts)))


class TestAucuneClasseCSSNeDortNonPlus(unittest.TestCase):
    """Les trois classes retirées étaient les restes d'une direction visuelle
    abandonnée — le verre dépoli et ses halos. Elles ne cassaient rien ; elles
    décrivaient un produit qui n'existe plus."""

    def test_toute_classe_declaree_est_EMPLOYEE(self):
        with open(os.path.join(WEB, "app", "globals.css"), encoding="utf-8") as f:
            css = f.read()
        declarees = set(re.findall(r"^\.([a-z][\w-]*)\s*(?:,|\{)", css, re.M))
        self.assertGreater(len(declarees), 8, "Aucune classe lue — balayage cassé.")

        tout = "".join(_sources().values())
        inutilisees = sorted(c for c in declarees if c not in tout)
        self.assertEqual(inutilisees, [], "\n  ".join([""] + inutilisees))


class TestLesFichiersRETIRES_ne_reviennent_pas(unittest.TestCase):
    """Épinglés nommément : les contrôles génériques ci-dessus se
    contourneraient en ajoutant un import de complaisance."""

    def test_glass_card_a_disparu(self):
        """Il se déclarait « la brique de base de toute l'interface » alors
        qu'aucune ligne ne l'importait — et la règle du produit est désormais
        l'inverse : pas de boîte."""
        self.assertFalse(os.path.exists(
            os.path.join(WEB, "components", "ui", "glass-card.tsx")))

    def test_la_sonde_inerte_a_disparu(self):
        self.assertFalse(os.path.exists(
            os.path.join(RACINE, "frontend", "scripts", ".saisie-site.mjs")))


class TestLibelleProfilEstDesormaisEMPLOYE(unittest.TestCase):
    """⚠️ Le contre-exemple qui donne sa nuance à tout ce fichier.

    `libelleProfil` figurait parmi les exports morts — mais son expression
    EXACTE était recopiée à la main dans l'atelier. Le supprimer aurait
    consolidé la duplication au lieu de la fermer : c'est l'APPELANT qu'il
    fallait corriger.
    """

    def test_latelier_appelle_la_fonction_au_lieu_de_la_recopier(self):
        with open(os.path.join(WEB, "components", "recommandation",
                               "atelier-recommandation.tsx"), encoding="utf-8") as f:
            source = f.read()
        code = re.sub(r"\{/\*.*?\*/\}", " ", source, flags=re.DOTALL)
        code = re.sub(r"/\*.*?\*/", " ", code, flags=re.DOTALL)
        self.assertIn("libelleProfil(profil)", code)
        self.assertNotIn("PROFILS.find((p) => p.valeur === profil)", code)


if __name__ == "__main__":
    unittest.main()
