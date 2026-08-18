"""Le build ne dépend plus de Google — et les octets servis n'ont pas bougé.

## D'où vient ce fichier

Le job CI « Web — typecheck et build » a échoué **deux fois** sur un dépôt
sain, avec un message qui n'accuse jamais sa vraie cause :

    Module not found: Can't resolve
    '@vercel/turbopack-next/internal/font/google/font'

`next/font/google` récupère les fichiers de police chez Google **pendant le
build**. Un hoquet du runner suffit donc à faire rougir une PR qui ne touche
que du Python — c'est arrivé, et le diagnostic a été refait de zéro la
première fois. Un signal qui rougit sans rapport avec le commit finit par
être relancé sans être lu, c'est-à-dire par ne plus servir à rien.

Les fichiers sont désormais versionnés (`frontend/src/fonts/`) et chargés par
`next/font/local` : plus aucune requête sortante au build.

## Ce que ces tests protègent, et ce qu'ils ne protègent pas

Ils ne vérifient pas que le site est joli — aucun test ne peut. Ils tiennent
trois propriétés vérifiables hors ligne :

1. **la dépendance ne revient pas** — `next/font/google` réimporté quelque
   part rouvrirait le flake en silence, puisque le build resterait vert les
   jours où le réseau va bien ;
2. **les octets sont ceux d'avant la bascule** — les empreintes ont été
   relevées dans `.next/static/media` AVANT de toucher au code, donc sur ce
   que le navigateur recevait réellement. Elles sont écrites ici en dur.
   ⚠️ Ce test échoue exprès si l'on met les polices à jour : c'est la même
   discipline que `test_resultats_publies.py` — le remplacement doit être un
   geste délibéré, pas une dérive ;
3. **chaque chemin déclaré résout** — un `src` mal orthographié casse le
   build, mais il le casse chez celui qui déploie ; ici il casse en 20 ms.

Aucun réseau : on lit des fichiers du dépôt.
"""

import hashlib
import os
import re
import unittest

from backend import chemins

DOSSIER = ("frontend", "src", "fonts")

# Relevées dans `frontend/.next/static/media` sur le build qui précède la bascule,
# donc sur les octets réellement servis au navigateur par la version Google.
# Les quatre correspondaient EXACTEMENT aux fichiers téléchargés — c'est ce
# qui autorise à dire que la bascule ne change rien à ce qui est rendu.
EMPREINTES = {
    "schibsted-grotesk-latin-var.woff2":
        "e3b56e90510a84ac0ed465b822e112983eaf58e37436bf769681c31f77b1f3a7",
    "ibm-plex-mono-latin-400.woff2":
        "c36f509c0a8f9f85f29cb44bc8701d8a9e0b14c499e77a884f789ead7093a7ac",
    "ibm-plex-mono-latin-500.woff2":
        "a76f53ca6612e7b3828eec2311098675b7f9849ae4169a8bcef6302aec02a6c0",
    "ibm-plex-mono-latin-600.woff2":
        "ad4580d8cb4b5f627c2d18457656732f7f7b070f7837fbc380e08054157e6f6c",
}


def _layout() -> str:
    with open(chemins.chemin("frontend", "src", "app", "layout.tsx"),
              encoding="utf-8") as f:
        return f.read()


class TestLeBuildNeSortPlusSurLeReseau(unittest.TestCase):
    """La propriété qui ferme le flake."""

    def test_aucun_fichier_du_front_nimporte_next_font_google(self):
        """⚠️ Le balayage est GLOBAL, pas limité au layout : le jour où une
        page voudra « juste une police de plus », elle rouvrirait le flake
        pour tout le monde, et le build resterait vert jusqu'au mauvais jour.
        """
        racine = chemins.chemin("frontend", "src")
        fautifs, examines = [], 0
        for dossier, _sous, fichiers in os.walk(racine):
            for nom in fichiers:
                if not nom.endswith((".ts", ".tsx")):
                    continue
                examines += 1
                with open(os.path.join(dossier, nom), encoding="utf-8") as f:
                    source = f.read()
                # Hors commentaires : ce fichier-ci, comme le layout, EXPLIQUE
                # la bascule et cite donc le module qu'il interdit. Le piège de
                # la citation a déjà été payé cinq fois dans ce dépôt.
                sans_commentaires = re.sub(r"^\s*(//|\*|/\*).*$", " ", source,
                                           flags=re.MULTILINE)
                if "next/font/google" in sans_commentaires:
                    fautifs.append(os.path.relpath(os.path.join(dossier, nom),
                                                   racine))
        # Le témoin : un balayage qui ne trouve aucun fichier passerait au vert
        # en ne vérifiant rien. Le piège a déjà été payé sur le registre des
        # analyses, où un test comptait 0 script sur 8 depuis des semaines.
        self.assertGreater(examines, 50,
                           "Le balayage n'a presque rien lu — il ne prouve rien.")
        self.assertEqual(fautifs, [],
                         "next/font/google fait dépendre le BUILD de Google.")

    def test_le_layout_charge_bien_les_polices_LOCALEMENT(self):
        source = _layout()
        self.assertIn('from "next/font/local"', source)


class TestLesOctetsServisNontPasBouge(unittest.TestCase):
    """Le fond de la bascule : la provenance change, le rendu non."""

    def test_les_quatre_fichiers_existent_et_sont_du_woff2(self):
        for nom in EMPREINTES:
            with self.subTest(police=nom):
                chemin = chemins.chemin(*DOSSIER, nom)
                self.assertTrue(os.path.exists(chemin), f"{nom} absent.")
                with open(chemin, "rb") as f:
                    entete = f.read(4)
                # Un téléchargement tronqué ou une page d'erreur HTML
                # enregistrée à la place rendrait un fichier « présent » que
                # le navigateur refuserait en silence.
                self.assertEqual(entete, b"wOF2",
                                 f"{nom} n'est pas un woff2.")

    def test_les_empreintes_sont_celles_du_build_DAVANT_la_bascule(self):
        for nom, attendue in EMPREINTES.items():
            with self.subTest(police=nom):
                with open(chemins.chemin(*DOSSIER, nom), "rb") as f:
                    obtenue = hashlib.sha256(f.read()).hexdigest()
                self.assertEqual(
                    obtenue, attendue,
                    f"{nom} n'est plus le fichier mesuré. Mettre une police à "
                    "jour est légitime — mais c'est un geste délibéré, et il "
                    "passe par ce test.")

    def test_aucun_fichier_de_police_nest_orphelin(self):
        """Un woff2 versionné que personne ne charge est du poids mort qu'on
        n'ose plus supprimer six mois plus tard, faute de savoir."""
        presents = {n for n in os.listdir(chemins.chemin(*DOSSIER))
                    if n.endswith(".woff2")}
        self.assertEqual(presents, set(EMPREINTES))
        source = _layout()
        for nom in presents:
            with self.subTest(police=nom):
                self.assertIn(nom, source)

    def test_chaque_chemin_declare_par_le_layout_RESOUT(self):
        source = _layout()
        cites = re.findall(r'"\.\./fonts/([^"]+)"', source)
        # Le témoin, encore : sans lui, une regex qui cesse de matcher (un
        # reformatage suffit) rendrait ce test vert sans rien vérifier.
        self.assertEqual(len(cites), len(EMPREINTES),
                         "Le layout ne déclare plus le nombre attendu de "
                         "polices — ou la lecture ne les trouve plus.")
        for nom in cites:
            with self.subTest(police=nom):
                self.assertTrue(os.path.exists(chemins.chemin(*DOSSIER, nom)))


class TestLaDeclarationDeGraisse(unittest.TestCase):
    """⚠️ Schibsted Grotesk est une police VARIABLE, et Google sert le MÊME
    fichier pour 400, 500, 600 et 700 — vérifié sur son API. La déclarer par
    plage n'est donc pas une approximation : c'est la forme exacte que Google
    publie pour `wght@400..700`.

    Le mode de panne que ce test attrape : quelqu'un remplace `"400 700"` par
    `"400"` en croyant nommer une graisse par défaut. Le fichier reste le
    même, la page s'affiche, et TOUT le gras du site devient une synthèse du
    navigateur — plus lourde, plus sale, et jamais signalée.
    """

    def test_la_police_de_titrage_declare_une_PLAGE(self):
        source = _layout()
        bloc = source.split("const display = localFont(")[1].split("});")[0]
        self.assertIn('weight: "400 700"', bloc)

    def test_la_mono_declare_ses_TROIS_graisses(self):
        bloc = _layout().split("const mono = localFont(")[1].split("});")[0]
        for graisse in ("400", "500", "600"):
            with self.subTest(graisse=graisse):
                self.assertIn(f'weight: "{graisse}"', bloc)


if __name__ == "__main__":
    unittest.main()
