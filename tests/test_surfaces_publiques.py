"""Les surfaces qu'on rencontre AVANT l'application — ou à sa place.

## D'où vient ce fichier

Mesuré en production le 2026-08-14, avant d'ouvrir une seule page du produit :

| sonde | réponse |
|---|---|
| `/robots.txt` | **404** |
| `/sitemap.xml` | **404** |
| une adresse inexistante | l'écran d'usine de Next, titre d'onglet compris |
| `og:image` dans l'accueil | **absent** — aucune carte d'aperçu |

Aucune de ces quatre surfaces n'était couverte par les 1 419 tests, parce
qu'aucune n'est atteinte en NAVIGUANT : on ne les rencontre qu'en partageant
un lien, en se trompant d'adresse, ou en étant un robot d'indexation.

La quatrième est la plus ironique du dépôt : `lib/identite.ts` explique que le
produit a été renommé en partie POUR son aperçu de lien — le nom a bien été
corrigé partout, et l'aperçu n'a jamais existé.

## Le mode de panne visé, et il est toujours le même

**Rien ne casse.** Un plan du site incomplet ne fait rougir aucun test ; un
`metadataBase` absent produit une adresse d'image relative que les robots
d'aperçu refusent SANS erreur ; un lien mort sur l'écran 404 n'est vu que par
quelqu'un qui est déjà perdu. C'est la famille des liens morts du README,
déjà payée ici — invisible à qui publie, subie par qui reçoit.

Aucun réseau : des fichiers, et l'arborescence de `app/`.
"""

import os
import re
import struct
import unittest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(RACINE, "frontend", "src")
APP = os.path.join(WEB, "app")


def _lire(*parties: str) -> str:
    with open(os.path.join(WEB, *parties), encoding="utf-8") as f:
        return f.read()


def _routes_reelles() -> "set[str]":
    """Les routes du site, lues dans l'ARBORESCENCE et non dans une liste.

    C'est le point de tout ce fichier : la vérité est `app/**/page.tsx`. Une
    liste écrite à la main dériverait, et la dérive est exactement ce qu'on
    cherche à attraper — la documentation du dépôt a déjà annoncé neuf routes
    pour un front qui en avait onze.
    """
    routes = set()
    for dossier, _sous, fichiers in os.walk(APP):
        if "page.tsx" not in fichiers:
            continue
        relatif = os.path.relpath(dossier, APP)
        routes.add("/" if relatif == "." else "/" + relatif.replace(os.sep, "/"))
    return routes


class TestLeBalayageTrouveReellementLesRoutes(unittest.TestCase):
    """⚠️ Le témoin, et il n'est pas décoratif.

    Tout le fichier compare des ensembles à `_routes_reelles()`. Si ce
    balayage rendait un ensemble VIDE — un dossier déplacé, une convention de
    Next qui change — chaque comparaison passerait au vert en ne vérifiant
    rien. C'est le défaut exact trouvé sur le registre des analyses, où un
    balayage examinait 0 script sur 8 et se déclarait satisfait.
    """

    def test_le_balayage_rend_les_routes_connues(self):
        routes = _routes_reelles()
        self.assertGreaterEqual(len(routes), 10,
                                f"Seulement {len(routes)} routes trouvées.")
        for attendue in ("/", "/dashboard", "/backtest", "/research",
                         "/legal", "/account"):
            with self.subTest(route=attendue):
                self.assertIn(attendue, routes)


class TestLeSitemapCouvreLeSITE(unittest.TestCase):
    """Le plan du site est DÉRIVÉ, et sa couverture est vérifiée contre `app/`."""

    @classmethod
    def setUpClass(cls):
        cls.source = _lire("app", "sitemap.ts")

    def test_il_ne_retape_pas_la_liste_des_pages(self):
        """Une seconde liste dériverait au premier ajout de route, et
        SILENCIEUSEMENT. Le plan lit `PAGES`, la déclaration unique."""
        self.assertIn("PAGES", self.source)
        self.assertIn('from "@/lib/recherche"', self.source)

    def test_PAGES_est_bien_EXPORTEE_et_porte_les_routes(self):
        recherche = _lire("lib", "recherche.ts")
        self.assertIn("export const PAGES", recherche)
        hrefs = set(re.findall(r'href:\s*"(/[^"]*)"', recherche))
        self.assertGreaterEqual(len(hrefs), 8, "PAGES semble vide.")

    def test_toute_route_PUBLIQUE_est_dans_le_plan(self):
        """⚠️ Le contrôle qui compte, et le seul qui attrape une route ajoutée
        sans y penser : on part de l'arborescence, pas d'une liste."""
        recherche = _lire("lib", "recherche.ts")
        annoncees = set(re.findall(r'href:\s*"(/[^"]*)"', recherche)) | {"/"}
        privees = set(re.findall(r'"(/[^"]*)"',
                                 self.source.split("ROUTES_PRIVEES")[1]
                                 .split("]")[0]))
        oubliees = sorted(_routes_reelles() - annoncees - privees)
        self.assertEqual(
            oubliees, [],
            "Routes absentes du plan du site ET non déclarées privées : "
            + ", ".join(oubliees))

    def test_les_routes_privees_sont_exclues(self):
        for route in ("/account", "/account/reset"):
            with self.subTest(route=route):
                self.assertIn(route, self.source)

    def test_aucune_date_de_modification_INVENTEE(self):
        """⚠️ Le dépôt ne tient aucune date de dernière modification par page.
        `new Date()` en produirait une fausse — « modifiée à chaque build »
        n'est pas une information. Le principe n°1 vaut aussi pour une
        métadonnée."""
        sans_commentaires = re.sub(r"/\*.*?\*/", " ", self.source, flags=re.DOTALL)
        sans_commentaires = re.sub(r"^\s*//.*$", " ", sans_commentaires,
                                   flags=re.MULTILINE)
        self.assertNotIn("lastModified", sans_commentaires)
        self.assertNotIn("new Date", sans_commentaires)


class TestRobotsEtLePlanNeSeCONTREDISENT_pas(unittest.TestCase):
    """Deux fichiers voisins qui décideraient différemment de la même route
    est le genre de contradiction qu'on ne voit qu'en les ouvrant tous les
    deux — donc jamais."""

    @classmethod
    def setUpClass(cls):
        cls.robots = _lire("app", "robots.ts")
        cls.sitemap = _lire("app", "sitemap.ts")

    def test_le_compte_est_refuse_aux_robots_ET_absent_du_plan(self):
        self.assertIn("/account", self.robots)
        self.assertIn("disallow", self.robots)
        self.assertIn("/account", self.sitemap)

    def test_le_plan_est_ANNONCE_aux_robots(self):
        self.assertIn("sitemap", self.robots)
        self.assertIn("sitemap.xml", self.robots)

    def test_les_deux_emploient_la_MEME_origine(self):
        for fichier, source in (("robots.ts", self.robots),
                                ("sitemap.ts", self.sitemap)):
            with self.subTest(fichier=fichier):
                self.assertIn("SITE_URL", source)

    def test_robots_nANNONCE_pas_les_routes_de_calcul(self):
        """⚠️ `robots.txt` est PUBLIC, et un attaquant le lit en premier.
        Interdire la préfixe des routes de calcul reviendrait à en publier la
        carte, pour zéro protection : ce qui protège ces routes est le
        limiteur de débit.

        ⚠️ HORS COMMENTAIRES — **huitième occurrence du piège de la
        citation** dans ce dépôt, et je viens de la payer en écrivant ce
        test : le fichier `robots.ts` EXPLIQUE dans son en-tête pourquoi il
        ne nomme pas ces routes, donc il les nomme. La règle du dépôt est
        stable et vaut ici comme partout : un contrôle textuel se fait sur le
        code, jamais sur la prose qui l'entoure.
        """
        code = re.sub(r"/\*.*?\*/", " ", self.robots, flags=re.DOTALL)
        code = re.sub(r"^\s*//.*$", " ", code, flags=re.MULTILINE)
        self.assertNotIn("/backend", code)

    def test_le_decoupage_des_commentaires_nAVALE_pas_tout(self):
        """Le témoin du contrôle précédent : si la découpe rendait une chaîne
        vide, « aucune route de calcul annoncée » serait vrai pour la plus
        mauvaise des raisons."""
        code = re.sub(r"/\*.*?\*/", " ", self.robots, flags=re.DOTALL)
        code = re.sub(r"^\s*//.*$", " ", code, flags=re.MULTILINE)
        self.assertIn("userAgent", code)
        self.assertIn("disallow", code)


class TestLaCarteDApercuDeLien(unittest.TestCase):
    """L'image que voient une messagerie, un courriel, un fil de discussion."""

    CHEMIN = os.path.join(APP, "opengraph-image.png")

    def test_elle_existe_et_next_la_trouvera(self):
        """Next détecte `opengraph-image.png` PAR CONVENTION, à côté du
        layout racine. Déplacée, elle cesse d'être émise sans rien casser."""
        self.assertTrue(os.path.exists(self.CHEMIN),
                        "La carte d'aperçu est absente : un lien partagé "
                        "arriverait nu, au moment du premier contact.")

    def test_elle_mesure_1200x630(self):
        """Le format attendu par les robots d'aperçu. Un autre rapport se
        fait rogner, et la composition étant alignée à gauche, le rognage
        central couperait le nom."""
        with open(self.CHEMIN, "rb") as f:
            entete = f.read(24)
        # PNG : signature 8 octets, puis le bloc IHDR dont les deux entiers
        # 32 bits gros-boutistes sont la largeur et la hauteur.
        largeur, hauteur = struct.unpack(">II", entete[16:24])
        self.assertEqual((largeur, hauteur), (1200, 630))

    def test_elle_reste_sous_la_limite_des_robots(self):
        """8 Mo pour Open Graph, 5 Mo pour la carte Twitter. Au-delà, Next
        FAIT ÉCHOUER le build — mieux vaut le savoir ici."""
        self.assertLess(os.path.getsize(self.CHEMIN), 5 * 1024 * 1024)

    def test_aucun_fichier_alt_INERTE_ne_traine(self):
        """⚠️ La convention `opengraph-image.alt.txt` NE FONCTIONNE PAS ici.

        Mesuré sur deux builds : le fichier posé à l'endroit documenté n'émet
        aucune balise. La résolution du `.alt.txt` vit dans le chargeur
        *webpack* du paquet installé, or cette version construit avec
        **Turbopack** — la convention est ignorée sans erreur ni
        avertissement.

        Le fichier a donc été RETIRÉ plutôt que laissé : un fichier qui ne
        fait rien tout en ayant l'air de faire quelque chose est exactement
        ce que ce dépôt appelle du code mort porteur d'une affirmation
        fausse. La limite est écrite dans `layout.tsx`, à l'endroit où
        quelqu'un la chercherait.
        """
        self.assertFalse(
            os.path.exists(os.path.join(APP, "opengraph-image.alt.txt")),
            "Fichier alt inerte : la convention est ignorée sous Turbopack.")
        layout = _lire("app", "layout.tsx")
        self.assertIn("Turbopack", layout)


class TestLeLayoutEMET_reellement_lApercu(unittest.TestCase):
    """Une carte présente sur le disque et jamais annoncée ne sert à rien."""

    @classmethod
    def setUpClass(cls):
        cls.layout = _lire("app", "layout.tsx")

    def test_metadataBase_est_pose(self):
        """⚠️ Sans lui, Next émet une adresse RELATIVE pour `og:image`, que
        les robots d'aperçu ne résolvent pas — la carte se dégrade en lien nu,
        sans erreur nulle part."""
        self.assertIn("metadataBase", self.layout)
        self.assertIn("SITE_URL", self.layout)

    def test_openGraph_et_twitter_sont_declares(self):
        self.assertIn("openGraph", self.layout)
        self.assertIn("twitter", self.layout)
        self.assertIn("summary_large_image", self.layout)

    def test_lorigine_canonique_est_declaree_UNE_fois(self):
        """Une seule constante, et elle porte une origine ABSOLUE.

        ⚠️ Le défaut est `http://localhost:3000`, pas un domaine de
        production : un domaine écrit en dur serait faux pour tout déploiement
        autre que celui de son auteur, et faux SANS erreur. Ce qu'on épingle
        est donc la forme — un schéma, une origine, surchargeable par
        `SITE_URL` — jamais une adresse particulière.
        """
        import re

        identite = _lire("lib", "identite.ts")
        self.assertIn("export const SITE_URL", identite)
        declaration = identite.split("export const SITE_URL")[1][:300]
        self.assertIn("process.env.SITE_URL", declaration,
                      "Un déploiement doit pouvoir imposer son origine.")
        self.assertRegex(
            declaration, r'"https?://[^"]+"',
            "Le repli doit être une origine ABSOLUE : `metadataBase` exige un "
            "schéma, et une adresse relative fait refuser la carte d'aperçu "
            "par les robots, sans erreur nulle part.")
        # Une SEULE origine dans tout le fichier : deux valeurs plausibles et
        # l'on ne saurait plus laquelle fait foi.
        self.assertEqual(
            len(re.findall(r'"https?://[^"]+"', identite)), 1,
            "Plus d'une origine déclarée dans identite.ts.")


class TestLEcran404(unittest.TestCase):
    """Une adresse qui n'existe pas doit rester DANS le produit."""

    @classmethod
    def setUpClass(cls):
        cls.source = _lire("app", "not-found.tsx")

    def test_il_existe(self):
        """Sans ce fichier, Next sert son écran d'usine — et c'est son titre
        qui devient celui de l'onglet, mesuré en production."""
        self.assertIn("export default function", self.source)

    def test_il_dit_ce_quon_PEUT_faire(self):
        """La règle des états vides du dépôt : « introuvable » suivi de rien
        laisse le bouton « retour » pour seule issue."""
        self.assertIn("Start here", self.source)

    def test_ses_liens_viennent_de_la_declaration_UNIQUE(self):
        """⚠️ Un href recopié ici deviendrait mort au premier renommage —
        c'est-à-dire un lien mort SUR l'écran des liens morts."""
        self.assertIn("PAGES", self.source)
        self.assertIn('from "@/lib/recherche"', self.source)

    def test_tous_ses_debuts_resolvent_vers_une_route_reelle(self):
        debuts = re.findall(r'"(/[a-z-]+)"',
                            self.source.split("const DEBUTS")[1].split("]")[0])
        self.assertGreaterEqual(len(debuts), 3)
        for href in debuts:
            with self.subTest(href=href):
                self.assertIn(href, _routes_reelles())

    def test_il_echoue_au_BUILD_plutot_que_de_rendre_un_lien_mort(self):
        """Une route renommée doit casser la compilation, pas produire un
        lien silencieusement inerte."""
        self.assertIn("throw new Error", self.source)

    def test_il_nest_pas_indexable(self):
        """Une page d'erreur n'a pas de contenu propre et son adresse n'est
        pas stable : l'indexer pollue les résultats du produit."""
        self.assertIn("index: false", self.source)

    def test_il_ne_promet_pas_un_raccourci_INVISIBLE_au_doigt(self):
        """⚠️ La barre n'affiche « ⌘K » qu'à partir de `sm`, et un téléphone
        n'a pas cette touche. Nommer le raccourci ici enverrait chercher un
        repère qui n'existe pas sur l'écran qu'on a sous les yeux."""
        corps = re.sub(r"/\*.*?\*/", " ", self.source, flags=re.DOTALL)
        corps = re.sub(r"\{/\*.*?\*/\}", " ", corps, flags=re.DOTALL)
        self.assertNotIn("⌘K", corps)


if __name__ == "__main__":
    unittest.main()
