"""Les chiffres de l'architecture décrivent le code RÉEL.

## D'où vient ce fichier

Un audit a confronté `docs/architecture/` au dépôt. Seize affirmations
chiffrées étaient fausses, réparties sur huit documents : « cinq tables »
quand il y en a six, « 15 routes » puis « 18 routes » pour la même API,
« 9 routes » pour un front qui en a onze, et — la plus coûteuse — *« le projet
Supabase n'existe pas encore »* dans le document qui décrit la base, alors que
la pile réelle est en place et testée depuis trois sessions.

Ces documents sont **le matériau de référence du projet**. Un chiffre faux y coûte
plus cher qu'ailleurs : il est lu par quelqu'un qui ne peut pas le recouper, et
il décrédibilise les chiffres justes qui l'entourent.

## Pourquoi un test, et pas une relecture

La dérive est silencieuse par construction : ajouter une table ou une route ne
fait rougir aucun test, ne casse aucun build, et le document reste
plausible. C'est exactement le mode de panne des liens morts du README, déjà
payé une fois — et corrigé de la même façon, par un contrôle qui RÉSOUT au
lieu de croire.

⚠️ Ce test épingle des COMPTES, jamais de la prose. Un document dont chaque
phrase serait testée cesserait d'être un document.

Aucun réseau : on lit le dépôt.
"""

import os
import re
import unittest

from backend import chemins

DOCS = ("docs",)


def _compter_les_tests() -> int:
    """Le nombre RÉEL de tests du dépôt.

    ⚠️ Jumeau assumé de celui de `test_plan_du_memoire.py`. On ne l'importe
    pas : la suite est découverte avec `tests/` pour RACINE, donc les modules
    y sont importés sous le nom `test_xxx` — un import croisé marcherait à la
    découverte et casserait sur `python -m unittest tests.test_...`. Quatre
    lignes dupliquées coûtent moins qu'un import qui dépend du mode de
    lancement.
    """
    import unittest as ut

    return ut.defaultTestLoader.discover(chemins.chemin("tests")).countTestCases()


def _routes_du_front() -> "set[str]":
    """Une route = un dossier portant `page.tsx`, la convention de l'App
    Router. On les compte à la SOURCE, jamais dans une liste tenue à la main."""
    racine = chemins.chemin("frontend", "src", "app")
    routes = set()
    for dossier, _sous, fichiers in os.walk(racine):
        if "page.tsx" in fichiers:
            routes.add("/" + os.path.relpath(dossier, racine).replace(".", ""))
    return routes


def _tables() -> "set[str]":
    dossier = chemins.chemin("supabase", "migrations")
    tables = set()
    for nom in sorted(os.listdir(dossier)):
        if not nom.endswith(".sql"):
            continue
        with open(os.path.join(dossier, nom), encoding="utf-8") as f:
            tables |= set(re.findall(
                r"CREATE TABLE IF NOT EXISTS public\.([a-z_]+)", f.read()))
    return tables


def _routes_de_lapi() -> int:
    """Les décorateurs des routeurs, plus la sonde de santé.

    ⚠️ On ne peut pas interroger `app.routes` : l'application monte un
    attrape-tout (`/api/{reste:path}`) pour rendre un 404 en enveloppe JSON, et
    FastAPI ne montre alors que deux chemins. Compter les décorateurs est la
    seule lecture qui corresponde à ce que le tableau du document énumère.
    """
    dossier = chemins.chemin("backend", "service", "routes")
    total = 0
    for nom in sorted(os.listdir(dossier)):
        if not nom.endswith(".py"):
            continue
        with open(os.path.join(dossier, nom), encoding="utf-8") as f:
            total += len(re.findall(r"@router\.(?:get|post)\(", f.read()))
    return total + 1  # `/health`, déclarée sur l'application elle-même


def _documents() -> "list[tuple[str, str]]":
    dossier = chemins.chemin(*DOCS)
    docs = []
    for nom in sorted(os.listdir(dossier)):
        if nom.endswith(".md"):
            with open(os.path.join(dossier, nom), encoding="utf-8") as f:
                docs.append((nom, f.read()))
    return docs


class TestLesComptesCitesSontJustes(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.docs = _documents()
        cls.tables = _tables()
        cls.front = _routes_du_front()
        cls.api = _routes_de_lapi()

    def test_le_balayage_lit_reellement_les_documents(self):
        """Le témoin. Un dossier renommé rendrait tous les contrôles verts en
        ne lisant rien — le défaut exact du registre des analyses, qui
        examinait 0 script sur 8 depuis des semaines."""
        self.assertGreaterEqual(len(self.docs), 6)
        self.assertGreaterEqual(len(self.tables), 5)
        self.assertGreaterEqual(len(self.front), 8)
        self.assertGreaterEqual(self.api, 15)

    def test_aucun_document_nannonce_un_mauvais_nombre_de_TABLES(self):
        attendu = len(self.tables)
        fautifs = []
        for nom, texte in self.docs:
            for m in re.finditer(r"(\d+) tables\b", texte):
                if int(m.group(1)) != attendu:
                    fautifs.append(f"{nom} : « {m.group(0)} » (réel : {attendu})")
        self.assertEqual(fautifs, [], "\n  ".join([""] + fautifs))

    def test_aucun_document_nannonce_un_mauvais_nombre_de_ROUTES(self):
        """⚠️ Deux comptes différents cohabitent — les routes du FRONT et
        celles de l'API — et un document peut citer l'un ou l'autre. On
        accepte donc l'un des deux, et on refuse tout le reste : c'est ce qui
        distingue « ce chiffre décrit autre chose » de « ce chiffre est
        faux »."""
        admis = {len(self.front), self.api}
        fautifs = []
        for nom, texte in self.docs:
            # ⚠️ Un QUALIFICATIF change le compte : « 7 routes de calcul »
            # désigne celles qui passent sous le limiteur de débit, et c'est
            # juste. Ne juger que les comptes NUS évite de « corriger » un
            # chiffre exact — le faux positif coûte plus cher que le silence,
            # parce qu'il fait éditer un document qui avait raison.
            for m in re.finditer(r"(\d+) routes\b(?!\s+(?:de |d'|sous |authentifi))",
                                 texte):
                if int(m.group(1)) not in admis:
                    fautifs.append(
                        f"{nom} : « {m.group(0)} » (front {len(self.front)}, "
                        f"API {self.api})")
        self.assertEqual(fautifs, [], "\n  ".join([""] + fautifs))

    def test_le_README_ne_ment_pas_sur_ses_COMPTES(self):
        """⚠️ Le README est la VITRINE — la première page que voit un lecteur
        externe, et la seule que beaucoup liront.

        Il annonçait « 837 tests » et « 15 routes » pour un dépôt qui en a
        1 487 et 21, et rien ne lisait ces chiffres : les gardes ne
        balayaient que `docs/architecture/`. Un compte faux y coûte plus cher
        qu'ailleurs, parce qu'il est lu par quelqu'un qui ne peut pas le
        recouper et qu'il décrédibilise les chiffres justes qui l'entourent.

        Le compte de tests est vérifié en ORDRE DE GRANDEUR (±10 %), comme
        celui du plan du rapport : un chiffre figé au test près rougirait à
        chaque commit, donc finirait ignoré.
        """
        with open(chemins.chemin("README.md"), encoding="utf-8") as f:
            readme = f.read()

        fautifs = []
        for m in re.finditer(r"(\d+) routes\b(?!\s+(?:de |d'|sous |authentifi))",
                             readme):
            if int(m.group(1)) not in {len(self.front), self.api}:
                fautifs.append(f"« {m.group(0)} » (front {len(self.front)}, "
                               f"API {self.api})")

        reel = _compter_les_tests()
        for m in re.finditer(r"([\d   ]+) offline tests", readme):
            annonce = int(re.sub(r"\D", "", m.group(1)))
            if not 0.9 * reel <= annonce <= 1.1 * reel:
                fautifs.append(f"« {annonce} offline tests » pour {reel} réels")

        self.assertEqual(fautifs, [], "\n  ".join([""] + fautifs))

    def test_le_README_dit_les_VARIABLES_quil_faut_vraiment(self):
        """⚠️ Il promettait « une seule variable » pour le site.

        Déployé ainsi, le site se construit, s'affiche et calcule des
        portefeuilles — mais **toute la couche compte disparaît sans un
        mot** : connexion, portefeuilles sauvegardés, préférences, assistant.
        Le code masque ces entrées quand les variables manquent (une porte qui
        ne mène nulle part est pire que pas de porte), donc la panne est
        silencieuse par conception : seule la documentation peut prévenir.

        Il affirmait aussi qu'aucune variable `NEXT_PUBLIC_*` n'existe — deux
        existent — et que l'API n'a aucune autre authentification, alors que
        deux routes exigent un compte depuis la couche SaaS.
        """
        with open(chemins.chemin("README.md"), encoding="utf-8") as f:
            readme = f.read()
        for variable in ("NEXT_PUBLIC_SUPABASE_URL",
                         "NEXT_PUBLIC_SUPABASE_ANON_KEY"):
            with self.subTest(variable=variable):
                self.assertIn(variable, readme)
        # Les deux affirmations retournées, épinglées par leur contraire.
        self.assertNotIn("one variable", readme)
        self.assertNotIn("no other\n  authentication", readme)
        # Et le témoin qui compte : la clé de SERVICE ne doit JAMAIS être
        # recommandée à l'hébergeur du site. On lit la section, pas le
        # fichier — la clé est légitimement citée ailleurs, côté serveur.
        section = readme.split("### Frontend host")
        self.assertEqual(len(section), 2,
                         "La section de déploiement du site a disparu du "
                         "README : ce contrôle ne vérifierait plus rien.")
        self.assertNotIn("SUPABASE_SERVICE_KEY=", section[1][:1600])

    def test_chaque_table_du_schema_est_NOMMEE_quelque_part(self):
        """Une table qu'aucun document ne mentionne est une table dont
        personne ne sait qu'elle existe — `market_daily` était dans ce cas."""
        tout = " ".join(texte for _nom, texte in self.docs)
        for table in sorted(self.tables):
            with self.subTest(table=table):
                self.assertIn(table, tout)


class TestLesAffirmationsDETAT(unittest.TestCase):
    """Ce qui n'est pas un compte mais un FAIT, et qui se périme aussi."""

    @classmethod
    def setUpClass(cls):
        cls.docs = _documents()

    def test_aucun_document_ne_dit_que_supabase_reste_a_creer(self):
        """Le projet existe, il est lié, ses migrations sont appliquées et son
        isolation est prouvée contre la pile réelle. Le document qui décrit la
        base affirmait le contraire."""
        for nom, texte in self.docs:
            with self.subTest(document=nom):
                self.assertNotIn("n'existe pas encore", texte)

    def test_aucun_document_ne_nie_lexistence_des_COMPTES(self):
        """L'authentification est livrée : la ranger sous « ce que le système
        ne fait pas, par conception » ferait passer une fonctionnalité pour un
        refus délibéré."""
        for nom, texte in self.docs:
            with self.subTest(document=nom):
                self.assertNotIn("aucun compte utilisateur", texte.lower())

    def test_les_chemins_cites_par_larchitecture_RESOLVENT(self):
        """La même règle que le plan du rapport : un chemin cité qui ne résout
        pas se découvre au moment le plus coûteux — quand quelqu'un l'ouvre."""
        motif = re.compile(
            r"`((?:backend|frontend|supabase|tests|docs|experiments)/[\w./-]+)`")
        manquants = []
        for nom, texte in self.docs:
            for chemin in set(motif.findall(texte)):
                if chemin.endswith("/") or "*" in chemin:
                    continue
                if not os.path.exists(chemins.chemin(*chemin.split("/"))):
                    manquants.append(f"{nom} : {chemin}")
        self.assertEqual(manquants, [], "\n  ".join([""] + manquants))


if __name__ == "__main__":
    unittest.main()
