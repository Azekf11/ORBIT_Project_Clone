"""Le code vit dans `backend/`, les données à la racine — et ça ne dérive pas.

**Ce fichier existe à cause d'un chiffre : trois jours de quota Groq.**

Avant le regroupement du code, neuf modules écrivaient chacun
`PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))`. Tant que tout
vivait à la racine, les neuf tombaient juste — par accident, pas par
construction. Les déplacer d'un cran a rendu les neuf faux d'un coup : ils
auraient cherché `backtest_results.json`, `agents_campaign_progress.json` et
`data/` dans `backend/`, où rien de tout cela ne se trouve.

La conséquence la plus chère n'est pas une exception, c'est un SILENCE : une
reprise de campagne qui ne trouve pas son fichier de progression ne s'arrête
pas — elle repart de la période 1 et rebrûle le quota déjà dépensé. Vingt-quatre
périodes collectées, trois jours d'attente, effacés sans un message.

Les tests ci-dessous épinglent donc la seule chose qui compte : **où les
fichiers de données sont réellement cherchés**. Aucun réseau, aucun appel de
modèle, aucune écriture.
"""

import ast
import os
import unittest

from backend import chemins

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND = os.path.join(RACINE, "backend")


class TestLaRacineEstUnique(unittest.TestCase):
    """Un seul endroit décide où vivent les données."""

    def test_la_racine_est_le_depot_pas_le_paquet(self):
        self.assertEqual(chemins.RACINE_PROJET, RACINE)
        self.assertNotEqual(chemins.RACINE_PROJET, BACKEND,
                            "RACINE_PROJET désigne backend/ : toutes les "
                            "données seraient cherchées au mauvais endroit.")

    def test_les_deux_noms_designent_la_meme_chose(self):
        """`PROJECT_DIR` est conservé pour les modules qui lisaient déjà ce
        nom. Deux noms pour deux calculs finiraient par diverger."""
        self.assertEqual(chemins.PROJECT_DIR, chemins.RACINE_PROJET)

    def test_les_racines_des_sous_paquets_convergent(self):
        """`noyau` et `preflight` calculaient chacun la leur. Une seule
        divergence suffit à faire chercher un fichier ailleurs."""
        from backend import preflight
        from backend.noyau import config as config_noyau

        self.assertEqual(config_noyau.RACINE_PROJET, chemins.RACINE_PROJET)
        self.assertEqual(preflight.RACINE, chemins.RACINE_PROJET)


class TestAucunModuleNeRecalculeSaRacine(unittest.TestCase):
    """La duplication que `chemins.py` existe pour supprimer.

    Le contrôle porte sur l'ARBRE SYNTAXIQUE, pas sur une recherche de texte :
    un commentaire qui cite le motif interdit — et ce projet en écrit — ne
    doit pas faire échouer le test, alors qu'une vraie affectation le doit.
    """

    def _affectations_de_racine(self, chemin):
        """Les `X = os.path.dirname(...(__file__))` réellement présents."""
        arbre = ast.parse(open(chemin, encoding="utf-8").read())
        trouves = []
        for noeud in ast.walk(arbre):
            if not isinstance(noeud, ast.Assign):
                continue
            source = ast.dump(noeud.value)
            if "'dirname'" in source and "'__file__'" in source:
                cibles = [t.id for t in noeud.targets if isinstance(t, ast.Name)]
                trouves += cibles
        return trouves

    def test_seul_chemins_py_derive_la_racine(self):
        coupables = {}
        for dossier, _, noms in os.walk(BACKEND):
            if "__pycache__" in dossier:
                continue
            for nom in sorted(noms):
                if not nom.endswith(".py"):
                    continue
                p = os.path.join(dossier, nom)
                if os.path.relpath(p, RACINE) == os.path.join("backend", "chemins.py"):
                    continue
                trouves = self._affectations_de_racine(p)
                if trouves:
                    coupables[os.path.relpath(p, RACINE)] = trouves
        self.assertEqual(
            coupables, {},
            "Ces modules recalculent une racine au lieu d'importer "
            f"`backend.chemins` : {coupables}. Chacun deviendra faux au "
            "prochain déplacement de fichier, et sans un message.")


class TestLesDonneesRestentALaRacine(unittest.TestCase):
    """Les fichiers que le projet lit et écrit, à leur vraie place."""

    def test_les_resultats_publies_sont_cherches_a_la_racine(self):
        """Ils sont gelés, cités par le rapport et vérifiés par
        `test_resultats_publies.py`. Les chercher dans `backend/` ferait
        répondre 404 à toutes les routes d'un coup."""
        from backend import api

        for fichier in (api.RESULTS_FILE, api.PROGRESS_FILE, api.AGENTS_FILE):
            with self.subTest(fichier=os.path.basename(fichier)):
                self.assertEqual(os.path.dirname(fichier), RACINE)
                self.assertTrue(os.path.exists(fichier) or "agents_run" in fichier)

    def test_la_reprise_de_campagne_cherche_au_BON_endroit(self):
        """**Le test qui vaut trois jours de quota.**

        `collect_agents_campaign` lit sa progression pour savoir quelles
        périodes sont déjà acquises. Si le chemin désignait `backend/`, le
        fichier serait introuvable, la reprise repartirait de la période 1, et
        vingt-quatre périodes déjà payées seraient recollectées — sans erreur,
        sans avertissement, juste trois jours de plus.
        """
        from backend import collect_agents_campaign as collecte

        self.assertEqual(os.path.dirname(collecte.OUTPUT_FILE), RACINE)
        self.assertEqual(os.path.basename(collecte.OUTPUT_FILE),
                         "agents_campaign_progress.json")
        # Et la grille de dates vient du bras A publié, lui aussi à la racine.
        self.assertEqual(os.path.dirname(collecte.PROGRESS_SOURCE), RACINE)
        self.assertTrue(os.path.exists(collecte.PROGRESS_SOURCE))

    def test_larchive_usdt_est_cherchee_a_la_racine(self):
        """Prérequis silencieux de toute collecte : `data/` n'est pas
        versionné, donc absent d'un clone frais. Le chercher dans `backend/`
        ferait démarrer une collecte qui brûle du quota avant d'échouer."""
        from backend.noyau import sources

        self.assertTrue(sources.USDT_ARCHIVE_CSV.startswith(RACINE + os.sep))
        self.assertNotIn(os.sep + "backend" + os.sep, sources.USDT_ARCHIVE_CSV)

    def test_le_journal_du_direct_est_cherche_a_la_racine(self):
        """Le site le sonde toutes les 1,2 s via `/api/agents/progress` ; écrit
        ailleurs que lu, la salle des agents resterait vide en pleine course."""
        from backend import api
        from backend.agents import progress

        self.assertEqual(os.path.dirname(progress.FICHIER), RACINE)
        self.assertEqual(progress.FICHIER, api.AGENTS_PROGRESS_FILE,
                         "Le producteur et le lecteur du journal doivent "
                         "désigner exactement le même fichier.")


class TestLesLiensDuReadme(unittest.TestCase):
    """Chaque lien relatif du README résout vers un fichier qui existe.

    **Le trou par lequel c'est passé** : le regroupement dans `backend/` a
    déplacé `agents/README.md`, et trois liens du README — la vitrine GitHub
    du projet — sont restés morts pendant deux jours. Un lien cassé ne casse
    rien : GitHub affiche un 404 au clic, et seul un lecteur EXTERNE le voit —
    précisément la personne devant qui la vitrine doit tenir.
    """

    def test_chaque_lien_relatif_resout(self):
        import re

        with open(os.path.join(RACINE, "README.md"), encoding="utf-8") as f:
            texte = f.read()
        liens = re.findall(r"\]\(([^)]+)\)", texte)
        relatifs = [lien for lien in liens
                    if not lien.startswith(("http://", "https://", "#"))]
        self.assertGreater(len(relatifs), 5, "Le motif d'extraction est cassé.")
        for lien in relatifs:
            chemin = lien.split("#")[0]
            with self.subTest(lien=lien):
                self.assertTrue(
                    os.path.exists(os.path.join(RACINE, chemin)),
                    f"Le README pointe vers `{chemin}`, qui n'existe pas — "
                    "un 404 que seul un lecteur externe rencontrera.")

    def test_chaque_note_de_contexte_est_indexee(self):
        """L'index de `docs/research/` pourrit en SILENCE : une note ajoutée
        sans sa ligne d'index reste invisible pour qui découvre le dossier
        par son README — constaté avec QUATRE notes récentes absentes, dont
        `architecture.md`, écrite précisément comme point d'entrée pour qui
        reprend le projet. Le sens inverse est couvert aussi : une ligne
        d'index vers une note supprimée est un lien mort."""
        import re

        dossier = os.path.join(RACINE, "docs", "research")
        with open(os.path.join(dossier, "README.md"), encoding="utf-8") as f:
            index = f.read()
        notes = sorted(n for n in os.listdir(dossier)
                       if n.endswith(".md") and n != "README.md")
        self.assertGreater(len(notes), 15, "Le dossier a fondu : extraction cassée.")
        for note in notes:
            with self.subTest(note=note):
                self.assertIn(
                    f"({note})", index,
                    f"`{note}` existe mais n'est pas dans l'index — "
                    "invisible pour qui découvre le dossier.")
        for lien in re.findall(r"\]\(([a-z0-9-]+\.md)\)", index):
            with self.subTest(lien=lien):
                self.assertTrue(
                    os.path.exists(os.path.join(dossier, lien)),
                    f"L'index pointe vers `{lien}`, qui n'existe pas.")

    def test_chaque_chemin_cite_par_la_documentation_resout(self):
        """La documentation cite ses sources par chemin — c'est ce qui la rend
        utilisable, et c'est aussi ce qui pourrit : un fichier renommé rend la
        citation muette sans qu'aucune compilation ne bronche, et le lecteur
        le découvre au moment le plus coûteux, quand il essaie d'ouvrir le
        fichier. Même remède que pour les liens du README."""
        import re

        dossier = os.path.join(RACINE, "docs")
        textes = []
        for nom in sorted(os.listdir(dossier)):
            if nom.endswith(".md"):
                with open(os.path.join(dossier, nom), encoding="utf-8") as f:
                    textes.append((nom, f.read()))
        self.assertGreaterEqual(len(textes), 6, "Le dossier docs/ a fondu.")

        # Parmi les `citations`, seuls les CHEMINS : caractères de chemin
        # uniquement (pas d'espace, de parenthèse, de « = »…), et soit un
        # séparateur, soit une extension connue. `1/(1+5·dispersion)` ou
        # `frequency=horizon_days` ne passent pas ce filtre.
        vus = 0
        for nom, texte in textes:
            cites = re.findall(r"`([A-Za-z0-9_.\-/]+)`", texte)
            chemins = sorted({c for c in cites
                              if c.startswith(("backend/", "frontend/", "docs/",
                                               "tests/", "supabase/",
                                               "experiments/"))})
            for cite in chemins:
                vus += 1
                with self.subTest(document=nom, chemin=cite):
                    self.assertTrue(
                        os.path.exists(os.path.join(RACINE, cite.rstrip("/"))),
                        f"{nom} cite `{cite}`, qui n'existe pas — un chemin "
                        "mort que seul un lecteur externe rencontrera.")
        self.assertGreater(vus, 15, "L'extraction est cassée : aucun chemin lu.")


class TestLesCommandesAffichees(unittest.TestCase):
    """Une commande affichée doit être copiable-collable.

    Les points d'entrée sont désormais des MODULES (`python3 -m backend.x`).
    `python3 backend/x.py` échoue avec « No module named 'backend' » — un
    message qui ne dit pas quoi corriger. Aucun message du projet ne doit
    encore proposer l'ancienne forme.
    """

    def test_les_commandes_de_la_CI_sont_importables(self):
        """**Le trou par lequel le regroupement `backend/` est passé.**

        La CI exécutait `python -c "import preflight; ..."`. Après le
        déplacement, ce module n'existe plus à la racine : les trois jobs
        Python sont passés au rouge alors que la suite locale était verte,
        parce que rien ne vérifiait le WORKFLOW lui-même.

        Le contrôle qui suit couvre le fichier de CI et le lanceur — les deux
        seuls endroits hors de `backend/` qui écrivent du Python à exécuter.
        """
        import re

        interdits = ("ablation_agents", "api", "black_litterman", "chemins",
                     "collect_agents_campaign", "confidence_calibration",
                     "paper_portfolio", "power_analysis", "preflight",
                     "recommendation", "risk", "risk_guard",
                     "robustness_analysis", "agents", "noyau")
        for relatif in (os.path.join(".github", "workflows", "ci.yml"),
                        "demarrer.sh"):
            chemin = os.path.join(RACINE, relatif)
            if not os.path.exists(chemin):
                continue
            with open(chemin, encoding="utf-8") as f:
                texte = f.read()
            # Les formes CORRECTES sont retirées d'abord. Un lookbehind ne
            # suffit pas : `from backend import preflight` contient bel et
            # bien la sous-chaîne `import preflight`, et la première version
            # de ce test échouait donc sur le code sain — attrapé en le
            # jouant, pas en le relisant.
            reste = re.sub(r"from backend(\.[\w.]+)? import [\w, ]+", " ", texte)
            reste = re.sub(r"import backend(\.[\w.]+)?", " ", reste)
            for module in interdits:
                motif = rf"\b(?:import {module}\b|from {module}[. ])"
                with self.subTest(fichier=relatif, module=module):
                    self.assertIsNone(
                        re.search(motif, reste),
                        f"{relatif} importe `{module}` sans passer par "
                        "`backend.` : ce module a déménagé, et la commande "
                        "échouera là où aucun test local ne la joue.")

    def test_les_commandes_docker_de_la_doc_nomment_des_services_reels(self):
        """Le mode d'emploi Docker est écrit pour quelqu'un qui ne connaît
        PAS Docker : il copie-colle, et un message d'erreur (« no such
        service ») ne lui dit pas quoi corriger. Deux dérives possibles, ni
        l'une ni l'autre visible à la relecture — un service renommé dans
        `docker-compose.yml`, ou un module Python renommé dans une commande
        `--entrypoint python … -m backend.x`."""
        import re

        doc = os.path.join(RACINE, "docs", "local-development.md")
        with open(doc, encoding="utf-8") as f:
            texte = f.read()
        with open(os.path.join(RACINE, "docker-compose.yml"), encoding="utf-8") as f:
            compose = f.read()
        services = set(re.findall(r"^  ([a-z]+):$", compose, re.MULTILINE))
        self.assertTrue({"api", "frontend", "collecte"} <= services,
                        f"Extraction des services cassée : {services}")

        cites = set(re.findall(
            r"docker compose (?:--profile \w+ )?"
            r"(?:run --rm |logs -f |build --no-cache )"
            r"(?:--entrypoint \w+ )?([a-z]+)", texte))
        self.assertTrue(cites, "Aucune commande de service trouvée dans la doc.")
        for service in cites:
            with self.subTest(service=service):
                self.assertIn(
                    service, services,
                    f"La doc lance `{service}`, absent de docker-compose.yml : "
                    "« no such service » chez quelqu'un qui ne connaît pas Docker.")

        for module in set(re.findall(r"-m (backend\.[\w.]+)", texte)):
            with self.subTest(module=module):
                self.assertTrue(
                    os.path.exists(os.path.join(
                        RACINE, module.replace(".", os.sep) + ".py")),
                    f"La doc appelle `{module}`, qui n'existe pas.")

    def test_aucun_message_ne_propose_lancienne_forme(self):
        import re

        motif = re.compile(r"python3 (?!-m )([a-z_]+)\.py")
        coupables = {}
        for dossier, _, noms in os.walk(BACKEND):
            if "__pycache__" in dossier:
                continue
            for nom in sorted(noms):
                if not nom.endswith((".py", ".md")):
                    continue
                p = os.path.join(dossier, nom)
                trouves = motif.findall(open(p, encoding="utf-8").read())
                if trouves:
                    coupables[os.path.relpath(p, RACINE)] = sorted(set(trouves))
        self.assertEqual(coupables, {},
                         f"Commandes qui ne marchent plus : {coupables}")


if __name__ == "__main__":
    unittest.main()
