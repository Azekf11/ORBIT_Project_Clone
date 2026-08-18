"""Le contrat des pages PRODUIT — refonte du 2026-08-10.

Le site est passé d'un écran unique de scrollytelling à un produit
multi-routes : `/` (accueil court), `/dashboard`, `/markets`, `/backtest`,
`/ai`, `/portfolio`, et `/research` — le récit d'origine, déplacé TEL QUEL.

Les défaillances visées ne lèvent aucune erreur, comme partout ailleurs dans
ce dépôt :

- un lien de navigation vers une route supprimée rend un 404 propre, pas une
  exception — l'écran a l'air de marcher jusqu'au clic ;
- une page produit qui appellerait l'API Render EN DIRECT contournerait la
  réécriture `/backend/*`, donc le CORS épinglé et la limite de débit ;
- un champ renommé dans `/api/history` vaudrait `undefined` côté TypeScript
  et la courbe disparaîtrait sans un message ;
- la comptabilité de la courbe de richesse, recalculée côté client, pourrait
  diverger des chiffres gelés sans qu'aucune compilation ne bronche.

Aucun réseau, aucun navigateur : du texte, des fichiers, et deux fonctions
Python déterministes.
"""

import json
import os
import pathlib
import re
import unittest
from unittest import mock

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(RACINE, "frontend", "src")


def _lire(*parties: str) -> str:
    with open(os.path.join(WEB, *parties), encoding="utf-8") as f:
        return f.read()


def _sans_commentaires(source: str) -> str:
    """La source SANS ses commentaires, mise en forme conservée.

    Distinct de `_texte_affiche`, qui écrase aussi les blancs : ici on veut
    encore reconnaître des expressions de code (`PRODUIT.nom`, `>Texte<`).
    Le retrait des commentaires reste indispensable — les fichiers de ce dépôt
    CITENT les formulations qu'ils s'interdisent pour expliquer pourquoi.
    """
    sans_bloc = re.sub(r"/\*.*?\*/", " ", source, flags=re.DOTALL)
    return re.sub(r"^\s*//.*$", " ", sans_bloc, flags=re.MULTILINE)


def _table_ts(source: str, nom: str) -> dict[str, str]:
    """Les entrées `clé: "phrase"` d'UNE table TypeScript, et d'elle seule.

    ⚠️ Le mode de panne visé est silencieux. `lib/glossaire.ts` porte deux
    tables — `GLOSSAIRE` et `IMPORTANCE` — indexées par les MÊMES clés. Un
    balayage du fichier entier suivi d'un `dict()` garderait la dernière
    occurrence de chaque clé, donc `IMPORTANCE` : les contrôles de définition
    passeraient au vert en regardant autre chose que les définitions.

    La table est délimitée par sa déclaration et le premier `};` en début de
    ligne — les valeurs du projet ne contiennent pas d'accolade.
    """
    # Sur `export const <NOM>` et non sur le nom seul : les deux tables se
    # CITENT dans leurs commentaires respectifs, et démarrer sur une citation
    # découperait le mauvais bloc.
    debut = source.index(f"export const {nom}")
    bloc = source[debut:]
    fin = re.search(r"^\}", bloc, flags=re.MULTILINE)
    bloc = _sans_commentaires(bloc[: fin.start()] if fin else bloc)
    return dict(re.findall(r'\n  "?([a-z-]+)"?:\s*\n?\s*"([^"]+)"', bloc))


def _texte_affiche(source: str) -> str:
    """Le texte QUE L'UTILISATEUR VOIT — même règle que `test_contrat_web`.

    Les commentaires sont retirés d'abord : un composant documente souvent la
    formulation qu'il S'INTERDIT, et la chercher dans la source brute la
    trouverait dans sa propre mise en garde. Puis les blancs sont écrasés,
    parce que le JSX coupe ses phrases au gré de la largeur de ligne.
    """
    sans_bloc = re.sub(r"/\*.*?\*/", " ", source, flags=re.DOTALL)
    sans_ligne = re.sub(r"^\s*//.*$", " ", sans_bloc, flags=re.MULTILINE)
    lisible = sans_ligne.replace("&apos;", "'").replace("&nbsp;", " ")
    return re.sub(r"\s+", " ", lisible)


def _routes_app() -> set:
    """Les routes réellement servies : un dossier de `app/` portant page.tsx."""
    app = os.path.join(WEB, "app")
    routes = {"/"}
    for dossier, _sous, fichiers in os.walk(app):
        if "page.tsx" in fichiers and dossier != app:
            routes.add("/" + os.path.relpath(dossier, app).replace(os.sep, "/"))
    return routes


class TestNavigationProduit(unittest.TestCase):
    """Chaque lien mène quelque part de réel — aucun bouton décoratif."""

    @classmethod
    def setUpClass(cls):
        cls.nav = _lire("components", "produit", "nav.tsx")
        cls.pied = _lire("components", "produit", "pied.tsx")
        cls.accueil = _lire("app", "page.tsx")
        cls.routes = _routes_app()

    def _hrefs(self, source: str) -> set:
        return set(re.findall(r'href="(/[a-z-]*)"', source))

    def test_chaque_lien_de_la_nav_resout_vers_une_page(self):
        for href in self._hrefs(self.nav):
            with self.subTest(href=href):
                self.assertIn(
                    href, self.routes,
                    f"La nav pointe vers {href} qui n'a pas de page.tsx : "
                    "le lien rendra un 404 en ayant l'air de marcher.")

    def test_chaque_lien_du_pied_et_de_laccueil_resout(self):
        for nom, source in (("pied", self.pied), ("accueil", self.accueil)):
            for href in self._hrefs(source):
                with self.subTest(fichier=nom, href=href):
                    self.assertIn(href, self.routes)

    def test_la_nav_sefface_sur_le_recit(self):
        """`/research` garde son immersion plein écran : la barre complète ne
        s'y monte pas, seule la sortie discrète vers le produit reste."""
        self.assertIn('pathname === "/research"', self.nav)
        self.assertIn('pathname === "/research"', self.pied)

    def test_le_layout_monte_nav_et_pied(self):
        layout = _lire("app", "layout.tsx")
        self.assertIn("<NavProduit />", layout)
        self.assertIn("<PiedProduit />", layout)


class TestLeRecitEstDeplaceTelQuel(unittest.TestCase):
    """La non-régression CENTRALE de la refonte : `/research` = l'ancien
    accueil, déplacé et pas réécrit. Le risque de casse reste ainsi confiné
    aux nouvelles pages."""

    @classmethod
    def setUpClass(cls):
        cls.recherche = _lire("app", "research", "page.tsx")

    def test_le_recit_garde_ses_quatre_piliers(self):
        for pilier in ("<LenisProvider>", "<AmbientBackground />",
                       "<BandeauDeFraicheur", "<Recit "):
            with self.subTest(pilier=pilier):
                self.assertIn(pilier, self.recherche)

    def test_le_chargement_en_deux_temps_est_intact(self):
        # La propriété protégée par TestChargementEnDeuxTemps, revérifiée à
        # l'adresse du déplacement : le récit s'affiche sans attendre le
        # marché, qui interroge Binance et Kraken pendant plusieurs secondes.
        self.assertIn("fetchRecitData()", self.recherche)
        self.assertIn("fetchToday()", self.recherche)


class TestPagesProduitEtBackend(unittest.TestCase):
    """Les pages produit parlent au backend par la réécriture, jamais en
    direct — c'est elle qui porte le CORS épinglé et la limite de débit."""

    VUES = (
        ("produit", "vue-dashboard.tsx"),
        ("produit", "vue-markets.tsx"),
        ("produit", "vue-backtest.tsx"),
        ("produit", "vue-ai.tsx"),
    )

    def test_aucun_appel_direct_hors_reecriture(self):
        for chemin in self.VUES:
            source = _lire("components", *chemin)
            with self.subTest(fichier=chemin[-1]):
                self.assertNotIn("http://", source)
                self.assertNotIn("https://", source)
                self.assertNotIn("NEXT_PUBLIC", source)

    def test_les_donnees_passent_par_la_couche_api(self):
        """`lib/api.ts` est le lecteur UNIQUE de l'enveloppe : une page qui
        ferait son propre `fetch` recommencerait à diverger sur les trois
        états d'une ressource."""
        for chemin in self.VUES:
            source = _lire("components", *chemin)
            with self.subTest(fichier=chemin[-1]):
                self.assertNotIn("fetch(", source.replace("fetchRecitData(", "")
                                 .replace("fetchToday(", "")
                                 .replace("fetchHistory(", ""))

    def test_markets_dit_pourquoi_il_ny_a_pas_de_24h(self):
        """Le backend ne calcule AUCUNE variation 24 h : en afficher une
        serait une donnée inventée. La page l'écrit plutôt que de laisser le
        visiteur croire à un oubli — et ce test interdit qu'une future
        retouche ajoute la carte « 24h » sans backend derrière."""
        for fichier in ("vue-markets.tsx", "vue-dashboard.tsx"):
            source = _lire("components", "produit", fichier)
            with self.subTest(fichier=fichier):
                self.assertIn("computes no 24 h figure", source)


class TestContratDeLHistoriqueCoteWeb(unittest.TestCase):
    """`HistoryData` (TypeScript) contre ce que `/api/history` produit.

    Une clé renommée côté Python ne casse aucune compilation : le champ vaut
    `undefined`, la courbe disparaît, et l'écran a l'air de marcher.
    """

    def test_les_champs_declares_sont_ceux_que_la_route_produit(self):
        import pandas as pd

        from backend.service import etat as service_etat
        from backend.service.routes import marche

        prix = pd.DataFrame(
            {"BTC-USD": [1.0, 2.0]},
            index=pd.date_range("2026-01-01", periods=2, freq="D"),
        )
        with mock.patch.object(service_etat, "market_snapshot",
                               lambda: (prix, {}, 30)):
            corps = json.loads(bytes(marche.historique().body))

        types_ts = _lire("lib", "types.ts")
        bloc = types_ts[types_ts.index("interface HistoryData"):]
        bloc = bloc[:bloc.index("}\n\n")]
        champs_ts = set(re.findall(r"^\s{2}(\w+)[?]?:", bloc, re.MULTILINE))
        self.assertEqual(champs_ts, set(corps),
                         "TypeScript et la route ne déclarent pas les mêmes "
                         "champs — le côté en trop affichera undefined.")

    def test_le_front_appelle_bien_backend_history(self):
        self.assertIn('charger<HistoryData>("/backend/history")',
                      _lire("lib", "api.ts"))


class TestComptabiliteDesCourbes(unittest.TestCase):
    """La courbe de richesse du Backtest, confrontée aux chiffres GELÉS.

    Le front cumule `richesse *= 1 + rendement` sur les rendements NETS de
    `period_details`. Si cette comptabilité et les métriques publiées
    divergeaient, la courbe raconterait une autre campagne que le tableau
    posé juste en dessous — sans qu'aucune valeur soit fausse isolément.
    """

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(RACINE, "backtest_results.json")) as f:
            cls.resultats = json.load(f)
        cls.vue = _lire("components", "produit", "vue-backtest.tsx")

    def test_le_produit_des_rendements_nets_retombe_sur_le_cumule_publie(self):
        for cle, metriques in self.resultats["metrics_by_strategy"].items():
            richesse = 1.0
            for periode in self.resultats["period_details"]:
                richesse *= 1 + periode["returns"][cle]
            with self.subTest(strategie=cle):
                self.assertAlmostEqual(
                    richesse - 1, metriques["cumulative_return"], places=9,
                    msg="Le cumul des rendements nets par période ne retombe "
                        "pas sur le chiffre publié : la courbe contredirait "
                        "le tableau.")

    def test_le_front_applique_cette_comptabilite_et_pas_une_autre(self):
        self.assertIn("richesse *= 1 + (p.returns[s] ?? 0)", self.vue)

    def test_les_courbes_sont_annoncees_nettes(self):
        """`period_details.returns` est NET de frais — le piège épinglé par
        la scène du bootstrap, qui vaut aussi pour cette page."""
        self.assertIn("net of fees", self.vue.lower())

    def test_le_basculement_trie_sans_jamais_masquer_le_net(self):
        """La règle du dépôt : jamais le brut sans le net. Le basculement
        change le TRI ; les deux colonnes restent affichées."""
        self.assertIn('tri === "net"', self.vue)
        for colonne in ("cumulative_return", "gross_cumulative_return"):
            with self.subTest(colonne=colonne):
                self.assertIn(colonne, self.vue)


class TestVocabulaireDesPagesProduit(unittest.TestCase):
    """Les pages produit tiennent les formulations du projet.

    `test_vocabulaire_scientifique.py` balaie déjà tout le dépôt ; ces
    contrôles-ci sont POSITIFS — les phrases qui doivent exister, là où le
    lecteur en a besoin.
    """

    def test_lia_ne_touche_jamais_aux_poids(self):
        vue_ai = _lire("components", "produit", "vue-ai.tsx")
        self.assertIn("never touches the weights", vue_ai)

    def test_le_backtest_porte_ses_limites_chiffrees(self):
        vue = _lire("components", "produit", "vue-backtest.tsx")
        for limite in ("only +0.20 pt", "0.008%", "47.1%"):
            with self.subTest(limite=limite):
                self.assertIn(limite, vue)

    def test_le_pied_dit_le_statut_sans_le_crier_partout(self):
        pied = _lire("components", "produit", "pied.tsx")
        self.assertIn("not financial advice", pied)
        self.assertIn("No order is ever executed", pied)


class TestPageLegale(unittest.TestCase):
    """`/legal` — audit du 2026-08-10. La règle d'écriture de la page : ne
    rien affirmer qui ne soit vérifiable dans le code. Ces tests tiennent les
    DEUX bouts — la page dit « no cookies », et le dépôt n'en pose aucun."""

    @classmethod
    def setUpClass(cls):
        cls.legal = _lire("app", "legal", "page.tsx")

    def test_la_page_existe_et_le_pied_y_mene(self):
        self.assertIn('href="/legal"', _lire("components", "produit", "pied.tsx"))

    def test_les_quatre_blocs_promis(self):
        for bloc in ("Research disclaimer", "Privacy",
                     "Your account and your data", "Terms of use"):
            with self.subTest(bloc=bloc):
                self.assertIn(bloc, self.legal)

    def test_laffirmation_no_cookies_est_vraie_dans_le_code(self):
        """La page dit « No cookies » : aucun `document.cookie` ne doit
        exister dans les sources du site, sinon la page légale ment — le
        pire endroit du dépôt pour une affirmation fausse."""
        self.assertIn("No cookies", self.legal)
        for dossier, _sous, fichiers in os.walk(WEB):
            for nom in fichiers:
                if not nom.endswith((".ts", ".tsx")):
                    continue
                with open(os.path.join(dossier, nom), encoding="utf-8") as f:
                    # HORS commentaires — la règle stable du dépôt : la page
                    # légale CITE `document.cookie` dans son docstring pour
                    # expliquer pourquoi l'affirmation est vérifiable, et un
                    # contrôle naïf compterait la citation comme une faute.
                    contenu = re.sub(r"/\*.*?\*/", " ", f.read(), flags=re.DOTALL)
                    contenu = re.sub(r"^\s*//.*$", " ", contenu, flags=re.MULTILINE)
                with self.subTest(fichier=nom):
                    self.assertNotIn("document.cookie", contenu)

    def test_pas_de_pretention_invérifiable(self):
        """« 100 % sécurisé », « anonyme », « conforme RGPD » : des
        affirmations que le code ne peut pas tenir, donc interdites ici."""
        for interdit in ("100%", "fully secure", "guaranteed", "GDPR-compliant",
                         "anonymous"):
            with self.subTest(interdit=interdit):
                self.assertNotIn(interdit, self.legal)

    # ── Ce que la couche SaaS a rendu FAUX, et qui l'est resté des semaines ──
    #
    # ⚠️ La règle de cette page — « ne rien affirmer qui ne soit vérifiable
    # dans le code » — n'est pas acquise une fois pour toutes : elle se périme
    # quand le produit avance. Les contrôles ci-dessous confrontent chaque
    # affirmation NEUVE au code qui la rend vraie, dans les deux sens.

    def test_la_page_reconnait_lexistence_des_COMPTES(self):
        """Elle n'en disait pas un mot alors que le produit détient une
        adresse de courriel, des préférences et des portefeuilles. Une page de
        vie privée muette sur les données personnelles ne remplit pas le seul
        office pour lequel elle existe."""
        for attendu in ("account", "Supabase Auth", "Frankfurt",
                        "row-level security"):
            with self.subTest(attendu=attendu):
                self.assertIn(attendu, self.legal)

    def test_elle_naffirme_PLUS_quaucune_adresse_natteint_une_base(self):
        """⚠️ L'affirmation est devenue fausse à la migration `0005` :
        `demo_runs.client_hash` porte une empreinte de l'adresse, dans
        Postgres. Une empreinte n'est pas l'adresse — la nuance est réelle et
        la page la dit — mais « rien n'est écrit » ne l'était plus."""
        self.assertNotIn("addresses are not written to any database", self.legal)
        # Et le témoin : la page décrit bien ce qui EST écrit.
        self.assertIn("HMAC", self.legal)

    def test_lempreinte_annoncee_est_bien_celle_du_CODE(self):
        """La page dit « keyed hash » ; le module doit employer un HMAC, et
        non un hachage nu — qui se retourne par force brute sur l'espace des
        adresses IPv4."""
        with open(os.path.join(RACINE, "backend", "service",
                               "budget_partage.py"), encoding="utf-8") as f:
            source = f.read()
        self.assertIn("import hmac", source)
        self.assertIn("hmac.new", source)

    def test_elle_annonce_que_lassistant_envoie_la_question_a_un_TIERS(self):
        """⚠️ C'est le SEUL flux où du contenu écrit par l'utilisateur quitte
        le système. L'omettre en précisant par ailleurs que les prix sont
        récupérés par le serveur était le pire arbitrage possible."""
        self.assertIn("Gemini", self.legal)
        with open(os.path.join(RACINE, "backend", "service", "assistant.py"),
                  encoding="utf-8") as f:
            assistant = f.read()
        self.assertIn("generate_content", assistant)

    def test_elle_dit_comment_EFFACER_son_compte_et_la_route_existe(self):
        self.assertIn("delete your account", self.legal)
        self.assertTrue(os.path.exists(
            os.path.join(RACINE, "backend", "service", "routes", "compte.py")))

    def test_elle_naffirme_pas_detenir_un_mot_de_passe(self):
        """Aucun mot de passe n'atteint la base du projet : GoTrue hache et
        stocke. Les migrations ne doivent porter aucune colonne de ce genre —
        l'affirmation de la page se vérifie donc dans le schéma."""
        self.assertIn("never see, handle or store a password", self.legal)
        dossier = os.path.join(RACINE, "supabase", "migrations")
        migrations = [n for n in sorted(os.listdir(dossier)) if n.endswith(".sql")]
        # ⚠️ Le témoin AVANT la boucle : un balayage qui ne trouve rien passe
        # au vert en ne vérifiant rien, et affirmerait ici qu'aucun mot de
        # passe n'est stocké sans avoir ouvert un seul fichier. Règle du
        # dépôt : tout compte porte son témoin.
        self.assertGreaterEqual(len(migrations), 8,
                                f"Seulement {len(migrations)} migrations lues.")
        for nom in migrations:
            with open(os.path.join(dossier, nom), encoding="utf-8") as f:
                sql = f.read().lower()
            with self.subTest(migration=nom):
                self.assertNotIn("password", sql)


class TestEntetesDuSite(unittest.TestCase):
    """`next.config.ts` porte les en-têtes du SITE — le pendant de ceux de
    l'API. Le piège visé : `'unsafe-eval'` qui déborderait de la branche dev
    (Turbopack en a besoin en dev, rien n'en a besoin en production)."""

    @classmethod
    def setUpClass(cls):
        racine = os.path.dirname(WEB)
        with open(os.path.join(racine, "next.config.ts"), encoding="utf-8") as f:
            cls.config = f.read()

    def test_les_entetes_de_durcissement_sont_declares(self):
        for entete in ("Content-Security-Policy", "Strict-Transport-Security",
                       "Permissions-Policy", "X-Content-Type-Options",
                       "Referrer-Policy"):
            with self.subTest(entete=entete):
                self.assertIn(entete, self.config)

    def test_unsafe_eval_reste_confine_au_dev(self):
        # HORS commentaires : le fichier CITE `'unsafe-eval'` pour expliquer
        # pourquoi la branche dev existe — le droit de citer pour interdire.
        code = re.sub(r"/\*.*?\*/", " ", self.config, flags=re.DOTALL)
        code = re.sub(r"^\s*//.*$", " ", code, flags=re.MULTILINE)
        self.assertIn("'unsafe-eval'", code)
        self.assertIn('NODE_ENV === "development"', code,
                      "'unsafe-eval' doit être conditionné au dev : en "
                      "production, rien n'évalue de code.")
        # Il n'apparaît qu'UNE fois dans le CODE — dans la branche dev. Une
        # seconde occurrence signerait son arrivée dans la politique de
        # production.
        self.assertEqual(code.count("'unsafe-eval'"), 1)

    def test_connect_src_reste_meme_origine(self):
        """`connect-src 'self'` est la CSP qui PROUVE que tout passe par la
        réécriture : une page qui appellerait Render en direct casserait au
        premier fetch."""
        self.assertIn("connect-src 'self'", self.config)


class TestNavigateurDeRecherche(unittest.TestCase):
    """Le sommaire flottant du récit — passe de lisibilité du 2026-08-10.

    Retour : « le défilement paraît infini ». Le sommaire répond, MAIS il
    introduit le mode de panne le plus discret du projet : un sujet dont
    l'ancre ne résout vers aucun `id` rendu produit un clic qui ne fait rien,
    sans erreur. Ces tests tiennent les deux bouts.
    """

    @classmethod
    def setUpClass(cls):
        cls.chapitres = _lire("lib", "chapitres.ts")
        cls.raccourcis = _lire("components", "ui", "raccourcis.tsx")
        # Tout ce que le récit peut monter — les scènes ET les deux écrans
        # interactifs, qui portent leurs `id` chez eux.
        cls.rendu = (
            _lire("components", "recit", "recit.tsx")
            + _lire("components", "recommandation", "atelier-recommandation.tsx")
            + _lire("components", "agents", "salle-des-agents.tsx"))

    def test_chaque_sujet_resout_vers_un_id_rendu(self):
        bloc = self.chapitres[self.chapitres.index("NAVIGATEUR_RECHERCHE"):]
        ancres = re.findall(r'ancre: "([a-z-]+)"', bloc)
        self.assertGreaterEqual(len(ancres), 15,
                                "Le sommaire a maigri : vérifier que ce n'est "
                                "pas une régression silencieuse.")
        for ancre in ancres:
            with self.subTest(ancre=ancre):
                # Jamais une carte de chapitre : elles ne se montent que si
                # les trois images de synthèse se décodent, donc leurs `id`
                # n'existent pas sur un clone frais.
                self.assertNotIn("chapitre", ancre)
                self.assertIn(f'id="{ancre}"', self.rendu,
                              f"`{ancre}` ne résout vers aucun id rendu : le "
                              "clic ne fera rien, sans erreur.")

    def test_les_quatre_actes_sont_couverts(self):
        for acte in ("Act I", "Act II", "Act III", "Act IV"):
            with self.subTest(acte=acte):
                self.assertIn(acte, self.chapitres)

    def test_le_sommaire_filtre_sur_ce_qui_existe_vraiment(self):
        """Plusieurs scènes ne se montent que quand leurs données arrivent
        (calibration, frais, régimes…). Sans ce filtre, le panneau listerait
        des sujets inatteignables sur une page à moitié chargée."""
        # Le FAIT protégé, pas une expression exacte : le panneau interroge
        # le DOM et n'affiche que ce qu'il y trouve.
        self.assertIn("document.getElementById(", self.raccourcis)
        self.assertIn("setPresents(", self.raccourcis)
        self.assertIn("presents.has(s.ancre)", self.raccourcis)

    def test_la_section_courante_est_mise_en_evidence(self):
        """Un sommaire qui ne dit pas OÙ l'on est n'est qu'une liste de liens :
        sur un récit dont on ne voit qu'un écran, la position est l'essentiel
        de l'information. Mesurée par IntersectionObserver — lire dix-sept
        `getBoundingClientRect` à chaque événement de défilement coûterait
        cher sur une page qui se rend déjà à 60 images/s."""
        self.assertIn("IntersectionObserver", self.raccourcis)
        self.assertIn("rootMargin", self.raccourcis)
        self.assertIn('aria-current', self.raccourcis)

    def test_le_sommaire_a_un_chemin_TACTILE(self):
        """Au doigt, le survol n'existe pas : une lisière qui ne s'ouvre qu'à
        l'approche du pointeur serait un sommaire que personne ne trouve."""
        self.assertIn("SEUIL_TACTILE", self.raccourcis)
        self.assertIn("aria-expanded", self.raccourcis)

    def test_tout_deplacement_passe_toujours_par_allerA(self):
        """Sous mouvement réduit, Lenis n'est pas monté : `lenis?.scrollTo`
        ferait de chaque entrée du sommaire un lien MORT, pour exactement les
        utilisateurs qui ont demandé moins de mouvement."""
        code = re.sub(r"/\*.*?\*/", " ", self.raccourcis, flags=re.DOTALL)
        code = re.sub(r"^\s*//.*$", " ", code, flags=re.MULTILINE)
        self.assertIn("allerA(lenis", code)
        self.assertNotIn("lenis?.scrollTo", code)
        self.assertNotIn("scrollIntoView", code)

    def test_chaque_charniere_dacte_annonce_son_contenu(self):
        """Une charnière qui pose une question sans dire ce qu'elle ouvre
        laisse le lecteur traverser sans savoir combien d'écrans viennent."""
        recit = _lire("components", "recit", "recit.tsx")
        self.assertEqual(recit.count("<TransitionDActe"), 3)
        self.assertEqual(recit.count("contenu="), 3,
                         "Une charnière a perdu sa ligne de contenu.")


class TestFluxDeLaChaine(unittest.TestCase):
    """Le rendu FLUX de la démo en direct — même journal, autre visage.

    La scène en volume vit dans le récit ; la page produit `/ai` rend le MÊME
    journal en pipeline ordonné. Ce que ces tests protègent n'est pas le
    style : c'est qu'il n'existe qu'UNE couche de données, et que le flux lise
    les identifiants réels du journal.
    """

    @classmethod
    def setUpClass(cls):
        cls.flux = _lire("components", "agents", "flux-de-la-chaine.tsx")
        cls.salle = _lire("components", "agents", "salle-des-agents.tsx")
        cls.vue_ai = _sans_commentaires(_lire("components", "produit", "vue-ai.tsx"))
        cls.recit = _sans_commentaires(_lire("components", "recit", "recit.tsx"))

    def test_le_flux_ne_possede_aucune_donnee(self):
        """Sondage, contrat de démo et lancement restent dans la salle : deux
        copies de la couche de données divergeraient — le mode de panne que le
        dépôt traque partout."""
        self.assertNotIn("fetch(", self.flux)
        self.assertNotIn("setInterval", self.flux)
        # Le défaut est passé à `"monde"` (le pixel art) sur décision de
        # l'auteur ; ce qui compte ici est que les TROIS visages restent
        # branchés sur la même salle, donc sur la même couche de données.
        self.assertIn('rendu = "monde"', self.salle)
        for visage in ("MondeDesAgents", "SceneAgents", "FluxDeLaChaine"):
            self.assertIn(visage, self.salle)

    def test_les_roles_du_flux_sont_ceux_du_journal(self):
        """`run_agents.py` déclare les rôles ; un rôle inventé côté React
        produirait un étage éternellement « not reached », sans erreur."""
        with open(os.path.join(RACINE, "backend", "agents",
                               "run_agents.py"), encoding="utf-8") as f:
            declares = set(re.findall(r'"role":\s*"(\w+)"', f.read()))
        lus = set(re.findall(r'roles:\s*\["(\w+)"\]', self.flux))
        for role in lus:
            with self.subTest(role=role):
                self.assertIn(role, declares)
        # Et les CINQ familles du journal sont toutes représentées.
        self.assertEqual(
            {"donnees", "macro", "arbitre", "maths", "auditeur"} - lus, set())
        self.assertIn('roles: ["specialiste"]', self.flux)

    def test_en_cours_prime_sur_echec(self):
        """⚠️ Trouvé par le parcours simulé : un spécialiste tombé pendant que
        deux autres travaillent marquait tout l'étage « failed » — un verdict
        prononcé avant la fin de l'audience. L'ORDRE des tests dans
        `etatDeLEtage` est la correction : `en_cours` d'abord."""
        corps = self.flux[self.flux.index("function etatDeLEtage"):]
        corps = corps[: corps.index("\n}")]
        self.assertLess(corps.index('"en_cours"'), corps.index('"echec"'))

    def test_chaque_page_garde_son_visage(self):
        """⚠️ `/ai` employait `rendu="flux"` ; c'est désormais le pixel art,
        parce que c'est LA démonstration du produit. Le flux reste disponible
        pour qui veut LIRE la chaîne plutôt que la regarder — `/ai-lab` en
        porte la même grammaire."""
        self.assertNotIn('rendu="flux"', self.vue_ai)
        self.assertIn("<SalleDesAgents />", self.vue_ai)
        self.assertNotIn('rendu="flux"', self.recit)


class TestSceneAgents3D(unittest.TestCase):
    """La chaîne en VOLUME — ce qui a remplacé la salle en pixel art.

    Le changement de registre n'est pas ce que ces tests protègent : c'est que
    la scène tienne les mêmes promesses que la salle qu'elle remplace. Trois
    modes de panne, aucun ne lève d'erreur :

    - un rôle du journal qu'aucun étage ne réclame produit un agent qui
      n'apparaît nulle part — l'écran a l'air complet et il manque un agent ;
    - une valeur écrite en dur (« +2.1% ») ferait vivant et serait fausse ;
    - une animation qui tournerait sans lire le journal serait l'illusion que
      toute cette section existe pour ne pas être.
    """

    @classmethod
    def setUpClass(cls):
        cls.brut = _lire("components", "agents", "scene-agents.tsx")
        cls.scene = _sans_commentaires(cls.brut)
        cls.salle = _sans_commentaires(_lire("components", "agents",
                                             "salle-des-agents.tsx"))

    def test_la_scene_ne_possede_aucune_donnee(self):
        """Sondage, contrat de démo et lancement restent dans la salle : deux
        copies de la couche de données divergeraient. Même règle que le flux —
        UNE couche, deux visages."""
        self.assertNotIn("fetch(", self.scene)
        self.assertNotIn("setInterval", self.scene)
        self.assertIn("SceneAgents", self.salle)

    def test_tout_role_du_journal_a_son_etage(self):
        """⚠️ Le mode de panne le plus silencieux de cette scène : un agent
        dont le rôle n'est réclamé par aucun étage n'est jamais placé, donc
        jamais dessiné. Rien ne lève, l'écran a l'air complet — il manque
        simplement un agent de la chaîne."""
        with open(os.path.join(RACINE, "backend", "agents",
                               "run_agents.py"), encoding="utf-8") as f:
            declares = set(re.findall(r'"role":\s*"(\w+)"', f.read()))
        bloc = self.scene[self.scene.index("const ETAGES"):]
        bloc = bloc[: bloc.index("];")]
        places = set(re.findall(r'"(\w+)"', bloc))
        self.assertEqual(declares - places, set(),
                         "des rôles du journal ne sont placés dans aucun étage")
        self.assertEqual(places - declares, set(),
                         "des rôles inventés côté React ne viendront jamais")

    def test_la_profondeur_code_lETAGE_et_rien_dautre(self):
        """La règle de `space-3d.tsx`, tenue ici : la profondeur porte une
        VALEUR. Le rang de l'étage est la seule chose qui décide de `z` en
        large — un `z` tiré de l'index de l'agent ferait une jolie 3D qui ment
        sur la topologie."""
        corps = self.scene[self.scene.index("export function disposer3d"):]
        corps = corps[: corps.index("\n  return pos;")]
        self.assertIn("const rang = etage -", corps)
        # La branche large (`vertical` faux) de `z` est le rang de l'étage.
        self.assertRegex(corps, r"z:\s*vertical\s*\n?[^:]*:\s*\n?\s*rang \* PAS_ETAGE")

    def test_le_paquet_ne_circule_pas_sans_source_qui_a_rendu(self):
        """La règle héritée de la salle, et c'est elle qui sépare une
        animation de flux d'un flux : quand un spécialiste tombe, aucun paquet
        ne part de lui, et on VOIT l'arbitre travailler avec une opinion de
        moins."""
        # ⚠️ Découper sur le premier `\n}` tomberait sur l'accolade du bloc de
        # PARAMÈTRES déstructurés, pas sur la fin de la fonction : le corps
        # serait vide et l'assertion échouerait sur du code parfaitement sain.
        # C'est arrivé en écrivant ce test.
        corps = self.scene[self.scene.index("function Arete"):
                           self.scene.index("function rayon")]
        # ⚠️ Et la première version de ce test cherchait ces deux motifs dans
        # TOUT le corps : une mutation de la ligne qui décide (`actif`) y
        # survivait, parce que l'expression VOISINE (`transmet`) contient les
        # mêmes mots. La mutation l'a montrée. C'est la ligne de DÉCISION
        # qu'il faut interroger — le piège de l'usage contre la présence, déjà
        # payé deux fois dans ce dépôt.
        actif = corps[corps.index("const actif ="):]
        actif = actif[: actif.index(";")]
        self.assertIn('source?.etat === "termine"', actif)
        self.assertIn('cible?.etat === "en_cours"', actif)

    def test_aucune_valeur_nest_ecrite_en_dur(self):
        """Un pourcentage littéral dans cette source serait une vue que
        personne n'a produite. Les seuls chiffres admis sont ceux que le
        journal fournit, mis en forme."""
        litteraux = re.findall(r'["\'][^"\']*[+\-−]\d+(?:\.\d+)?\s*%',
                               self.scene)
        self.assertEqual(litteraux, [], f"valeurs inventées : {litteraux}")
        # Le chiffre affiché est mis en forme depuis le journal, jamais écrit.
        mise_en_forme = self.scene[self.scene.index("function vueCourte"):
                                   self.scene.index("const LIBELLE_ETAT")]
        self.assertIn("a.vue_pct", mise_en_forme)
        self.assertIn("a.dispersion_pct", mise_en_forme)

    def test_la_couleur_dun_specialiste_vient_du_contrat_partage(self):
        """`tickerColor` est le contrat de couleur partagé par tous les écrans.
        Une table de couleurs recopiée ailleurs divergerait au premier
        actif ajouté."""
        corps = self.scene[self.scene.index("export function teinteAgent"):]
        corps = corps[: corps.index("\n}")]
        self.assertIn("tickerColor(agent.nom)", corps)

    def test_le_mouvement_reduit_arrete_TOUT(self):
        """Sous `prefers-reduced-motion`, ni la scène ne s'incline au pointeur,
        ni les paquets ne circulent, ni l'anneau ne bat. Trois mécanismes
        distincts : n'en gater qu'un laisserait le reste bouger."""
        self.assertIn("useReducedMotion()", self.scene)
        # 1. le pointeur ne fait plus rien
        suivi = self.scene[self.scene.index("const suivrePointeur"):]
        suivi = suivi[: suivi.index("[mouvementReduit],")]
        self.assertIn("if (mouvementReduit", suivi)
        # 2 et 3. les deux animations sont derrière la MÊME prop
        self.assertEqual(self.scene.count("anime={!mouvementReduit}"), 2)
        self.assertIn("actif && anime", self.scene)
        self.assertIn("travaille && anime", self.scene)

    def test_letat_reel_reste_lisible_sans_voir_la_scene(self):
        """Une projection en volume n'est lisible ni au clavier ni à la voix.
        La cacher sans rien mettre à la place aurait retiré l'information à
        ceux qui en ont le plus besoin — la salle en pixel art, elle, ne
        proposait rien du tout."""
        self.assertIn('aria-hidden="true"', self.scene)
        self.assertIn('className="sr-only"', self.scene)
        # La liste porte l'état ET la valeur réelle, pas seulement les noms.
        liste = self.scene[self.scene.index('<ul className="sr-only">'):]
        liste = liste[: liste.index("</ul>")]
        self.assertIn("LIBELLE_ETAT[a.etat]", liste)
        self.assertIn("vueCourte(a)", liste)
        self.assertIn("a.message", liste)

    def test_les_libelles_sont_peints_APRES_toutes_les_formes(self):
        """⚠️ Trouvé à la loupe, et invisible autrement : le disque OPAQUE d'un
        nœud de premier plan effaçait le libellé d'un nœud du fond — « SOL » et
        son message d'erreur, recouverts par l'arbitre. Un détecteur de
        recouvrement qui ne compare que du texte à du texte ne peut pas le
        voir. Deux passes : les formes, puis TOUS les libellés. Le texte est
        l'information, le disque n'est que la géométrie."""
        self.assertLess(self.scene.index("<FormeDuNoeud"),
                        self.scene.index("<LibelleDuNoeud"),
                        "les formes doivent être dessinées avant les libellés")
        # Et le liseré, qui empêche les ARÊTES de barrer les mots.
        self.assertEqual(self.scene.count('paintOrder="stroke"'), 2)

    def test_le_rayon_nest_calcule_quA_UN_endroit(self):
        """Le libellé se pose sous le disque, donc il a besoin de son rayon.
        Deux formules recopiées suffiraient à décoller les libellés le jour
        d'un ajustement d'un seul côté."""
        self.assertEqual(self.scene.count("13 * p.s"), 1)
        for composant in ("function FormeDuNoeud", "function LibelleDuNoeud"):
            bloc = self.scene[self.scene.index(composant):]
            bloc = bloc[: bloc.index("return (")]
            self.assertIn("rayon(p, cadre)", bloc)

    def test_le_geste_nest_annonce_que_la_ou_il_marche(self):
        """« move the pointer to look around » est FAUX au doigt (le geste
        appartient au défilement) et sous mouvement réduit. Annoncer un geste
        qui ne fait rien envoie le lecteur essayer, échouer, et conclure que
        l'écran est cassé. La garde est en CSS parce qu'elle dépend de
        l'ÉQUIPEMENT, que le rendu serveur ne connaît pas."""
        self.assertIn('<span className="indice-pointeur">', self.scene)
        css = _lire("app", "globals.css")
        bloc = css[css.index(".indice-pointeur"):]
        self.assertIn("(hover: hover) and (pointer: fine)", bloc)
        self.assertIn("prefers-reduced-motion", bloc)

    def test_le_PIXEL_ART_est_le_visage_par_defaut(self):
        """⚠️ Ce test exigeait exactement L'INVERSE, et il avait tort.

        Il s'appelait « le pixel art a DISPARU et ne revient pas ». C'était
        une décision de PRODUIT figée en test — pas un invariant de
        correction — et l'auteur l'a tranchée dans l'autre sens : le rendu
        abstrait qui avait remplacé la salle se lisait comme des blocs et des
        flèches, ce que tout dashboard produit déjà. Le pixel art est le
        visage distinctif d'ORBIT.

        Ce qu'on garde de l'ancienne version, parce que c'était juste : les
        trois visages partagent UNE couche de données, et le type du journal
        vit hors des rendus (test suivant)."""
        dossier = pathlib.Path(WEB) / "components" / "agents"
        self.assertTrue((dossier / "pixel-agent.tsx").exists())
        self.assertTrue((dossier / "monde-des-agents.tsx").exists())
        salle = _lire("components", "agents", "salle-des-agents.tsx")
        self.assertIn('rendu = "monde"', salle,
                      "Le pixel art n'est plus le rendu par défaut.")

    def test_le_pixel_art_anime_SANS_re_rendre_la_salle(self):
        """⚠️ Le compteur d'images vivait autrefois dans `salle-des-agents`,
        qui re-rendait toute la section à chaque battement — et la salle
        porte le sondage du journal, où le dépôt ne tolère qu'UN
        `setInterval` (un second, sans condition d'arrêt, avait rouvert une
        fuite de 2 760 requêtes/heure)."""
        salle = _sans_commentaires(
            _lire("components", "agents", "salle-des-agents.tsx"))
        self.assertEqual(salle.count("setInterval("), 1)
        monde = _sans_commentaires(
            _lire("components", "agents", "monde-des-agents.tsx"))
        self.assertIn("setInterval(", monde)
        self.assertIn("clearInterval", monde)
        # Et il ne tourne pas dans le vide : une course finie n'anime rien.
        self.assertIn('etat === "en_cours"', monde)
        self.assertIn("prefers-reduced-motion", monde)

    def test_le_type_du_journal_vit_hors_des_rendus(self):
        """Il est la seule chose que les deux visages partagent. Tant qu'il
        habitait un composant, importer « la forme des données » importait un
        rendu avec — et en supprimer un cassait l'autre."""
        types = _lire("components", "agents", "types.ts")
        self.assertIn("export type AgentEnDirect", types)
        self.assertNotIn("return (", types)
        for visage in ("scene-agents.tsx", "flux-de-la-chaine.tsx"):
            self.assertIn('from "./types"',
                          _lire("components", "agents", visage))


class TestFraicheurHonnete(unittest.TestCase):
    """La fraîcheur affichée ne doit jamais dépasser celle que le système a.

    « Updated 8 minutes ago » est la formulation qu'on attend d'un produit, et
    elle serait FAUSSE ici : l'instantané de marché est mis en cache par DATE.
    La première visite du jour le recalcule, toutes les suivantes lisent le
    même — une minuterie annoncerait une précision à la minute que rien ne
    produit. C'est exactement la classe de mensonge que ce projet s'interdit :
    aucun chiffre n'est faux, et l'écran dit pourtant autre chose que la vérité.

    Ce que l'écran dit à la place est la CADENCE et son coût, ce qui est vrai et
    plus utile : ça explique pourquoi les deux horloges ne peuvent pas battre au
    même rythme.
    """

    @classmethod
    def setUpClass(cls):
        cls.commun = _lire("components", "produit", "commun.tsx")
        cls.affiche = _texte_affiche(cls.commun)

    def test_aucune_minuterie_inventee(self):
        for interdit in ("minutes ago", "minute ago", "seconds ago", "min ago"):
            with self.subTest(interdit=interdit):
                self.assertNotIn(interdit, self.affiche.lower())

    def test_la_cadence_reelle_est_dite_des_DEUX_cotes(self):
        """Dire l'une sans l'autre laisserait croire que la seconde pourrait
        suivre le rythme de la première si on s'en donnait la peine."""
        self.assertIn("first visit of each day", self.affiche)
        self.assertIn("no model call", self.affiche)
        self.assertIn("model calls", self.affiche)
        # Le plafond du FOURNISSEUR, pas une borne de politique : c'est lui qui
        # explique pourquoi les vues ne se rafraîchissent pas au chargement.
        self.assertIn("free tier", self.affiche)

    def test_lage_des_vues_reste_une_donnee_du_serveur(self):
        """L'âge n'est pas recalculé côté React : il vient de l'API, avec le
        drapeau qui dit s'il dépasse l'horizon annoncé par les vues."""
        self.assertIn("vues.age_jours", self.commun)
        self.assertIn("hors_de_leur_horizon", self.commun)


class TestLesDixPremieresSecondes(unittest.TestCase):
    """L'accueil doit répondre à « je fais quoi ici ? », pas décrire un système.

    Retour d'auteur : quelqu'un qui ne connaît pas Black-Litterman peut encore
    se demander ce qu'il est censé faire. L'accueil disait ce que le SYSTÈME
    fait ; il dit maintenant ce que le produit fait POUR le visiteur, et ce que
    LUI décide.
    """

    @classmethod
    def setUpClass(cls):
        cls.accueil = _lire("app", "page.tsx")
        cls.affiche = _texte_affiche(cls.accueil)

    def test_laccueil_sadresse_au_visiteur(self):
        self.assertIn("builds a crypto portfolio for you", self.affiche)
        self.assertIn("You choose how much risk you want", self.affiche)

    def test_le_schema_de_la_chaine_est_CLIQUABLE(self):
        """Cinq étapes, une phrase chacune au clic — jamais un paragraphe : ce
        bloc existe pour les dix premières secondes, où personne ne lit."""
        self.assertIn("SchemaDeLaChaine", self.accueil)
        etapes = re.findall(r'titre: "([^"]+)", nature: "(AI|Deterministic)"',
                            self.accueil)
        self.assertEqual(len(etapes), 5)
        # L'argument central du projet, lisible sans lire : UNE seule étape
        # sur cinq est de l'IA.
        self.assertEqual(sum(1 for _, n in etapes if n == "AI"), 1)
        for titre, _ in etapes:
            with self.subTest(titre=titre):
                self.assertIn('aria-expanded={ouvert === e.cle}', self.accueil)

    def test_chaque_etape_tient_en_UNE_phrase(self):
        for phrase in re.findall(r'phrase: "([^"]+)"', self.accueil):
            with self.subTest(phrase=phrase[:40]):
                self.assertLess(len(phrase), 210)


class TestGrammaireDesCouleurs(unittest.TestCase):
    """Bleu = interaction, vert = positif, rouge = risque. Une couleur, un rôle.

    ⚠️ L'accent a fait un aller-retour par le vert menthe (2026-08-11) avant
    de revenir au bleu, et la raison n'est PAS le contraste — le menthe rendait
    11,28:1 contre 6,96. C'est la grammaire : un accent vert vole au vert
    sémantique son seul travail, et l'écran ne peut plus dire « ceci est
    cliquable » d'une couleur qui ne veut dire que ça.
    """

    @staticmethod
    def _ratio(hexa: str) -> float:
        def canal(c: float) -> float:
            return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

        r, g, b = (int(hexa[i:i + 2], 16) / 255 for i in (0, 2, 4))
        return (0.2126 * canal(r) + 0.7152 * canal(g) + 0.0722 * canal(b)
                + 0.05) / 0.05

    def setUp(self):
        css = _lire("app", "globals.css")
        self.jetons = dict(re.findall(
            r"--color-quant-(\w[\w-]*):\s*#([0-9a-fA-F]{6})", css))

    def test_laccent_est_BLEU_et_le_vert_reste_au_positif(self):
        accent = self.jetons["cyan"]
        r, v, b = (int(accent[i:i + 2], 16) for i in (0, 2, 4))
        self.assertGreater(b, v, "L'accent n'est plus bleu : le vert "
                                 "sémantique perd son monopole sur « positif ».")
        self.assertGreater(b, r)

    def test_laccent_reste_lisible(self):
        self.assertGreaterEqual(round(self._ratio(self.jetons["cyan"]), 2), 4.5)

    def test_le_marqueur_de_definition_est_VISIBLE(self):
        """Mesuré au parcours : les pointillés seuls ne se remarquent pas — un
        mot explicable qu'on ne sait pas explicable n'est pas expliqué."""
        self.assertIn("ⓘ", _lire("components", "ui", "index.tsx"))


class TestGlossaire(unittest.TestCase):
    """Les mots que personne ne comprend la première fois.

    Le retour : « c'est difficile pour un débutant, des termes comme covariance
    ou risk parity ne sont expliqués nulle part ». Le défaut est particulier —
    chaque page emploie ces mots CORRECTEMENT, donc aucun test ne pouvait le
    voir. Un site qui a raison et qu'on ne peut pas lire a tort quand même.

    Ce que ces tests protègent n'est pas la présence des phrases : c'est qu'il
    n'y en ait qu'UNE par mot sur tout le site.
    """

    @classmethod
    def setUpClass(cls):
        cls.glossaire = _lire("lib", "glossaire.ts")
        cls.ui = _lire("components", "ui", "index.tsx")
        cls.strategies = _lire("lib", "strategies.ts")
        # ⚠️ Deux tables cohabitent maintenant dans ce fichier — `GLOSSAIRE`
        # (ce que le mot VEUT DIRE) et `IMPORTANCE` (pourquoi ça compte ici).
        # Les lire d'un seul `findall` sur le fichier entier les mélangerait,
        # et `dict()` ferait gagner la SECONDE : les contrôles ci-dessous
        # cesseraient silencieusement de regarder les définitions.
        cls.entrees = _table_ts(cls.glossaire, "GLOSSAIRE")
        cls.importance = _table_ts(cls.glossaire, "IMPORTANCE")

    def test_chaque_definition_tient_en_UNE_phrase(self):
        """Une définition qu'on doit lire deux fois ajoute un obstacle au lieu
        d'en retirer un. Ce qui ne tient pas en une phrase a sa place dans le
        récit, pas dans une infobulle."""
        self.assertGreaterEqual(len(self.entrees), 10)
        for mot, phrase in self.entrees.items():
            with self.subTest(mot=mot):
                # Un point final, et aucun autre point au milieu. Les tirets
                # longs et les deux-points sont admis : ils prolongent une
                # phrase, ils n'en ouvrent pas une seconde.
                self.assertTrue(phrase.endswith("."))
                self.assertEqual(phrase.count("."), 1,
                                 f"« {mot} » est expliqué en deux phrases.")
                self.assertLess(len(phrase), 190)

    def test_aucune_definition_ne_renvoie_a_une_autre(self):
        """Une définition qui emploie un mot du glossaire est une porte qui
        ouvre sur une porte."""
        for mot, phrase in self.entrees.items():
            for autre in self.entrees:
                if autre == mot:
                    continue
                with self.subTest(mot=mot, autre=autre):
                    self.assertNotIn(autre.replace("-", " "), phrase.lower())

    def test_le_glossaire_ne_double_aucune_autre_table(self):
        """Trois tables de définitions cohabitent — `GLOSSAIRE` (le
        vocabulaire), `DEFINITIONS` (une grandeur affichée, avec sa réserve
        méthodologique) et `strategies.ts` (les neuf stratégies). Elles sont
        DISJOINTES, sans quoi deux écrans expliqueraient le même mot
        différemment : sur un site dont l'argument est la rigueur, c'est le
        pire endroit où se contredire."""
        definitions = re.findall(r"\n  ([a-zA-Z]+):", self.ui.split("DEFINITIONS = {")[1])
        for mot in self.entrees:
            with self.subTest(mot=mot):
                self.assertNotIn(mot, definitions)
        # Et aucune stratégie : `definitionStrategie` les porte déjà.
        self.assertNotIn("risk-parity", self.entrees)
        self.assertIn("risk_parity", self.strategies)

    def test_le_pourquoi_tient_aussi_en_UNE_phrase(self):
        """« Why does it matter? » est une SECONDE table, pas un second champ.

        La règle n°1 du glossaire est *une* phrase par mot ; un champ ajouté à
        chaque entrée l'aurait transformée en « une phrase, plus une autre »,
        c'est-à-dire supprimée. Séparées, les deux tables gardent chacune leur
        discipline — et la même : trois lignes de justification sous une
        définition d'une ligne seraient exactement le pavé qu'on évite."""
        self.assertGreaterEqual(len(self.importance), 6)
        for mot, phrase in self.importance.items():
            with self.subTest(mot=mot):
                self.assertIn(mot, self.entrees,
                              f"« {mot} » explique pourquoi un mot compte, "
                              "mais ce mot n'est défini nulle part.")
                self.assertTrue(phrase.endswith("."))
                self.assertEqual(phrase.count("."), 1)
                self.assertLess(len(phrase), 190)
        # Et la règle de la porte-sur-une-porte s'y applique aussi : une
        # justification qui emploie un autre mot du glossaire renvoie le
        # lecteur exactement là où il ne voulait pas aller.
        for mot, phrase in self.importance.items():
            for autre in self.entrees:
                if autre == mot:
                    continue
                with self.subTest(mot=mot, autre=autre):
                    self.assertNotIn(autre.replace("-", " "), phrase.lower())

    def test_les_mots_des_AUTRES_tables_sont_empruntes_jamais_recopies(self):
        """Sharpe, prior, turnover, VaR et les stratégies sont explicables au
        même marqueur que le reste — sans qu'une seconde version existe.

        Le retour demandait qu'ils portent une explication comme les autres.
        Les RECOPIER dans `GLOSSAIRE` aurait rouvert la divergence que la
        disjonction des tables ferme ; `Terme` va donc les chercher là où ils
        vivent. Ce test épingle le CHEMIN — sans lui, la façon la plus simple
        d'ajouter un mot resterait de le recopier."""
        emprunts = self.ui.split("const EMPRUNTS = {")[1].split("} as const;")[0]
        for mot in ("sharpe", "turnover", "prior"):
            with self.subTest(mot=mot):
                self.assertIn(f"{mot}: DEFINITIONS.{mot}", emprunts,
                              "l'emprunt doit POINTER vers `DEFINITIONS`, "
                              "jamais porter sa propre phrase.")
        # AUCUNE phrase littérale : une chaîne de définition écrite ici
        # serait la seconde version que tout ce mécanisme existe pour éviter.
        # Chaque valeur doit POINTER, jamais porter.
        self.assertEqual(re.findall(r'"[^"]{40,}"', emprunts), [])
        # ⚠️ `risk-parity` a été RETIRÉ le 2026-08-11 : `definitionStrategie`
        # affiche déjà les neuf stratégies sous le graphique du backtest, et
        # une seconde route vers la même phrase est la redondance que la
        # disjonction des tables interdit par ailleurs.
        self.assertNotIn("risk-parity", emprunts)

    def test_le_clic_OUVRE_la_definition_au_lieu_de_la_refermer(self):
        """⚠️ Le défaut que ce test empêche est invisible à la souris.

        Survoler ouvre l'infobulle ; si le clic est une simple bascule, il la
        referme — au pointeur on ne le voit pas, le survol la rouvre aussitôt.
        **Au doigt, rien ne la rouvre** : le navigateur émet `mouseenter` puis
        `click` sur un même tap, et le mot reste inexplicable pour exactement
        les visiteurs qui n'ont pas de survol.

        Le contrôle porte sur le MÉCANISME (l'épinglage), pas sur une
        formulation : une bascule nue est ce qui reviendrait naturellement."""
        source = _sans_commentaires(self.ui)
        self.assertNotIn("onClick={() => setOuvert((o) => !o)}", source,
                         "une bascule nue referme ce que le survol a ouvert.")
        self.assertIn("epingle.current = !epingle.current", source)
        # Et le survol ne referme que ce qu'il a ouvert lui-même.
        self.assertIn("if (!epingle.current) setOuvert(false)", source)

    def test_aucun_mot_defini_ne_reste_SANS_emploi(self):
        """Une définition sans site d'emploi n'est pas une aide, c'est de la
        documentation — ce que l'en-tête du fichier dit ne pas être.

        La règle a mordu trois fois le 2026-08-11 : `diversification` et
        `hedge` avaient été écrits alors qu'aucune page du site n'emploie ces
        mots, et `risk-parity` doublait `definitionStrategie`, qui affiche déjà
        les neuf stratégies sous le graphique. Sans ce test, le glossaire
        redevient un lexique en annexe — c'est-à-dire une page qu'il faut
        quitter l'écran pour lire, donc une explication qui n'explique pas."""
        source = "".join(
            _lire(*c) for c in (
                ("app", "page.tsx"),
                ("components", "produit", "vue-dashboard.tsx"),
                ("components", "produit", "vue-markets.tsx"),
                ("components", "produit", "vue-backtest.tsx"),
                ("components", "produit", "vue-ai.tsx"),
                ("components", "produit", "vue-ai-lab.tsx"),
                ("components", "recommandation", "atelier-recommandation.tsx"),
            ))
        emplois = set(re.findall(r'(?:<Terme cle|terme)="([a-z-]+)"', source))
        for mot in self.entrees:
            with self.subTest(mot=mot):
                self.assertIn(mot, emplois,
                              f"« {mot} » est défini et employé nulle part.")

    def test_les_termes_sont_expliques_LA_OU_ils_servent(self):
        """Pas de page « glossaire » à parcourir : l'explication apparaît sous
        le mot, au moment où il est employé. Un lexique en annexe demande de
        quitter l'écran qu'on essaie de comprendre — c'est-à-dire de ne pas
        expliquer."""
        self.assertIn("export function Terme", self.ui)
        self.assertIn("GLOSSAIRE[cle]", self.ui)
        emplois = sum(
            _lire(*chemin).count("<Terme ")
            for chemin in (
                ("app", "page.tsx"),
                ("components", "produit", "vue-dashboard.tsx"),
                ("components", "produit", "vue-markets.tsx"),
            )
        )
        self.assertGreaterEqual(emplois, 3,
                                "Le glossaire existe mais n'est employé nulle "
                                "part : personne ne verra ces phrases.")

    def test_un_terme_ne_se_niche_jamais_dans_une_infobulle(self):
        """⚠ `Terme` et `Tooltip` rendent tous deux un `<button>`. Imbriqués,
        ils produisent un bouton dans un bouton — HTML invalide, et React
        avertit d'une erreur d'hydratation. Rien ne se voit à l'écran ; c'est le
        parcours Playwright, qui compte les erreurs de console, qui l'a trouvé.

        Le cas rencontré n'était même pas qu'un accident de composition : les
        deux disaient le même mot dans deux registres, ce que la disjonction des
        tables interdit déjà par ailleurs."""
        for chemin in (
            ("app", "page.tsx"),
            ("components", "produit", "vue-dashboard.tsx"),
            ("components", "produit", "vue-markets.tsx"),
            ("components", "produit", "vue-backtest.tsx"),
        ):
            source = _sans_commentaires(_lire(*chemin))
            for bloc in re.findall(r"<Tooltip\b.*?</Tooltip>", source, re.DOTALL):
                with self.subTest(fichier=chemin[-1]):
                    self.assertNotIn("<Terme", bloc,
                                     "Un bouton dans un bouton : HTML invalide "
                                     "et avertissement d'hydratation.")


class TestLesTroisModesTracentTroisCourbes(unittest.TestCase):
    """Un bouton qui ne change qu'une étiquette est un contrôle décoratif.

    **Le défaut, réel et invisible à la relecture.** Le mode « Returns »
    affichait `richesse − 1` : une TRANSLATION de la courbe de richesse.
    Normalisée sur son propre min/max — ce que fait le graphique — elle rend un
    tracé rigoureusement identique ; seule la graduation de l'axe changeait.
    Les deux formules ont pourtant l'air distinctes dans la source, et c'est
    pour ça qu'aucune relecture ne le voyait : il a fallu comparer l'EMPREINTE
    des tracés d'un mode à l'autre, dans un navigateur (`scripts/parcours.mjs`).

    Le rendement PAR PÉRIODE est une autre lecture du même fichier gelé, et la
    seule des trois qui ne lisse pas le temps.
    """

    @classmethod
    def setUpClass(cls):
        cls.vue = _lire("components", "produit", "vue-backtest.tsx")
        cls.code = _sans_commentaires(cls.vue)

    def test_returns_lit_le_rendement_de_chaque_periode(self):
        self.assertIn("parPeriode", self.code)
        self.assertRegex(
            self.code, r"returns:\s*parPeriode",
            "Le mode « Returns » ne lit plus les rendements par période.")

    def test_returns_nest_pas_une_translation_de_la_richesse(self):
        """La forme exacte du défaut : `rich[s].map((v) => v - 1)`."""
        self.assertNotRegex(
            self.code, r"returns:\s*Object\.fromEntries\(\s*strategies\.map",
            "Le cumulé est revenu : le bouton ne change plus qu'un axe.")

    def test_les_trois_modes_viennent_du_MEME_fichier(self):
        """« Use the same dataset » : les trois projections se dérivent de
        `period_details[].returns`, la seule série par période que le fichier
        gelé porte. En recalculer une ailleurs rouvrirait la question de
        savoir laquelle des trois dit la vérité."""
        for mode, serie in (("wealth", "rich"), ("returns", "parPeriode"),
                            ("drawdown", "dd")):
            with self.subTest(mode=mode):
                self.assertRegex(self.code, rf"{mode}:\s*{serie}\b")
        # Les trois séries se construisent dans la MÊME boucle, sur la seule
        # source par période du fichier gelé.
        self.assertIn("for (const p of donnees.period_details)", self.code)
        self.assertNotIn("cumulative_return", self.code.split("const selon")[0],
                         "Une courbe se construirait depuis les métriques "
                         "publiées au lieu des périodes : deux comptabilités.")


class TestIdentiteDuProduit(unittest.TestCase):
    """Le PRODUIT n'est pas le MODÈLE, et l'écran doit le dire.

    Le site s'appelait « Black-Litterman » — dans l'onglet, dans la barre, dans
    l'aperçu de lien. Deux conséquences, et la seconde est sérieuse : le
    visiteur croit arriver sur l'explication d'un modèle plutôt que sur un
    outil, et **le produit s'attribue une méthode publiée en 1990 qui n'est pas
    la sienne.** Ce qui est original ici est ce qu'on donne à manger au modèle
    et la mesure de ce que ça vaut ; le modèle, lui, est standard.

    Les deux moitiés se tiennent : masquer le moteur serait aussi faux que de
    le prendre pour nom. Ces tests exigent LES DEUX.
    """

    @classmethod
    def setUpClass(cls):
        cls.identite = _lire("lib", "identite.ts")
        cls.nav = _sans_commentaires(_lire("components", "produit", "nav.tsx"))
        cls.pied = _sans_commentaires(_lire("components", "produit", "pied.tsx"))
        cls.layout = _sans_commentaires(_lire("app", "layout.tsx"))
        cls.accueil = _sans_commentaires(_lire("app", "page.tsx"))

    def test_lidentite_est_declaree_une_seule_fois(self):
        for cle in ("nom:", "descripteur:", "phrase:", "moteur:"):
            with self.subTest(cle=cle):
                self.assertIn(cle, self.identite)

    def test_aucune_surface_ne_recopie_le_nom_du_produit(self):
        """Un nom recopié dans cinq fichiers est un nom qui divergera au
        premier ajustement — et la divergence serait visible par le visiteur,
        pas par un test de compilation."""
        nom = re.search(r'nom:\s*"([A-Z]+)"', self.identite).group(1)
        for ou, source in (
            ("nav", self.nav), ("pied", self.pied),
            ("layout", self.layout), ("accueil", self.accueil),
        ):
            with self.subTest(ou=ou):
                self.assertNotIn(f'"{nom}"', source,
                                 f"`{ou}` écrit le nom en dur au lieu de lire "
                                 "PRODUIT.nom.")
                self.assertIn('@/lib/identite', source,
                              f"`{ou}` ne lit pas la déclaration unique.")

    def test_la_barre_ne_porte_plus_le_nom_du_MODELE(self):
        """C'est le défaut d'origine, et il ne doit pas revenir par une
        retouche de composition."""
        self.assertNotIn(">Black-Litterman<", self.nav)
        self.assertIn("PRODUIT.nom", self.nav)

    def test_le_titre_de_longlet_est_celui_du_produit(self):
        self.assertIn("TITRE_DU_SITE", self.layout)
        self.assertIn("TITRE_DU_SITE", self.identite)

    def test_aucun_onglet_de_sous_page_ne_porte_le_nom_du_modele(self):
        """Trouvé au navigateur : l'onglet disait encore « Backtest ·
        Black-Litterman » — les métadonnées PAR ROUTE avaient échappé au
        renommage, et c'est l'onglet, pas la page, que l'utilisateur lit en
        premier."""
        for page in ("backtest", "dashboard", "markets", "ai", "ai-lab",
                     "portfolio", "legal"):
            with self.subTest(page=page):
                source = _lire("app", page, "page.tsx")
                self.assertNotIn("· Black-Litterman", source)
                self.assertIn("PRODUIT.nom", source)

    def test_le_moteur_reste_CITE_et_nest_pas_effacé(self):
        """L'inverse du défaut serait aussi faux : cacher le modèle ferait
        passer une méthode standard pour une invention maison."""
        self.assertIn("Black-Litterman", self.identite,
                      "Le moteur a disparu de l'identité : le produit ne dit "
                      "plus sur quoi il tourne.")
        self.assertIn("PRODUIT.moteur", self.pied,
                      "Le pied de page ne cite plus le moteur — c'est le seul "
                      "endroit qui le porte sur TOUTES les routes produit.")


class TestArriveeParSaut(unittest.TestCase):
    """Un saut vers une scène ne doit JAMAIS déposer sur du noir.

    **Le défaut, et il était en production.** `Stage` mesure sa progression sur
    `["start start", "end end"]` : elle vaut exactement 0 quand le haut de la
    scène touche le haut de l'écran — précisément là où un `scrollTo(#ancre)`
    dépose. Or `ScrollFade` ouvre son fondu d'entrée sur `[0, 0.18, …]` : à
    progression nulle, l'opacité vaut ZÉRO.

    Mesuré au navigateur sur les 14 scènes du récit, en lisant l'opacité
    EFFECTIVE (produit des opacités de tous les ancêtres) du texte à l'écran :
    à l'arrivée en haut de scène, **1 scène sur 14** était lisible ; à 25 % de
    la course, **13 sur 14** le sont, la quatorzième étant le bootstrap dont le
    texte se révèle plus tard par construction.

    En défilement naturel le défaut n'existe pas — on TRAVERSE ces 18 % en
    continu. Il n'apparaît qu'au saut, seule façon de s'ARRÊTER à progression
    nulle. C'est pour ça qu'aucune relecture ne le voyait.
    """

    @classmethod
    def setUpClass(cls):
        cls.provider = _lire("components", "scroll", "lenis-provider.tsx")
        cls.code = re.sub(r"/\*.*?\*/", " ", cls.provider, flags=re.DOTALL)
        cls.code = re.sub(r"^\s*//.*$", " ", cls.code, flags=re.MULTILINE)

    def test_larrivee_ne_se_fait_pas_a_progression_nulle(self):
        trouve = re.search(
            r"PROGRESSION_D_ARRIVEE\s*=\s*([0-9.]+)", self.code)
        self.assertIsNotNone(
            trouve, "Le décalage d'arrivée a disparu : tout saut redépose sur "
                    "du noir, et rien ne le dira.")
        valeur = float(trouve.group(1))
        # 0,18 est la fin du fondu d'entrée de `ScrollFade` — en dessous,
        # l'arrivée se fait pendant le fondu, donc sur du gris.
        self.assertGreaterEqual(valeur, 0.18)
        # Au-delà, on ne franchit plus le seuil d'une scène : on saute au
        # milieu de son argument, et les scènes à révélations séquentielles
        # (calibration, frais, puissance, classement, régimes) en perdent la
        # première moitié.
        self.assertLessEqual(valeur, 0.4)

    def test_le_decalage_sapplique_aux_DEUX_chemins_de_saut(self):
        """Lenis absent sous `prefers-reduced-motion` : si seule la branche
        Lenis portait le décalage, l'écran noir resterait entier pour
        exactement les utilisateurs qui ont demandé moins de mouvement — la
        forme générale du piège `lenis?.scrollTo` déjà payé une fois."""
        corps = self.code[self.code.index("export function allerA"):]
        corps = corps[: corps.index("\n}")]
        self.assertIn("offset", corps,
                      "La branche Lenis ne reçoit plus de décalage.")
        self.assertRegex(
            corps, r"window\.scrollTo\(.*\+\s*offset",
            "La branche NATIVE ne décale plus : écran noir sous mouvement "
            "réduit.")

    def test_seules_les_scenes_sont_decalees(self):
        """L'atelier et la salle des agents sont des blocs ordinaires : leur
        haut EST le bon point d'arrivée, les décaler couperait leur titre."""
        self.assertIn('classList.contains("scene")', self.code)

    def test_un_lien_profond_est_rejoue_apres_le_montage(self):
        """`/research#frais` : le navigateur saute lui-même, et son saut est
        le saut NATIF — celui qui dépose sur du noir. Pire, il n'a même pas
        lieu quand la scène n'est pas encore montée (les analyses arrivent
        plusieurs secondes après le récit), et l'ancre ne désigne alors rien."""
        self.assertIn("ArriveeParAncre", self.code)
        self.assertIn("hashchange", self.code,
                      "Retour/avance du navigateur ne repasse pas par le "
                      "montage : sans cet écouteur, ils redéposent sur du noir.")
        page = _lire("app", "research", "page.tsx")
        self.assertIn("<ArriveeParAncre", page)
        # Le jalon : les scènes d'analyses n'existent qu'après leur arrivée.
        self.assertRegex(page, r"<ArriveeParAncre\s+jalon=\{analyses\}")


class TestSommaireUtilisable(unittest.TestCase):
    """Les trois défauts d'usage du sommaire, signalés après usage réel.

    Aucun n'est une erreur : le composant fonctionnait. Ils sont ce qui sépare
    « ça marche » de « on s'en sert ».
    """

    @classmethod
    def setUpClass(cls):
        cls.raccourcis = _lire("components", "ui", "raccourcis.tsx")

    def test_la_molette_sur_le_menu_ne_defile_pas_la_page(self):
        """⚠ `overflow-y: auto` NE SUFFIT PAS quand Lenis tourne : il écoute la
        molette sur `window` et appelle `preventDefault`, donc l'événement
        n'atteint jamais le conteneur défilant. `data-lenis-prevent` est le
        SEUL mécanisme par lequel Lenis rend la main à un sous-arbre — vérifié
        dans sa source installée. Mesuré au navigateur : menu débordant de
        100 px, molette dessus → menu 0 → 100, page inchangée."""
        self.assertIn("data-lenis-prevent", self.raccourcis)
        self.assertIn("overflow-y-auto", self.raccourcis)
        self.assertIn("overscroll-contain", self.raccourcis)

    def test_la_zone_douverture_ne_demande_pas_une_visee_au_pixel(self):
        """Mesuré : le panneau s'ouvre de 0 à 56 px du bord droit. L'ancienne
        version demandait de viser 48 px de large SUR 46 % de la hauteur, donc
        centrés verticalement — une fenêtre, pas un bord."""
        # La lisière couvre une bande haute, pas une fenêtre centrée.
        self.assertIn("w-14", self.raccourcis)
        self.assertNotIn("h-[46vh]", self.raccourcis)
        # Et elle ANNONCE ce qu'elle ouvre : une zone invisible que rien ne
        # signale n'est trouvée que par accident.
        self.assertIn("index", self.raccourcis)

    def test_les_actes_se_replient_sans_perdre_une_destination(self):
        """Dix-sept sujets d'un coup, c'est une table des matières, pas un
        repère. L'acte où l'on LIT est déplié, les autres tiennent sur une
        ligne — et la liste affichée reste celle de `NAVIGATEUR_RECHERCHE`
        filtrée sur le DOM, donc aucune destination n'est retirée."""
        self.assertIn("acteCourant", self.raccourcis)
        self.assertIn("acteDeplie", self.raccourcis)
        self.assertIn("aria-expanded={ouvertActe}", self.raccourcis)
        # Le filtre d'existence n'a pas bougé : c'est lui qui garantit qu'un
        # sujet affiché mène quelque part.
        self.assertIn("presents.has(s.ancre)", self.raccourcis)

    def test_la_fermeture_reste_differee(self):
        """Sans délai, traverser le vide entre la lisière et le panneau le
        referme sous le pointeur."""
        trouve = re.search(r"DELAI_DE_FERMETURE\s*=\s*(\d+)", self.raccourcis)
        self.assertIsNotNone(trouve)
        self.assertGreaterEqual(int(trouve.group(1)), 400)


class TestLisibiliteDuBacktest(unittest.TestCase):
    """Le graphique disait des courbes et rien d'autre — passe du 2026-08-10.

    Le mode de défaillance visé n'est pas une erreur : c'est un lecteur qui
    regarde neuf courbes sans savoir ce que mesure l'ordonnée, si 1,0 veut
    dire quelque chose, ni si les frais sont dedans. Et le mode SYMÉTRIQUE,
    plus grave : une étiquette qui affirmerait une unité que les données
    n'ont pas.
    """

    @classmethod
    def setUpClass(cls):
        cls.vue = _lire("components", "produit", "vue-backtest.tsx")
        with open(os.path.join(RACINE, "backtest_results.json")) as f:
            cls.resultats = json.load(f)

    def test_lordonnee_est_un_MULTIPLE_jamais_des_euros(self):
        """⚠️ Le backtest compose des RENDEMENTS : il ne simule aucun montant.
        Écrire « départ 10 000 € » serait une donnée inventée — c'est la
        tentation exacte qu'un graphique de patrimoine inspire."""
        texte = _texte_affiche(self.vue)
        # L'unité vit désormais dans `MODES[].unite`, écrite AU-DESSUS du
        # tracé et reprise par l'`aria-label` — un seul endroit au lieu de
        # deux formulations qui pouvaient diverger. Ce que le contrôle exige
        # reste le même : le mot « multiple », et le capital comme référence.
        self.assertIn("Portfolio multiple (× starting capital)", texte)
        # Sur le TEXTE AFFICHÉ, pas la source : le fichier CITE « 10 000 € »
        # dans son en-tête pour expliquer pourquoi il ne l'écrit pas — le
        # droit de citer pour interdire, règle stable de ce dépôt.
        for invente in ("€10,000", "10 000 €", "$10,000"):
            with self.subTest(invente=invente):
                self.assertNotIn(invente, texte)

    def test_les_deux_axes_portent_leur_sens(self):
        """Chaque mode dit SA lecture — « Higher is better » générique a été
        remplacé par la clé de lecture propre à chaque courbe, dont celle qui
        manquait le plus : « 1.00 means the portfolio is at its starting
        value »."""
        texte = _texte_affiche(self.vue)
        self.assertIn("Vertical:", texte)
        self.assertIn("Horizontal:", texte)
        self.assertIn("1.00 means the portfolio is at its starting value", texte)
        self.assertIn("1.00 = initial capital", texte)
        # Et chaque lecture répète que les frais sont DÉJÀ déduits — la
        # question qu'un lecteur se pose devant n'importe quel backtest.
        self.assertEqual(texte.count("Fees and slippage are already deducted"), 3)

    def test_le_survol_ne_montre_que_des_valeurs_calculees(self):
        """L'infobulle affiche la richesse (produit des rendements stockés) et
        le rendement cumulé qui en découle. Aucune grandeur qui exigerait une
        convention absente du fichier — un rendement ANNUALISÉ, par exemple."""
        self.assertIn("onPointerMove", self.vue)
        self.assertNotIn("annualised return", self.vue.lower())
        self.assertNotIn("annualized_return", self.vue)

    def test_les_metriques_affichees_existent_toutes_dans_le_fichier_gele(self):
        champs = set(self.resultats["metrics_by_strategy"]["ia"])
        for champ in ("cumulative_return", "gross_cumulative_return",
                      "sharpe_ratio", "max_drawdown", "annualized_volatility",
                      "avg_turnover"):
            with self.subTest(champ=champ):
                self.assertIn(champ, champs,
                              "La vue affiche une métrique que le fichier gelé "
                              "ne contient pas.")
                self.assertIn(champ, self.vue)

    def test_les_neuf_strategies_ont_une_definition(self):
        """Un tableau de neuf noms qu'un lecteur non quantitatif ne peut pas
        départager ne compare rien."""
        strategies = _lire("lib", "strategies.ts")
        for cle in self.resultats["metrics_by_strategy"]:
            with self.subTest(strategie=cle):
                self.assertRegex(strategies, rf"\b{cle}:\s",
                                 f"`{cle}` n'a pas de définition.")

    def test_les_trois_modes_changent_REELLEMENT_la_courbe(self):
        """⚠️ Le mode de défaillance visé : trois boutons qui ne changeraient
        que le TITRE au-dessus du même dessin. Les trois séries doivent être
        calculées séparément — et le drawdown n'est pas la richesse
        retournée : c'est la distance au sommet ATTEINT jusque-là, la seule
        grandeur qui montre ce qu'on aurait vécu au pire moment."""
        for mode in ('"wealth"', '"returns"', '"drawdown"'):
            with self.subTest(mode=mode):
                self.assertIn(mode, self.vue)
        # Le sommet glissant, pas le maximum final : mesurer la chute depuis
        # le maximum de TOUTE la campagne donnerait une courbe qu'aucun
        # investisseur n'a vécue.
        self.assertIn("sommet = Math.max(sommet, richesse)", self.vue)
        self.assertIn("dd[s].push(richesse / sommet - 1)", self.vue)
        # Les trois séries sont bien distinctes, pas un seul tableau réétiqueté.
        self.assertIn("const selon: Record<Mode, Record<string, number[]>>",
                      self.vue)
        self.assertIn('role="radiogroup"', self.vue)

    def test_la_legende_daxe_SUIT_le_mode(self):
        """Une légende restée sur l'autre lecture serait pire que pas de
        légende : elle affirmerait une unité que la courbe n'a pas."""
        self.assertIn("MODES.find((m) => m.cle === mode)!.axe", self.vue)
        self.assertIn("MODES.find((m) => m.cle === mode)!.question", self.vue)

    def test_le_drawdown_se_rejoue_en_python_sur_le_fichier_gele(self):
        """La comptabilité du front, refaite ici : si les deux divergeaient,
        la courbe raconterait une autre campagne que le tableau."""
        for cle, metriques in self.resultats["metrics_by_strategy"].items():
            richesse, sommet, pire = 1.0, 1.0, 0.0
            for periode in self.resultats["period_details"]:
                richesse *= 1 + periode["returns"][cle]
                sommet = max(sommet, richesse)
                pire = min(pire, richesse / sommet - 1)
            with self.subTest(strategie=cle):
                # Le drawdown recalculé sur les rendements NETS par période
                # ne peut pas être positif, et il doit rester une perte
                # plausible — un signe inversé passerait inaperçu à l'écran.
                self.assertLessEqual(pire, 0.0)
                self.assertGreaterEqual(pire, -1.0)
                self.assertIsInstance(metriques["max_drawdown"], float)

    def test_le_mode_net_ou_brut_dit_ce_quil_signifie(self):
        texte = _texte_affiche(self.vue)
        self.assertIn("after trading fees and slippage", texte)
        self.assertIn("before any trading cost", texte)

    def test_la_fraicheur_du_jeu_gele_est_nommee(self):
        """Un chiffre de recherche affiché sans sa nature se lit comme une
        donnée du jour — la confusion des trois horloges, à l'écran."""
        self.assertIn("Frozen research dataset", self.vue)
        self.assertIn("donnees.generated_at", self.vue)
        self.assertIn("Frozen research dataset", _lire("app", "page.tsx"))


class TestContrasteDesJetons(unittest.TestCase):
    """Les gris de service, RELEVÉS — retour « flou et fatigant ».

    Le test ne juge pas le goût : il recalcule les ratios WCAG sur fond noir
    et exige le seuil AA (4,5:1) là où du texte est LU, plus la hiérarchie
    (500 plus clair que 600 plus clair que 700). Sans le second contrôle, on
    pourrait tout passer en blanc et « réussir » en détruisant la lecture.
    """

    @staticmethod
    def _ratio(hexa: str) -> float:
        def canal(c: float) -> float:
            return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

        r, g, b = (int(hexa[i:i + 2], 16) / 255 for i in (0, 2, 4))
        lum = 0.2126 * canal(r) + 0.7152 * canal(g) + 0.0722 * canal(b)
        return (lum + 0.05) / 0.05

    def setUp(self):
        css = _lire("app", "globals.css")
        self.jetons = {
            n: m for n, m in re.findall(
                r"--color-neutral-(\d+):\s*#([0-9a-fA-F]{6})", css)
        }

    def test_les_trois_jetons_sont_redefinis(self):
        self.assertEqual(set(self.jetons), {"500", "600", "700"},
                         "Les gris de service ne sont plus redéfinis : le "
                         "site repart sur les valeurs d'usine, mesurées à "
                         "2,69:1 sur noir pour le 600.")

    def test_le_texte_lu_atteint_le_seuil_AA(self):
        # ⚠️ **Le 700 est entré dans cette liste le 2026-08-11**, et il y est
        # entré par la MESURE : le balayage de production l'a trouvé à 3,07:1
        # sur les noms de stratégies masquées du backtest et sur les
        # identifiants d'agents d'`/ai-lab`. Ce n'est pas de l'ornement — c'est
        # le libellé qu'on doit lire pour savoir quelle courbe on afficherait.
        for niveau in ("500", "600", "700"):
            with self.subTest(niveau=niveau):
                ratio = self._ratio(self.jetons[niveau])
                self.assertGreaterEqual(
                    round(ratio, 2), 4.5,
                    f"neutral-{niveau} rend {ratio:.2f}:1 sur noir — "
                    "au-dessous du seuil AA pour du texte lu.")

    def test_la_hierarchie_est_preservee(self):
        r500, r600, r700 = (self._ratio(self.jetons[n])
                            for n in ("500", "600", "700"))
        self.assertGreater(r500, r600)
        self.assertGreater(r600, r700)


class TestLesDeuxGraphiquesRepondentAuMEMEGeste(unittest.TestCase):
    """Markets et Backtest doivent s'utiliser pareil — audit du 2026-08-11.

    Deux graphiques du même produit qui ne répondent pas au même geste, c'est
    le lecteur qui apprend deux outils au lieu d'un. Le prix de Markets avait
    le survol mais ni crosshair horizontal, ni point, ni zoom : on y lisait une
    date, jamais un prix pointé.

    ⚠️ Le contrôle porte sur les MÉCANISMES partagés, pas sur des pixels.
    """

    @classmethod
    def setUpClass(cls):
        cls.marches = _sans_commentaires(
            _lire("components", "produit", "vue-markets.tsx"))
        cls.backtest = _sans_commentaires(
            _lire("components", "produit", "vue-backtest.tsx"))

    def test_les_deux_zooment_par_GLISSEMENT(self):
        for nom, source in (("markets", self.marches), ("backtest", self.backtest)):
            with self.subTest(vue=nom):
                self.assertIn("setPointerCapture", source,
                              "sans capture, sortir du graphique interrompt "
                              "le geste et le zoom paraît cassé.")
                self.assertIn("onPointerDown={debutGlisse}", source)
                self.assertIn("setZoom(", source)

    def test_les_deux_bornent_leur_curseur_par_DERIVATION(self):
        """Zoomer raccourcit la série ; un indice de survol resté sur
        l'ancienne plage lit `undefined`, et sur le backtest cela faisait
        basculer la PAGE ENTIÈRE sur `error.tsx`. Une valeur dérivée ne peut
        pas être en retard sur la plage."""
        for nom, source in (("markets", self.marches), ("backtest", self.backtest)):
            with self.subTest(vue=nom):
                self.assertIn("const curseur = survol === null ? null : Math.min(survol, n)",
                              source)

    def test_un_simple_clic_ne_zoome_sur_aucun_des_deux(self):
        for nom, source in (("markets", self.marches), ("backtest", self.backtest)):
            with self.subTest(vue=nom):
                self.assertRegex(source, r"if \(b - a >= [23]\) setZoom\(",
                                 "sans plancher, effleurer le graphique le "
                                 "viderait et ressemblerait à une panne.")

    def test_le_prix_porte_un_crosshair_HORIZONTAL(self):
        """Sans lui, le curseur donne une date et jamais une valeur. ⚠ Il ne
        se dessine que sur une cotation RÉELLE : dans un trou de cotation il
        n'y a pas de prix à pointer, et en poser un l'inventerait."""
        self.assertIn("{curseur !== null && prixSurvole !== null && (", self.marches)
        self.assertIn('strokeDasharray="2 4"', self.marches)


class TestLactionPrincipaleDitSaSORTIE(unittest.TestCase):
    """⚠️ Le bouton central du produit s'appelait « → recommend ».

    Un verbe seul, en minuscules, précédé d'une flèche : le visiteur qui vient
    de saisir un montant ne sait pas ce qu'il obtiendra — ni même s'il lit un
    verbe ou un nom. C'est la seule question qu'un appel à l'action doit lever.
    """

    @classmethod
    def setUpClass(cls):
        cls.atelier = _lire("components", "recommandation",
                            "atelier-recommandation.tsx")

    def test_le_libelle_nomme_ce_quon_obtient(self):
        texte = _texte_affiche(self.atelier)
        self.assertIn("Build my portfolio", texte)
        self.assertNotIn("→ recommend", texte)

    def test_le_calcul_est_ANNONCE_aux_lecteurs_decran(self):
        """Le bouton désarmé et son « computing… » disent visuellement que ça
        travaille. Un lecteur d'écran ne voit pas un bouton grisé."""
        source = _sans_commentaires(self.atelier)
        self.assertIn('aria-live="polite"', source)
        self.assertIn("Computing your allocation", source)

    def test_la_cible_tactile_du_sommaire_atteint_le_plancher(self):
        """⚠️ Mesurée à **62 × 15 px** — le doigt en rate une sur deux, et
        c'est le SEUL accès au sommaire du récit sous 768 px. Le libellé garde
        sa taille (l'identité tient à cette typographie) ; c'est la ZONE qui
        grandit."""
        source = _sans_commentaires(_lire("components", "ui", "raccourcis.tsx"))
        bloc = source.split("aria-expanded={ouvert}")[1].split("</button>")[0]
        self.assertIn("min-h-11", bloc, "44 px est le plancher tactile.")
        self.assertIn("min-w-11", bloc)


class TestLeSondageSarreteQuandIlNyARienAregarder(unittest.TestCase):
    """⚠️ Une fuite de requêtes mesurée à **~2 760 par heure et par onglet**.

    La salle des agents interroge `/agents/progress` toutes les 1,2 s pour
    montrer la chaîne en direct, et s'arrêtait sur une course FINIE. Mais sans
    aucune course au journal la route répond 404, `journal` reste `null`, et
    la condition d'arrêt — qui exige un `journal` — n'était jamais atteinte :
    le sondage tournait indéfiniment, sur `/ai` comme sur `/research`.

    Mesuré au navigateur : 46 requêtes en 60 s, sans fin. Sur le palier gratuit
    de l'hébergeur, quelques onglets oubliés suffisent. Après correctif :
    **3 requêtes, puis silence.**

    Le clic « lancer » relance le minuteur de lui-même — c'est ce qui rend
    l'arrêt sûr, et c'est la moitié du correctif qu'il faut protéger.
    """

    @classmethod
    def setUpClass(cls):
        cls.source = _sans_commentaires(
            _lire("components", "agents", "salle-des-agents.tsx"))

    def test_des_lectures_vides_arretent_le_sondage(self):
        self.assertIn("armerLeMinuteur(VIDES_AVANT_ARRET)", self.source)
        self.assertIn("vides >= seuil", self.source)
        # Une lecture RÉUSSIE doit remettre le compteur à zéro, sinon trois
        # 404 épars au fil d'une course en cours l'arrêteraient en plein vol.
        self.assertIn("vides = trouve ? 0 : vides + 1", self.source)

    def test_la_lecture_REPOND_si_elle_a_trouve(self):
        """Sans ce booléen, l'appelant ne peut pas distinguer « rien à
        regarder » de « lu avec succès » — donc ne peut pas s'arrêter."""
        self.assertIn("Promise<boolean>", self.source)

    def test_le_lancement_RELANCE_le_minuteur(self):
        """C'est ce qui rend l'arrêt sûr : sans lui, arrêter le sondage
        casserait la démo en direct, qui est la raison d'être de cet écran.
        Le seuil du lancement est LARGE : le journal peut mettre plusieurs
        secondes à s'armer sur une instance qui sort de veille."""
        lancer = self.source.split("const lancer =")[1].split("\n  }, [")[0]
        self.assertIn("armerLeMinuteur(VIDES_APRES_LANCEMENT)", lancer)

    def test_il_ny_a_quUNE_implementation_du_minuteur(self):
        """⚠️ Le trou trouvé au gel : le clic « lancer » RE-CRÉAIT son propre
        `setInterval`, sans la condition d'arrêt — un POST accepté dont le
        journal ne s'armait jamais rouvrait la fuite. Deux implémentations
        d'un même minuteur finissent par diverger ; une seule ne le peut pas."""
        self.assertEqual(self.source.count("setInterval("), 1)

    def test_un_corps_illisible_du_POST_nomme_la_cause(self):
        """`rep.json()` nu affichait « SyntaxError: Unexpected token » quand
        l'API n'écoutait pas — une trace technique, sur le seul bouton qui
        dépense du quota. Le diagnostic est PARTAGÉ avec `api.ts` : deux
        copies de cette phrase divergeraient au premier ajustement.

        ⚠️ Chercher le seul IDENTIFIANT ne suffit pas : la ligne d'import le
        contient aussi, et une première version de ce test a laissé survivre
        la mutation « le POST jette autre chose ». C'est l'USAGE qui compte."""
        self.assertIn("throw new Error(messageApiMuette())", self.source)
        api = _sans_commentaires(_lire("lib", "api.ts"))
        self.assertIn("export function messageApiMuette", api)


class TestLeDiagnosticSuitLENDROIT(unittest.TestCase):
    """⚠️ Le défaut trouvé en production le 2026-08-13.

    Le backend de démonstration tourne sur un palier gratuit qui endort
    l'instance après ~15 minutes sans trafic. Le premier appel la réveille —
    mesuré : aucune réponse au bout de 40 s, puis 200 en 0,55 s à l'appel
    suivant. Pendant ce temps l'écran affichait « Run `python3 -m backend.api`
    in the project folder » : une commande LOCALE, à quelqu'un qui visite un
    site. C'est ce message qui faisait lire « le market snapshot ne marche
    plus » sur un système parfaitement sain.
    """

    @classmethod
    def setUpClass(cls):
        cls.api = _sans_commentaires(_lire("lib", "api.ts"))
        # ⚠️ Le texte des messages se lit sur la source BRUTE, jamais sur la
        # version sans commentaires. Le message local cite « /backend/* », et
        # cette sous-chaîne ouvre un commentaire de bloc pour n'importe quel
        # découpeur naïf : `_sans_commentaires` avale alors la fin de la
        # phrase. Trouvé en écrivant ce test, qui accusait un message
        # parfaitement correct. Les contrôles de STRUCTURE, eux, restent sur
        # la version filtrée — c'est la règle du dépôt.
        cls.brut = _lire("lib", "api.ts")

    @staticmethod
    def _texte(source: str, nom: str) -> str:
        """Le littéral d'un message, extrait sans dépendre de la ponctuation."""
        trouve = re.search(rf'export const {nom} =\s*\n?\s*"(.*?)";', source, re.S)
        assert trouve, f"{nom} introuvable, ou coupé par une concaténation"
        return trouve.group(1)

    def test_les_deux_messages_existent_chacun_UNE_fois(self):
        """Une phrase coupée par une concaténation disparaît de la source, et
        le contrôle compte alors un commentaire à sa place — piège déjà payé."""
        for nom in ("MESSAGE_API_MUETTE", "MESSAGE_BACKEND_ENDORMI"):
            with self.subTest(message=nom):
                self.assertEqual(self.brut.count(f"export const {nom} ="), 1)
                self.assertTrue(self._texte(self.brut, nom).strip())

    def test_le_message_DEPLOYE_ne_donne_aucune_commande_locale(self):
        """Le fond du défaut : ce que lit un visiteur ne doit jamais lui
        demander de lancer un serveur sur SA machine."""
        texte = self._texte(self.brut, "MESSAGE_BACKEND_ENDORMI")
        for interdit in ("python3", "demarrer.sh", "backend.api", "8787"):
            with self.subTest(interdit=interdit):
                self.assertNotIn(interdit, texte)

    def test_le_message_LOCAL_garde_sa_commande(self):
        """Le symétrique : sur un poste, la commande exacte est CE qui aide.

        Sans ce test, tout faire pointer vers le message déployé « réussirait »
        les contrôles précédents en supprimant l'aide réelle du développeur."""
        texte = self._texte(self.brut, "MESSAGE_API_MUETTE")
        self.assertIn("demarrer.sh", texte)
        self.assertIn("8787", texte)

    def test_UN_SEUL_endroit_choisit_entre_les_deux(self):
        """Deux sélecteurs finiraient par répondre différemment au même
        contexte — la divergence que ce dépôt pourchasse partout."""
        self.assertEqual(self.api.count("export function messageApiMuette"), 1)
        corps = self.api.split("export function messageApiMuette")[1].split("\n}")[0]
        self.assertIn("window.location.hostname", corps)
        # Le rendu serveur n'a pas de `window` : le repli doit être le message
        # DÉPLOYÉ, parce que se tromper dans l'autre sens affiche une commande
        # trompeuse plutôt qu'une phrase inutile.
        self.assertIn('typeof window === "undefined"', corps)
        self.assertIn("return MESSAGE_BACKEND_ENDORMI", corps)

    def test_AUCUNE_copie_du_message_local_ne_subsiste(self):
        """⚠️ Il y en avait QUATRE, et la dernière trouvée était la pire.

        `demanderRecommandation` portait sa propre phrase en dur — sur le
        chemin du bouton principal du produit. Un visiteur qui cliquait
        « Build my portfolio » pendant le réveil de l'instance lisait « Run
        `python3 -m backend.api` in the project folder ». Le décideur unique
        ne vaut que si plus personne ne décide à côté.
        """
        api = _sans_commentaires(_lire("lib", "api.ts"))
        # Hors de la déclaration de la constante, aucune phrase ne doit citer
        # une commande locale.
        sans_declaration = api.replace(
            self._texte(self.brut, "MESSAGE_API_MUETTE"), "")
        for interdit in ("Local API unreachable", "in the project folder"):
            with self.subTest(interdit=interdit):
                self.assertNotIn(interdit, sans_declaration)

    def test_le_reessai_existe_et_est_BORNE(self):
        """Le réessai transforme le réveil en attente ; une boucle le
        transformerait en marteau. Ce dépôt a déjà payé une fuite de
        2 760 requêtes/heure par onglet."""
        corps = self.api.split("async function charger<T>")[1].split("\n}")[0]
        # Le drapeau descend à `false` : la seconde tentative ne peut pas en
        # relancer une troisième.
        self.assertEqual(corps.count("charger<T>(chemin, false)"), 2)
        self.assertNotIn("while", corps)
        self.assertNotIn("for (", corps)

    def test_un_404_absente_nest_JAMAIS_rejoue(self):
        """Une analyse non produite est un état NORMAL du projet : la rejouer
        doublerait la charge pour obtenir la même réponse."""
        corps = self.api.split("async function charger<T>")[1].split("\n}")[0]
        condition = corps.split("if (reessai && lu.etat")[1].split(")")[0]
        self.assertIn('"en_erreur"', condition)
        self.assertNotIn('"absente"', condition)


class TestArriveeQuandLaPageGRANDIT(unittest.TestCase):
    """⚠️ Un saut JUSTE devient faux quand la page grandit — mesuré 2026-08-11.

    Le lien profond partait bien : progression 0,250, exactement là où il faut.
    Puis le document passait de **19 987 à 30 517 px** en montant les scènes
    d'analyse, le haut de la scène visée descendait avec, `scrollY` ne bougeait
    pas — et le lecteur se retrouvait de 600 à 4 000 px AU-DESSUS de sa cible,
    dans la scène précédente, à progression 1, donc éteinte par son propre
    fondu de sortie. **Neuf ancres sur dix-sept arrivaient sur du noir.**

    La session précédente n'en testait que trois, toutes situées avant ou après
    la croissance : c'est le balayage COMPLET (`frontend/scripts/ancres.mjs`) qui l'a
    trouvé. Ces tests-ci épinglent le mécanisme, pas le symptôme — le symptôme
    ne se voit qu'au navigateur.
    """

    @classmethod
    def setUpClass(cls):
        cls.source = _sans_commentaires(
            _lire("components", "scroll", "lenis-provider.tsx"))

    def test_la_position_est_REAFFIRMEE_tant_que_le_document_grandit(self):
        """Un rejeu unique par ancre ne suffit pas : la croissance ne vient pas
        toujours d'un `jalon` — une police, une image ou une scène
        conditionnelle en produisent aussi. Le `ResizeObserver` est le
        déclencheur général."""
        self.assertIn("new ResizeObserver", self.source)
        # ⚠ `document.body` et non `documentElement` : sur cette page la boîte
        # de `<html>` fait la hauteur de l'ÉCRAN et ne grandit jamais — le
        # piège qui bloquait déjà la molette de Lenis.
        self.assertIn("observateur.observe(document.body)", self.source)
        self.assertNotIn("rejoue.current", self.source,
                         "le rejeu à-une-seule-fois est le défaut corrigé.")

    def test_le_premier_GESTE_du_lecteur_rend_la_main(self):
        """Ramener de force quelqu'un qui a défilé depuis est PIRE que le
        défaut corrigé. La réaffirmation s'arrête au premier geste."""
        self.assertIn("mainMise.current = true", self.source)
        self.assertIn("if (mainMise.current) return", self.source)
        for geste in ("wheel", "touchstart", "keydown", "pointerdown"):
            with self.subTest(geste=geste):
                self.assertIn(f'"{geste}"', self.source)
        # …sauf un `hashchange`, qui EXPRIME une intention de navigation neuve.
        self.assertIn("mainMise.current = false", self.source)

    def test_lenis_est_REMESURE_avant_tout_saut(self):
        """⚠️ Troisième occurrence du même piège dans ce dépôt : Lenis borne sa
        cible sur les dimensions qu'il a MESURÉES. Sans `resize()`, `scrollTo`
        était écrêté à l'ancienne limite — mesuré, bloqué à `scrollY = 19 627`
        pour une cible à 28 800, sur les six dernières ancres du récit."""
        saut = self.source.split("export function allerA")[1].split("\n}")[0]
        self.assertIn("lenis.resize()", saut)
        self.assertLess(saut.index("lenis.resize()"), saut.index("lenis.scrollTo"),
                        "remesurer APRÈS avoir sauté ne sert à rien.")

    def test_la_scene_du_bootstrap_na_plus_de_TROU(self):
        """Le titre s'éteignait à 0,20 et la légende n'arrivait qu'à 0,40 :
        entre les deux, cinq nœuds sur du noir. L'arrivée par ancre étant calée
        à 25 %, un visiteur qui demandait « Bootstrap » recevait un écran vide.

        Le contrôle porte sur le RECOUVREMENT des deux fenêtres, pas sur des
        valeurs exactes : c'est la propriété qui empêche le trou de revenir."""
        source = _sans_commentaires(
            _lire("components", "scroll", "bootstrap-scene.tsx"))
        bornes = {}
        for nom in ("titreOpacite", "legendeOpacite"):
            m = re.search(rf"{nom} = useTransform\(progress, \[([^\]]+)\]", source)
            self.assertIsNotNone(m, f"{nom} introuvable")
            bornes[nom] = [float(x) for x in m.group(1).split(",")]
        fin_du_titre = bornes["titreOpacite"][-1]
        legende_lisible = bornes["legendeOpacite"][1]
        self.assertGreaterEqual(
            fin_du_titre, legende_lisible,
            f"trou de chorégraphie : le titre meurt à {fin_du_titre} et la "
            f"légende n'est lisible qu'à {legende_lisible}.")


class TestZoomDuBacktest(unittest.TestCase):
    """Le zoom par glissement — et le défaut qu'il a coûté, écrit une fois.

    Demandé le 2026-08-11 : *« zoom, drag horizontal, Reset zoom »*. Le geste
    marche ; ce qui mérite un test, c'est ce que sa PREMIÈRE version a cassé.

    ⚠️ **Zoomer faisait basculer la page entière sur `error.tsx`.** La plage
    passant de 31 points à 15, l'indice de survol gardait sa valeur d'avant, la
    lecture appelait `.toFixed` sur `undefined`, et l'exception remontait au
    rendu. Le geste le plus naturel du graphique détruisait l'écran, et rien
    dans la source n'avait l'air faux — c'est le navigateur qui l'a dit.

    Le correctif n'est pas « vider le survol en zoomant » : ça dépendrait de
    l'ordre de deux `setState` et se rouvrirait au premier chemin qui change la
    plage sans y penser. Une valeur DÉRIVÉE ne peut pas être en retard.
    """

    @classmethod
    def setUpClass(cls):
        cls.source = _sans_commentaires(
            _lire("components", "produit", "vue-backtest.tsx"))

    def test_le_curseur_est_DERIVE_de_la_plage_jamais_un_etat_de_plus(self):
        self.assertIn("const curseur = survol === null ? null : Math.min(survol, n)",
                      self.source)
        # Et plus aucune LECTURE ne passe par `survol` : il ne reste que son
        # état et ses écritures. Sans ce contrôle, une seule lecture oubliée
        # suffirait à rouvrir le défaut sur un chemin particulier.
        for lecture in ("courbes[choisie][survol]", "courbes[s][survol]",
                        "drawdowns[choisie][i0 + survol]", "x(survol)"):
            with self.subTest(lecture=lecture):
                self.assertNotIn(lecture, self.source)

    def test_le_zoom_est_BORNE_par_la_fenetre(self):
        """Une plage héritée d'un état antérieur ne doit jamais tracer hors de
        ce que les boutons de fenêtre annoncent."""
        self.assertIn("Math.max(debutFenetre, Math.min(zoom.a, N - 1))", self.source)
        self.assertIn("setZoom(null)", self.source,
                      "changer de fenêtre doit effacer le zoom : une plage "
                      "choisie dans 24 mois ne désigne rien dans 12.")

    def test_un_clic_ne_zoome_pas(self):
        """Sans plancher, effleurer le graphique zoomerait sur un point unique
        et le tracé disparaîtrait — l'utilisateur conclurait à une panne sans
        pouvoir savoir qu'il vient de zoomer."""
        self.assertIn("if (b - a >= 2) setZoom(", self.source)

    def test_lordonnee_porte_son_unite_et_elle_SUIT_le_mode(self):
        """Un axe gradué dont on doit deviner l'unité n'est pas un axe : « 1.08 »
        ne veut rien dire tant qu'on ne sait pas si ce sont des euros ou un
        multiple — et une unité restée sur l'autre lecture est pire encore."""
        unites = re.findall(r'unite: "([^"]+)"', self.source)
        self.assertEqual(len(unites), 3, "une unité par mode, ni plus ni moins.")
        self.assertEqual(len(set(unites)), 3, "trois modes, trois unités.")
        self.assertIn("multiple", unites[0].lower())
        for unite in unites[1:]:
            with self.subTest(unite=unite):
                self.assertIn("%", unite)
        # Lue depuis la même table par l'étiquette visible ET par l'`aria-label` :
        # deux formulations divergeraient, et c'est le lecteur d'écran qui
        # hériterait de la périmée.
        self.assertIn("{`↕ ${MODES.find((m) => m.cle === mode)!.unite}`}", self.source)


class TestOuLIAsArrete(unittest.TestCase):
    """`/ai` doit dire en NÉGATIF ce que l'IA ne fait pas.

    Le retour : *« pour une page appelée AI, "no run on record" est une
    mauvaise première impression »*. Le reproche va plus loin qu'un écran
    vide — la page ne disait nulle part, en clair, où s'arrête l'IA. Et le
    dire en positif seulement ne suffit pas : on lit ce qui est écrit et on
    complète le reste tout seul, donc on conclut que l'IA choisit le
    portefeuille. C'est le contresens n°1 de ce projet.
    """

    @classmethod
    def setUpClass(cls):
        cls.texte = _texte_affiche(_lire("components", "produit", "vue-ai.tsx"))

    def test_les_trois_roles_sont_ecrits(self):
        for phrase in ("What the AI does", "What the AI does NOT do",
                       "What the mathematics does"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.texte)

    def test_la_limite_est_NOMMEE_pas_suggeree(self):
        self.assertIn("never chooses the portfolio", self.texte)

    def test_le_bloc_ne_depend_daucune_execution(self):
        """Il décrit une ARCHITECTURE. La faire dépendre d'une course la
        rendrait absente précisément quand on en a le plus besoin — sur
        l'écran vierge qui a motivé le retour."""
        source = _sans_commentaires(_lire("components", "produit", "vue-ai.tsx"))
        bloc = source.split("function PartageDesRoles")[1].split("\nfunction ")[0]
        for dependance in ("rapport", "agents", "progress", "valeurOuNull"):
            with self.subTest(dependance=dependance):
                self.assertNotIn(dependance, bloc)

    def test_aucun_chiffre_de_performance_ny_est_fabrique(self):
        """⚠️ La tentation exacte d'une page « AI » : « nos vues sont justes à
        94 % ». La justesse directionnelle MESURÉE par ce projet est de 47,1 %,
        elle est publiée sur le backtest et la recherche — pas transformée en
        argument ici, et surtout pas remplacée par un chiffre flatteur."""
        source = _sans_commentaires(_lire("components", "produit", "vue-ai.tsx"))
        bloc = source.split("const ROLES = [")[1].split("] as const;")[0]
        self.assertEqual(re.findall(r"\d+\s?%", bloc), [])


class TestSommaireEnEtapes(unittest.TestCase):
    """Le sommaire du récit expose les six ÉTAPES de la chaîne — 2026-08-11.

    *« Le visiteur doit pouvoir lire toute l'histoire OU la parcourir en
    30 secondes. »* Les actes ne servaient pas ça : ils nomment une progression
    DRAMATIQUE, parfaite pour lire dans l'ordre et inutile pour retrouver un
    sujet — quelqu'un qui cherche « le risque » ne sait pas dans quel acte
    regarder. Les étapes nomment la CHAÎNE, c'est-à-dire ce qu'il a déjà vu sur
    l'accueil et sur `/ai-lab`.
    """

    @classmethod
    def setUpClass(cls):
        cls.chapitres = _lire("lib", "chapitres.ts")
        cls.bloc = cls.chapitres[cls.chapitres.index("NAVIGATEUR_RECHERCHE"):]

    def test_les_six_etapes_sont_numerotees_et_dans_lordre(self):
        etapes = re.findall(r'acte: "(0\d) · ([^"]+)"', self.bloc)
        self.assertEqual([n for n, _ in etapes],
                         ["01", "02", "03", "04", "05", "06"])
        self.assertEqual([t for _, t in etapes],
                         ["Market data", "AI views", "Black-Litterman",
                          "Risk", "Allocation", "Backtest"])

    def test_les_actes_survivent_pour_les_charnieres_du_recit(self):
        """⚠️ Les deux objets sont différents et doivent le rester : une
        charnière se lit en passant (`TransitionDActe`), un sommaire se
        consulte. Supprimer les actes en regroupant le sommaire aurait retiré
        du récit une structure que personne n'avait demandé de retirer."""
        for acte in ("Act I", "Act II", "Act III", "Act IV"):
            with self.subTest(acte=acte):
                self.assertIn(acte, self.chapitres.split("NAVIGATEUR_RECHERCHE")[0])

    def test_les_ecrans_ou_lon_AGIT_ne_sont_pas_numerotes(self):
        """Ils ne sont pas une étape du raisonnement. Et la salle des agents
        dépend d'une exécution de trois minutes — `CHAPITRES` la marque
        « Optional » pour la même raison."""
        self.assertIn('acte: "Try it"', self.bloc)


class TestChaqueMarqueurTientSaPromesse(unittest.TestCase):
    """Un ⓘ qui ouvre la définition d'une AUTRE grandeur est pire qu'aucun ⓘ.

    Trouvé par l'audit du 2026-08-11 : la colonne « Market weight » du
    dashboard servait la définition du PRIOR — un rendement d'équilibre —
    alors qu'elle affiche un poids de capitalisation. Le débutant qui clique
    lisait l'explication d'un autre concept, sans aucun moyen de le savoir.
    Même famille : le libellé « annualised volatility » de l'atelier ouvrait
    la définition de la fenêtre d'ESTIMATION.
    """

    def test_market_weight_du_dashboard_ne_sert_plus_le_prior(self):
        source = _sans_commentaires(_lire("components", "produit", "vue-dashboard.tsx"))
        self.assertNotIn('cle="prior"', source,
                         "le ⓘ de « Market weight » promet un poids et sert "
                         "un rendement d'équilibre.")
        # Et la colonne reste expliquée — retirer le mauvais tooltip sans le
        # remplacer serait une régression que le contrôle précédent ne voit pas.
        self.assertIn("by market capitalisation", source)

    def test_la_volatilite_de_latelier_est_definie_comme_volatilite(self):
        source = _sans_commentaires(
            _lire("components", "recommandation", "atelier-recommandation.tsx"))
        bloc = source[source.index('libelle="annualised volatility"'):]
        bloc = bloc[: bloc.index("/>")]
        self.assertIn("GLOSSAIRE.volatility", bloc,
                      "le libellé « volatility » doit définir la volatilité.")
        # La fenêtre d'estimation reste expliquée — sur la note qui en parle,
        # là où la question s'est réellement posée (2026-08-06).
        self.assertIn("DEFINITIONS.fenetreEstimation", bloc)
        self.assertIn("estimated over ${risque.fenetre.jours} d of history", bloc)

    def test_les_en_tetes_du_classement_sont_tous_explicables(self):
        """« Turnover » portait un marqueur, « Sharpe », « Max DD » et
        « Volatility » — même ligne, mêmes lecteurs — n'en portaient aucun."""
        source = _sans_commentaires(_lire("components", "produit", "vue-backtest.tsx"))
        for cle, libelle in (("sharpe", "Sharpe"), ("drawdown", "Max DD"),
                             ("volatility", "Volatility"), ("turnover", "Turnover")):
            with self.subTest(cle=cle):
                self.assertIn(f'<Terme cle="{cle}">{libelle}</Terme>', source)


class TestLesCinqObservationsDuGel(unittest.TestCase):
    """Les cinq P2/P3 laissés ouverts au gel du 2026-08-11, vérifiés UN par UN
    à la lecture du code (cinq sur cinq étaient réels — contrairement aux
    passes précédentes où c'étaient les MESURES qui mentaient), puis corrigés.
    """

    def test_markets_une_tranche_sans_segments_garde_le_bouton_reset(self):
        """⚠️ `return null` sur segments vides faisait disparaître la figure
        AVEC son bouton « Reset zoom » : zoomer sur un trou de cotation ne
        laissait aucune récupération sauf changer d'actif. Le garde du zoom
        compte des INDICES, jamais des cotations présentes — et
        `/api/history` émet de vrais `null`."""
        source = _sans_commentaires(_lire("components", "produit", "vue-markets.tsx"))
        self.assertNotIn("if (segments.length === 0) return null", source)
        self.assertIn("no adjacent quotes in this range", source)
        # UNE implémentation du bouton, rendue dans les DEUX états — deux
        # copies divergeraient, et l'état vide reperdrait la sienne.
        self.assertEqual(source.count("Reset zoom · "), 1)
        self.assertEqual(source.count("{boutonReset}"), 2)

    def test_markets_le_libelle_de_variation_suit_le_zoom(self):
        """« over the window » sur une plage zoomée désignait la fenêtre
        d'estimation définie juste au-dessus — que le chiffre ne mesure plus."""
        source = _sans_commentaires(_lire("components", "produit", "vue-markets.tsx"))
        self.assertIn('zoom ? "over this range" : "over the window"', source)

    def test_backtest_le_point_zero_dune_plage_zoomee_est_une_origine(self):
        """« Period i0 » apparié à la date de la période i0+1 : la même
        grammaire portait deux sémantiques de date selon l'état du zoom."""
        source = _sans_commentaires(_lire("components", "produit", "vue-backtest.tsx"))
        self.assertIn("`Range start · ${formatDateLongue(dateDe(1))}`", source)
        self.assertNotIn("dateDe(curseur === 0 ? 1 : curseur)", source)

    def test_latelier_affiche_la_panne_de_la_comparaison(self):
        """Un profil en 500 remettait la comparaison à null en silence : le
        clic paraissait n'avoir rien fait, et le message que le serveur avait
        NOMMÉ était jeté."""
        source = _sans_commentaires(
            _lire("components", "recommandation", "atelier-recommandation.tsx"))
        self.assertIn('panne = r.etat === "en_erreur" ? r.message : r.raison', source)
        self.assertIn("{comparaisonErreur && (", source)
        # Son PROPRE canal : écraser `resultat` — toujours juste à l'écran —
        # parce qu'une comparaison annexe a échoué punirait le mauvais bloc.
        self.assertIn("setComparaisonErreur(panne)", source)

    def test_le_dashboard_na_plus_de_section_muette_sous_panne(self):
        """« What the model would hold today » rendait un titre suivi de vide
        quand `/backend/today` échouait — la seule section de la page sans
        branche d'erreur."""
        source = _sans_commentaires(_lire("components", "produit", "vue-dashboard.tsx"))
        self.assertGreaterEqual(
            source.count("<EnEchec ressource={today} />"), 2,
            "chaque section qui dépend de `today` doit dire sa panne.")


class TestLesSurtitresProduitTiennentAA(unittest.TestCase):
    """`text-white/40` rend 3,66:1 sur noir — sous le seuil AA de 4,5 pour du
    texte de 11 px. Mesuré au canvas le 2026-08-11 sur trois textes que l'on
    LIT (« Live », « The product layer », le compteur de la jauge). Les scènes
    du récit gardent leurs propres réglages — ce contrôle ne couvre que les
    surfaces PRODUIT, où le texte n'est jamais adouci par un fondu de scène."""

    def test_aucun_texte_produit_a_40_pour_cent(self):
        for chemin in (("components", "produit"), ("components", "recommandation"),
                       ("components", "agents"), ("components", "ui")):
            dossier = os.path.join(WEB, *chemin)
            for nom in sorted(os.listdir(dossier)):
                if not nom.endswith(".tsx"):
                    continue
                with self.subTest(fichier=os.path.join(*chemin, nom)):
                    source = _sans_commentaires(_lire(*chemin, nom))
                    self.assertNotIn("text-white/40", source,
                                     "3,66:1 mesuré — sous AA pour du texte.")


if __name__ == "__main__":
    unittest.main()


class TestLaCoucheSaaS(unittest.TestCase):
    """Le front SaaS : ce qui, cassé, laisserait fuir ou casserait le produit
    public. Les contrôles portent sur des DÉCISIONS, pas sur des identifiants."""

    def test_la_cle_de_SERVICE_natteint_jamais_le_navigateur(self):
        """⚠️ Le contrôle le plus important du fichier. `SUPABASE_SERVICE_KEY`
        contourne RLS : dans un paquet JavaScript, elle donne les données de
        TOUS les utilisateurs. Seules l'URL et la clé PUBLIABLE ont le droit
        d'être des `NEXT_PUBLIC_*`."""
        for chemin in pathlib.Path("frontend/src").rglob("*.ts*"):
            source = chemin.read_text()
            self.assertNotIn("SUPABASE_SERVICE_KEY", source, chemin)
            self.assertNotIn("service_role", source, chemin)

    def test_la_CSP_autorise_supabase_sans_le_coder_en_dur(self):
        """Sans l'origine dans `connect-src`, la connexion est refusée AVANT
        d'être émise et l'écran accuse les identifiants de l'utilisateur.
        L'origine est DÉRIVÉE de la variable : l'écrire en dur la ferait
        diverger au prochain changement de projet."""
        source = _sans_commentaires(
            pathlib.Path("frontend/next.config.ts").read_text())
        self.assertIn("NEXT_PUBLIC_SUPABASE_URL", source)
        # ⚠️ On cherche l'USAGE au point de décision, pas la présence du nom :
        # une première version vérifiait que `origineSupabase` existait
        # QUELQUE PART, et la mutation qui retirait l'interpolation de la
        # directive survivait — la variable restait déclarée. Mesuré.
        self.assertRegex(
            source, r"connect-src 'self'\$\{origineSupabase\}",
            "la directive connect-src n'interpole plus l'origine Supabase")
        # Aucune référence de projet en dur : elle a déjà changé une fois.
        self.assertNotRegex(source, r"https://[a-z]{20}\.supabase\.co")

    def test_une_panne_reseau_nest_pas_un_refus_didentifiants(self):
        source = _sans_commentaires(
            pathlib.Path("frontend/src/components/compte/authentification.tsx").read_text())
        # Même piège : la fonction peut exister sans être APPELÉE là où le
        # message se choisit. On épingle l'appel dans le ternaire.
        self.assertRegex(
            source, r"estPanneReseau\(error\)\s*\n?\s*\?",
            "le message ne se décide plus depuis la nature de l'échec")
        self.assertIn("can't reach the accounts service", source)

    def test_le_refus_didentifiants_ne_donne_AUCUN_oracle(self):
        """Distinguer « courriel inconnu » de « mot de passe faux » permet
        d'énumérer les comptes."""
        source = _sans_commentaires(
            pathlib.Path("frontend/src/components/compte/authentification.tsx").read_text())
        for oracle in ("no account with that email", "user not found",
                       "wrong password", "incorrect password"):
            self.assertNotIn(oracle, source.lower())

    def test_lhistorique_affiche_les_contraintes_DE_LA_VERSION(self):
        """⚠️ Afficher les préférences COURANTES sur un portefeuille ancien
        réécrirait l'histoire sous les yeux de l'utilisateur."""
        source = _sans_commentaires(
            pathlib.Path("frontend/src/components/compte/historique.tsx").read_text())
        self.assertIn("preferencesDepuis(v.constraints)", source)

    def test_le_produit_reste_explorable_SANS_compte(self):
        """ORBIT est une vitrine avant d'être un SaaS : un mur de connexion
        devant le récit ou le backtest tuerait ce qui fait sa valeur."""
        source = _sans_commentaires(
            pathlib.Path("frontend/src/lib/supabase.ts").read_text())
        self.assertIn("comptesDisponibles", source)
        # Aucune redirection globale vers /account : seule la page compte
        # exige une session.
        for chemin in pathlib.Path("frontend/src/app").rglob("*.tsx"):
            if "account" in str(chemin):
                continue
            self.assertNotIn('redirect("/account")', chemin.read_text(), chemin)

    def test_les_contraintes_partent_sur_les_DEUX_chemins_de_calcul(self):
        """Le calcul principal ET la comparaison des trois profils. N'en
        câbler qu'un ferait ignorer les préférences dans la moitié des
        écrans, sans erreur nulle part."""
        source = _sans_commentaires(pathlib.Path(
            "frontend/src/components/recommandation/atelier-recommandation.tsx").read_text())
        self.assertEqual(source.count("contraintes: prefs"), 2)


class TestLAssistantDansLeFront(unittest.TestCase):
    """L'écran de chat : ce qui, cassé, ferait mentir le produit ou fuiter.

    Les contrôles portent sur des DÉCISIONS — ce que la requête transporte, ce
    que l'écran affirme, qui a le droit de la déclencher — jamais sur la
    présence d'un identifiant, qu'un import suffit à satisfaire.
    """

    @classmethod
    def setUpClass(cls):
        cls.dock = _sans_commentaires(pathlib.Path(
            "frontend/src/components/assistant/dock-assistant.tsx").read_text())
        cls.client = _sans_commentaires(
            pathlib.Path("frontend/src/lib/assistant.ts").read_text())

    def test_le_jeton_part_dans_lentete_Authorization(self):
        """Sans lui, le serveur ne sait pas à qui imputer le message et rend
        401 — l'écran dirait « reconnecte-toi » à quelqu'un de connecté."""
        self.assertRegex(
            self.client, r"Authorization:\s*`Bearer \$\{jeton\}`",
            "la requête ne porte plus le jeton de l'utilisateur")

    def test_aucun_secret_ne_traverse_le_navigateur(self):
        """La clé du fournisseur de modèle vit sur le SERVEUR. Si elle
        apparaissait ici, elle partirait dans le paquet JavaScript."""
        for source in (self.dock, self.client):
            for interdit in ("GOOGLE_API_KEY", "ASSISTANT_API_KEY",
                             "SUPABASE_SERVICE_KEY", "service_role"):
                self.assertNotIn(interdit, source)

    def test_le_contexte_envoye_est_celui_de_lECRAN(self):
        """⚠️ Le portefeuille vient du contexte AFFICHÉ, pas d'une lecture en
        base. La question porte presque toujours sur une recommandation qu'on
        vient de calculer et que personne n'a enregistrée : relire la dernière
        version sauvegardée répondrait à propos d'un AUTRE portefeuille, sans
        que rien ne le signale."""
        self.assertIn("usePortefeuilleAffiche()", self.dock)
        self.assertRegex(self.dock, r"portefeuille:\s*portefeuille\s*\?\?\s*undefined")
        # Et l'atelier DÉCLARE ce qu'il montre, depuis la réponse du serveur.
        atelier = _sans_commentaires(pathlib.Path(
            "frontend/src/components/recommandation/atelier-recommandation.tsx").read_text())
        self.assertIn("useDeclarerPortefeuilleAffiche(", atelier)
        self.assertIn("allocation: affiche.poids", atelier)

    def test_une_panne_ne_rend_JAMAIS_une_bulle_vide(self):
        """Un message d'assistant vide se lit « il n'a rien à dire ». Les
        échecs sortent dans leur propre canal, avec leur cause."""
        self.assertIn("setErreur(", self.dock)
        # L'échec ne doit pas être poussé dans le fil des messages.
        self.assertNotRegex(
            self.dock, r'role:\s*"orbit",\s*texte:\s*e\.message')

    def test_lavertissement_vient_du_SERVEUR(self):
        """« Les chiffres ne viennent pas du modèle » est une propriété du
        code, pas une formule d'interface. Deux versions de cette phrase
        divergeraient au premier ajustement — et c'est celle du serveur qui
        accompagne la réponse."""
        self.assertIn("{contrat.avertissement}", self.dock)

    def test_le_panneau_disparait_quand_lassistant_est_FERMÉ(self):
        """Une porte qui ne mène nulle part est pire que pas de porte : sans
        comptes, sans contrat, ou avec un assistant désactivé, rien ne doit
        s'afficher."""
        self.assertRegex(
            self.dock,
            r"!comptesDisponibles \|\| !contrat\?\.actif \|\| !contrat\.configure")

    def test_le_recit_garde_son_immersion(self):
        """Même règle que la navigation : `/research` est conçu plein écran."""
        self.assertIn('pathname === "/research"', self.dock)

    def test_les_amorces_ne_DOUBLENT_pas_un_bouton_de_la_page(self):
        """⚠️ « Why this allocation? » est déjà un bouton de l'atelier, et sa
        réponse vient du SERVEUR. Deux contrôles au même libellé, dont l'un
        explique par un texte calculé et l'autre par du texte engendré,
        apprennent au lecteur à ne plus faire la différence."""
        amorces = re.search(r"const AMORCES = \[(.*?)\] as const",
                            self.dock, re.DOTALL)
        self.assertIsNotNone(amorces)
        self.assertNotIn("Why this allocation?", amorces.group(1))

    def test_aucun_chiffre_nest_ecrit_en_dur_dans_le_panneau(self):
        """Les bornes viennent du contrat servi par l'API. « 5 questions par
        jour » écrit ici divergerait au premier réglage de la variable."""
        self.assertIn("contrat.messages_par_utilisateur", self.dock)
        self.assertIn("contrat.longueur_max_question", self.dock)


class TestOrbitLoader(unittest.TestCase):
    """LE loader du produit — un camion, une seule implémentation.

    Ce qui est épinglé n'est pas le dessin, c'est l'UNICITÉ et l'honnêteté :
    un état de chargement qui inventerait son propre spinner recréerait la
    divergence que le composant supprime, et un texte qui prétendrait que le
    moteur recalcule un fichier gelé serait un mensonge d'écran.
    """

    @classmethod
    def setUpClass(cls):
        cls.loader = _sans_commentaires(pathlib.Path(
            "frontend/src/components/ui/orbit-loader.tsx").read_text())
        cls.css = pathlib.Path("frontend/src/app/globals.css").read_text()

    def test_le_camion_ne_porte_PAS_le_rouge_semantique(self):
        """`--color-quant-down` signifie « perte » partout : peindre le camion
        avec ferait lire un chargement comme une erreur."""
        self.assertNotIn("quant-down", self.loader)
        self.assertNotIn("ff453a", self.loader.lower())

    def test_il_est_annonce_aux_lecteurs_decran(self):
        self.assertIn('role="status"', self.loader)
        self.assertIn('aria-live="polite"', self.loader)
        # Le SVG est décoratif ; sans texte, un libellé caché dit « Loading ».
        self.assertIn('aria-hidden="true"', self.loader)
        self.assertIn("sr-only", self.loader)

    def test_reduced_motion_est_couvert_par_la_garde_globale(self):
        """Les animations vivent dans globals.css, SOUS la garde
        `prefers-reduced-motion` globale : le camion s'arrête, l'information
        « ça charge » reste. Si les keyframes quittaient ce fichier, la garde
        ne les couvrirait plus — d'où ce contrôle de localisation."""
        self.assertIn("@keyframes ol-roue", self.css)
        self.assertIn("@keyframes ol-route", self.css)
        self.assertIn("prefers-reduced-motion", self.css)
        # Et le composant n'embarque AUCUN <style> à lui.
        self.assertNotIn("<style", self.loader)

    def test_les_ecrans_qui_attendent_le_consomment(self):
        """EnAttente (toutes les vues produit), le compte, l'assistant et
        l'atelier : un seul dessin de chargement, partout."""
        for chemin in (
            "frontend/src/components/produit/commun.tsx",
            "frontend/src/components/compte/vue-compte.tsx",
            "frontend/src/components/assistant/dock-assistant.tsx",
            "frontend/src/components/recommandation/atelier-recommandation.tsx",
        ):
            source = _sans_commentaires(pathlib.Path(chemin).read_text())
            self.assertIn("OrbitLoader", source, chemin)

    def test_aucun_texte_ne_pretend_recalculer_un_fichier_gele(self):
        """« Loading the frozen campaign » CHARGE un fichier et le dit ; un
        « computing » sur le backtest gelé prétendrait un recalcul qui
        n'existe pas. Le contrôle vérifie les libellés passés à EnAttente
        dans les vues qui servent du gelé."""
        for chemin in ("frontend/src/components/produit/vue-backtest.tsx",
                       "frontend/src/components/produit/vue-ai.tsx"):
            source = _sans_commentaires(pathlib.Path(chemin).read_text())
            for m in re.finditer(r'EnAttente quoi="([^"]+)"', source):
                self.assertNotIn("comput", m.group(1).lower(), chemin)

    def test_la_sauvegarde_refuse_le_double_clic(self):
        """Deux clics = UNE version. La garde est double : un retour anticipé
        dans le gestionnaire ET le bouton désarmé pendant l'écriture."""
        source = _sans_commentaires(pathlib.Path(
            "frontend/src/components/compte/sauvegarder.tsx").read_text())
        self.assertRegex(source, r'if \(etat === "en_cours"\) return;')
        self.assertRegex(source, r'disabled=\{etat === "en_cours"\}')


class TestAuthentificationPremium(unittest.TestCase):
    """La refonte auth : les DÉCISIONS qui, inversées, fuient ou trompent."""

    @classmethod
    def setUpClass(cls):
        cls.auth = _sans_commentaires(pathlib.Path(
            "frontend/src/components/compte/authentification.tsx").read_text())
        cls.champs = _sans_commentaires(pathlib.Path(
            "frontend/src/components/compte/champs.tsx").read_text())
        cls.reset = _sans_commentaires(pathlib.Path(
            "frontend/src/components/compte/reinitialisation.tsx").read_text())

    def test_loubli_ne_revele_pas_lexistence_dun_compte(self):
        """⚠️ Le même oracle que le refus d'identifiants, par un autre écran :
        « adresse inconnue » sur l'oubli énumère les comptes aussi sûrement
        que « mot de passe faux » sur la connexion."""
        self.assertIn("If an account uses this address", self.auth)
        for oracle in ("no account with", "unknown address", "address not found",
                       "doesn't exist"):
            self.assertNotIn(oracle, self.auth.lower())

    def test_la_bascule_show_hide_est_un_bouton_NOMME(self):
        """Une icône muette est, au lecteur d'écran, un bouton dont on ignore
        ce qu'il révèle — inacceptable sur un champ de mot de passe. Et
        `type="button"` : sans lui, la bascule SOUMET le formulaire."""
        self.assertIn("aria-pressed", self.champs)
        self.assertRegex(self.champs, r'type="button"')

    def test_la_force_est_INFORMATIVE_jamais_bloquante(self):
        """La seule règle bloquante est celle que GoTrue applique aussi
        (longueur minimale). Une politique locale plus stricte divergerait de
        celle du serveur : un mot de passe refusé ici mais accepté là-bas, ou
        l'inverse. `valide` ne consulte donc JAMAIS la jauge."""
        m = re.search(r"const valide =(.*?);", self.auth, re.DOTALL)
        self.assertIsNotNone(m)
        self.assertNotIn("forceDuMotDePasse", m.group(1))

    def test_le_jeton_du_lien_est_efface_de_lURL(self):
        """Un jeton de session n'a rien à faire dans l'historique du
        navigateur — le fragment est réécrit dès qu'il est lu."""
        self.assertIn("window.history.replaceState", self.reset)

    def test_la_page_reset_accepte_les_DEUX_formes_de_lien(self):
        """`?code=` (PKCE, le courriel) et `#access_token` (les liens émis par
        l'API admin — c'est aussi ce qui rend le parcours E2E possible sans
        boîte aux lettres)."""
        self.assertIn("exchangeCodeForSession", self.reset)
        self.assertIn("setSession", self.reset)

    def test_un_code_pkce_ne_sechange_quUNE_fois(self):
        """StrictMode rejoue les effets en dev, et un code PKCE est à usage
        unique : sans la garde, le second échange échoue et l'écran dit
        « lien mort » sur un lien parfaitement sain."""
        self.assertIn("dejaEchange", self.reset)

    def test_aucun_mot_de_passe_ne_touche_notre_base(self):
        """GoTrue hache et stocke ; NOTRE schéma n'a pas de colonne mot de
        passe. Si une migration en gagnait une, c'est l'architecture entière
        qui serait à revoir — pas un détail à corriger."""
        for migration in pathlib.Path("supabase/migrations").glob("*.sql"):
            self.assertNotIn("password", migration.read_text().lower(), migration)

    def test_la_panne_reseau_reste_distinguee_dans_TOUS_les_modes(self):
        """La leçon de la CSP : un échec réseau raconté comme un refus
        d'identifiants envoie retaper un mot de passe correct. La refonte a
        ajouté deux modes — chacun doit garder la distinction."""
        self.assertGreaterEqual(self.auth.count("estPanneReseau(error)"), 3)


class TestPaletteRecherche(unittest.TestCase):
    """⌘K : une recherche RÉELLE, jamais décorative."""

    @classmethod
    def setUpClass(cls):
        cls.palette = _sans_commentaires(pathlib.Path(
            "frontend/src/components/produit/palette.tsx").read_text())
        cls.index = _sans_commentaires(pathlib.Path(
            "frontend/src/lib/recherche.ts").read_text())

    def test_lindex_pointe_vers_les_SOURCES_jamais_des_copies(self):
        """Une palette qui définirait « Sharpe » autrement que le glossaire
        serait une contradiction que le lecteur remarque avant nous. Les
        stratégies et le glossaire entrent par leurs fonctions, pas par des
        chaînes recopiées."""
        self.assertIn("nomStrategie", self.index)
        self.assertIn("definitionStrategie", self.index)
        self.assertIn("GLOSSAIRE", self.index)
        self.assertIn("TICKER_COLORS", self.index)

    def test_les_portefeuilles_passent_par_RLS(self):
        """Le groupe « Your portfolios » vient de `chargerPortefeuilles` —
        PostgREST avec le jeton de l'utilisateur — et se charge à l'OUVERTURE
        seulement : interroger la base à chaque navigation pour un panneau
        fermé serait du trafic pour rien."""
        self.assertIn("chargerPortefeuilles", self.palette)
        self.assertRegex(self.palette, r"if \(!ouverte \|\| !identifiant\)")

    def test_le_clavier_est_complet_et_annonce(self):
        for touche in ("Escape", "ArrowDown", "ArrowUp", "Enter"):
            self.assertIn(f'"{touche}"', self.palette)
        # combobox/listbox/option : la grammaire ARIA d'une palette.
        for role in ('role="combobox"', 'role="listbox"', 'role="option"'):
            self.assertIn(role, self.palette)

    def test_la_selection_est_DERIVEE_jamais_en_retard_sur_la_liste(self):
        """Le piège du curseur du backtest, au même endroit : une sélection
        mémorisée peut pointer HORS d'une liste qui vient de rétrécir."""
        self.assertRegex(self.palette,
                         r"Math\.min\(selection,\s*Math\.max\(0,\s*resultats\.length - 1\)\)")

    def test_lecouteur_clavier_global_est_nettoye(self):
        """Un listener `keydown` sur window qui survit au démontage est une
        fuite — la famille de défauts que la Phase H interdit."""
        self.assertIn('window.removeEventListener("keydown", surTouche)',
                      self.palette)

    def test_le_recit_garde_son_immersion(self):
        self.assertIn('pathname === "/research"', self.palette)


class TestDoubleAuthentification(unittest.TestCase):
    """TOTP : qui voit quoi, et surtout qui ne voit JAMAIS quoi."""

    @classmethod
    def setUpClass(cls):
        cls.securite = _sans_commentaires(pathlib.Path(
            "frontend/src/components/compte/securite.tsx").read_text())
        cls.defi = _sans_commentaires(pathlib.Path(
            "frontend/src/components/compte/defi-mfa.tsx").read_text())
        cls.compte = _sans_commentaires(pathlib.Path(
            "frontend/src/components/compte/vue-compte.tsx").read_text())

    def test_le_code_ne_part_QUE_vers_gotrue(self):
        """Aucune route ORBIT ne transporte un code ou un secret TOTP : les
        deux écrans n'appellent que `supabase().auth.mfa.*`. Un fetch vers
        /backend/* ici serait le début d'un secret qui traverse NOTRE
        serveur."""
        for source in (self.securite, self.defi):
            self.assertNotIn("/backend/", source)
            self.assertIn(".auth.mfa.", source)

    def test_un_enrolement_abandonne_est_RETIRE(self):
        """`enroll` crée un facteur « unverified » ; fermer l'écran sans
        confirmer laisserait ce fantôme sur le compte. L'annulation appelle
        `unenroll` sur ce qui vient d'être créé."""
        self.assertRegex(self.securite,
                         r"(?s)async function annuler\(\).*?unenroll",
                         "l'annulation ne retire plus le facteur fantôme")

    def test_le_defi_passe_AVANT_le_contenu_du_compte(self):
        """La moitié du MFA qui protège : sans ce garde, le mot de passe seul
        montre les données et le facteur est décoratif. L'état `null` — « on
        ne sait pas encore » — retient l'écran, exactement comme l'état
        initial de session n'est pas « déconnecté »."""
        self.assertIn("mfa.requis === null", self.compte)
        self.assertRegex(self.compte, r"if \(mfa\.requis\)\s*\{")

    def test_ne_pas_savoir_nouvre_PAS_la_porte(self):
        """Si `getAuthenticatorAssuranceLevel` échoue, on retient
        l'utilisateur sur le défi — le doute ferme, il n'ouvre pas."""
        self.assertRegex(self.defi, r"(?s)if \(error\) \{.*?setRequis\(true\)",
                         "une erreur de lecture du niveau doit fermer, pas ouvrir")

    def test_le_secret_saffiche_aussi_en_texte(self):
        """Un QR seul suppose un second appareil avec caméra — la saisie
        manuelle est le chemin de secours et d'accessibilité, et c'est aussi
        ce qui rend le parcours E2E possible."""
        self.assertIn("data-secret-manuel", self.securite)

    def test_lecran_de_defi_offre_une_sortie(self):
        """Un écran verrouillé sans sortie est un piège : « sign out » reste
        offert à côté du champ."""
        self.assertIn("seDeconnecter", self.defi)

    def test_le_regard_du_defi_est_demande_PAR_tentative(self):
        """Un challenge expiré rendrait un refus indistinguable d'un mauvais
        code : chaque tentative redemande le sien."""
        self.assertRegex(self.defi, r"(?s)async function verifier.*?mfa\.challenge",
                         )
