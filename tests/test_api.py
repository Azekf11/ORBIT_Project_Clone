"""Les routes de l'API locale.

L'API est le seul point par lequel le site Next.js voit les résultats. Une
route mal orthographiée ne casse rien au démarrage : elle retombe
silencieusement dans le filet `/api/{reste}`, et l'interface affiche un état
vide sans qu'on comprenne pourquoi. C'est exactement le genre
de panne qu'un test attrape en une seconde.

**Depuis la bascule vers FastAPI (2026-08-06), le transport est `TestClient`.**
Il parle à l'application ASGI en mémoire, sans ouvrir de port ni de socket :
plus rapide, et surtout plus honnête — deux exécutions simultanées de la suite
ne peuvent plus se gêner, et le test ne dépend plus du réseau local.

⚠ Les tests qui simulent l'absence d'un fichier détournent
`backend.service.fichiers`, jamais `backend.api` : ce dernier ne porte que des
ALIAS DE LECTURE, et rebinder un alias ne change rien pour le code qui lit
l'original. C'est la façon la plus facile d'écrire un test qui passe en ne
vérifiant rien.

Aucun accès réseau sortant, aucun modèle appelé. `/api/recompute` n'est pas
exercé de bout en bout — il déclenche une récupération de prix réels — mais sa
validation de corps, elle, l'est : elle précède le réseau.
"""

import json
import os
import tempfile
import unittest

from fastapi.testclient import TestClient

from backend import api
from backend.service import fichiers as fichiers_service


class _ErreurHTTP(AssertionError):
    """Ce que `urllib` levait, reconstitué pour garder les tests lisibles.

    `TestClient` ne lève pas sur un 4xx/5xx — il rend la réponse. Les tests
    ci-dessous veulent au contraire dire « cette requête DOIT échouer », et la
    forme `assertRaises` l'exprime mieux qu'un `assertEqual(r.status_code, 400)`
    perdu au milieu du corps.
    """

    def __init__(self, code: int, corps):
        super().__init__(f"HTTP {code} : {corps}")
        self.code = code
        self.corps = corps


class TestRoutesApi(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(api.app)

    def _get(self, chemin: str):
        reponse = self.client.get(chemin)
        corps = reponse.json()
        if reponse.status_code >= 400:
            raise _ErreurHTTP(reponse.status_code, corps)
        return reponse.status_code, corps

    def test_les_cinq_routes_de_lecture_repondent(self):
        for chemin in ("/api/results", "/api/agents", "/api/progress",
                       "/api/calibration", "/api/fees"):
            fichier = {
                "/api/results": api.RESULTS_FILE,
                "/api/agents": api.AGENTS_FILE,
                "/api/progress": api.PROGRESS_FILE,
                "/api/calibration": api.CALIBRATION_FILE,
                "/api/fees": api.FEES_FILE,
            }[chemin]
            if not os.path.exists(fichier):
                continue  # analyse pas encore produite : l'absence est testée ailleurs
            statut, corps = self._get(chemin)
            self.assertEqual(statut, 200, chemin)
            self.assertNotIn("error", corps, f"{chemin} renvoie une erreur : {corps}")

    def test_la_calibration_expose_le_verdict(self):
        if not os.path.exists(api.CALIBRATION_FILE):
            self.skipTest("confidence_calibration.json absent.")
        _, corps = self._get("/api/calibration")
        # Les quatre blocs que lit le site. Si l'un disparaît côté Python,
        # l'écran Robustesse se vide sans message d'erreur.
        for cle in ("global", "hors_stablecoin", "information_residuelle",
                    "confusion", "buckets_hors_stablecoin", "observations"):
            self.assertIn(cle, corps, f"Clé {cle!r} attendue par le site.")

    def test_les_frais_exposent_grille_et_bascules(self):
        if not os.path.exists(api.FEES_FILE):
            self.skipTest("fee_sensitivity.json absent.")
        _, corps = self._get("/api/fees")
        for cle in ("grille", "bascules", "paliers", "taux_publie"):
            self.assertIn(cle, corps, f"Clé {cle!r} attendue par le site.")
        # Le site trace `net` par stratégie le long de la grille.
        self.assertIn("net", corps["grille"][0])
        self.assertIn("ia", corps["grille"][0]["net"])

    def test_la_route_du_jour_refuse_des_parametres_hors_bornes(self):
        """Même règle que `/api/risk` : la validation précède le réseau.

        Le plancher de lookback n'est pas décoratif — Ledoit-Wolf sur moins de
        30 points produit une covariance dont on ne peut rien tirer, et
        l'erreur remonterait de pypfopt sous une forme que l'appelant ne peut
        pas interpréter.
        """
        for requete, attendu in (
            ("/api/today?horizon=0", "horizon"),
            ("/api/today?horizon=400", "horizon"),
            ("/api/today?lookback=10", "lookback"),
        ):
            with self.subTest(requete=requete):
                with self.assertRaises(_ErreurHTTP) as ctx:
                    self._get(requete)
                # 400 et non 422 : FastAPI répond 422 à une validation, mais
                # les quatre clients du projet lisent `{"error": ...}` et
                # traitent 400 comme « ta requête est fautive ». Un 422 au
                # format `{"detail": [...]}` produirait un écran vide sans
                # message — voir `service/app.py`.
                self.assertEqual(ctx.exception.code, 400)
                self.assertIn(attendu, ctx.exception.corps["error"],
                              "Le message doit NOMMER le paramètre fautif : la "
                              "route en accepte deux, tous deux numériques.")

    def test_la_progression_absente_parle_PRODUIT_et_jamais_terminal(self):
        """⚠️ Ce test exigeait la COMMANDE dans le corps du 404.

        Or le champ `error` est transporté jusqu'à l'écran : il affichait donc
        « python3 -m backend.agents.run_agents --journal » à un visiteur du
        site. C'est le défaut signalé par l'auteur, et ce test le PROTÉGEAIT.

        Il exige maintenant les deux moitiés de la règle : une phrase produit
        dans la réponse, et la commande dans le journal du serveur — là où un
        développeur regarde déjà."""
        # Le chemin est détourné plutôt que sauté quand le fichier existe :
        # un test qui se saute selon l'état du dépôt ne protège rien le jour
        # où une démonstration vient de tourner.
        # Détourné sur `service.fichiers`, la SOURCE, et pas sur `api` qui n'en
        # porte qu'un alias : rebinder l'alias laisserait la route lire le vrai
        # fichier, et le test passerait en ne vérifiant rien le jour où le
        # journal existe.
        precedent = fichiers_service.AGENTS_PROGRESS_FILE
        fichiers_service.AGENTS_PROGRESS_FILE = os.path.join(
            tempfile.gettempdir(), "journal-absent-pour-le-test.json")
        try:
            with self.assertRaises(_ErreurHTTP) as ctx:
                self._get("/api/agents/progress")
            self.assertEqual(ctx.exception.code, 404)
            message = ctx.exception.corps["error"]
            for interdit in ("--journal", "python3", "run_agents", "backend."):
                self.assertNotIn(interdit, message)
            self.assertIn("analysis", message.lower())
        finally:
            fichiers_service.AGENTS_PROGRESS_FILE = precedent

    def test_une_seconde_execution_est_refusee_pendant_la_premiere(self):
        """Deux chaînes simultanées se disputeraient le même quota et
        écriraient dans le même journal : l'interface montrerait un mélange
        des deux sans moyen de les distinguer.

        Aucun modèle n'est appelé ici : on simule une exécution vivante.
        """
        from backend.service import etat as etat_service

        class _FilVivant:
            def is_alive(self):
                return True

        precedent = etat_service.execution_en_cours
        etat_service.execution_en_cours = _FilVivant()
        try:
            reponse = self.client.post("/api/agents/run")
            self.assertEqual(reponse.status_code, 409)
            self.assertIn("already in progress", reponse.json()["error"])
        finally:
            etat_service.execution_en_cours = precedent

    def test_la_route_de_risque_refuse_un_profil_inconnu(self):
        """Testable hors ligne : le contrôle du paramètre précède le réseau.

        Le calcul du risque exige des prix, donc un accès réseau qu'une suite
        hors ligne ne peut pas exercer. Mais la validation du profil, elle,
        doit se faire AVANT — un profil mal orthographié ne doit pas coûter
        un aller-retour marché pour finir en erreur obscure.
        """
        with self.assertRaises(_ErreurHTTP) as ctx:
            self._get("/api/risk?profil=nawak")
        self.assertEqual(ctx.exception.code, 400)
        # Les profils valides sont ÉNUMÉRÉS dans le message, et ils viennent de
        # `risk_guard.PROFILS`. Un `Enum` de route les recopierait, et un profil
        # ajouté deviendrait inatteignable par l'API sans qu'un test bronche.
        self.assertIn("prudent", ctx.exception.corps["error"])
        self.assertIn("offensif", ctx.exception.corps["error"])

    def test_les_parametres_de_requete_ne_cassent_pas_le_routage(self):
        """`/api/progress?x=1` doit atteindre la même route que `/api/progress`."""
        statut, corps = self._get("/api/progress?depuis=2024")
        self.assertEqual(statut, 200)
        self.assertIn("collected", corps)

    def _post(self, chemin: str, corps: dict):
        reponse = self.client.post(chemin, json=corps)
        charge = reponse.json()
        if reponse.status_code >= 400:
            raise _ErreurHTTP(reponse.status_code, charge)
        return reponse.status_code, charge

    def test_la_recommandation_refuse_un_profil_mal_forme(self):
        """Comme pour /api/risk : la validation précède l'accès au marché.

        Un capital négatif ou un horizon plus court que la période de
        rebalancement sont des erreurs d'appelant. Les traiter en 400 avant
        toute récupération de prix évite un aller-retour réseau pour finir en
        erreur obscure.
        """
        mauvais = [
            {"capital": -100},
            {"capital": 1000, "profil_risque": "temeraire"},
            {"capital": 1000, "horizon_jours": 10, "rebalancement_jours": 30},
            {"capital": 1000, "devise": "XYZ"},
        ]
        for corps in mauvais:
            with self.assertRaises(_ErreurHTTP, msg=str(corps)) as ctx:
                self._post("/api/recommend", corps)
            self.assertEqual(ctx.exception.code, 400, str(corps))

    def test_une_route_post_inconnue_renvoie_404(self):
        with self.assertRaises(_ErreurHTTP) as ctx:
            self._post("/api/nawak", {})
        self.assertEqual(ctx.exception.code, 404)
        self.assertIn("error", ctx.exception.corps,
                      "Un 404 d'API doit porter l'enveloppe `{\"error\": …}` : "
                      "le `{\"detail\": …}` de Starlette n'est lu par aucun "
                      "des clients du projet.")

    def test_une_route_inconnue_renvoie_404(self):
        with self.assertRaises(_ErreurHTTP) as ctx:
            self._get("/api/nawak")
        self.assertEqual(ctx.exception.code, 404)

    def test_un_mauvais_verbe_dit_quel_verbe_la_route_accepte(self):
        """« Method Not Allowed » est correct et parfaitement inutile.

        La question qu'on se pose devant l'erreur est « alors c'est quoi ? ».
        La réponse vient du schéma OpenAPI, donc elle ne peut pas diverger de
        `/docs` — et une lecture naïve de `app.routes` ne la trouvait PAS :
        cette version de FastAPI y range des `_IncludedRouter` sans attribut
        `path`, et le message se dégradait en « route inconnue » sur une route
        parfaitement existante. Mesuré en exerçant la route, pas en relisant.
        """
        for verbe, chemin, attendu in (
            ("POST", "/api/today", "GET"),
            ("GET", "/api/recompute", "POST"),
        ):
            with self.subTest(verbe=verbe, chemin=chemin):
                reponse = self.client.request(verbe, chemin)
                self.assertEqual(reponse.status_code, 404)
                message = reponse.json()["error"]
                self.assertIn("this route exists", message)
                self.assertIn(attendu, message)

    def test_un_fichier_absent_donne_la_commande_a_lancer(self):
        """Un 404 doit dire quoi faire, pas seulement constater l'absence.

        Et la commande doit être COPIABLE : les points d'entrée du projet sont
        des modules depuis le regroupement dans `backend/`, donc
        `python3 confidence_calibration.py` échouerait sur « No module named
        'backend' » — un message qui ne dit pas quoi corriger.
        """
        for label, commande in fichiers_service.COMMANDE_POUR.items():
            with self.subTest(label=label):
                self.assertTrue(commande, f"Commande vide pour {label}.")
                self.assertTrue(
                    commande.startswith("-m backend."),
                    f"`python3 {commande}` ne marche plus : les points "
                    "d'entrée sont des modules `backend.*`.")

    def test_cors_ouvert_pour_les_clients_dautre_origine(self):
        """Les en-têtes sont posés INCONDITIONNELLEMENT, sans `Origin`.

        `CORSMiddleware` de Starlette ne les ajoute que si la requête en porte
        un — correct au sens de la norme, et différent de l'ancien serveur.
        Un client qui interroge l'API sans `Origin` (curl, un test, le
        simulateur iOS) ne les recevrait plus, et rien ne le signalerait avant
        l'exécution. D'où le middleware maison de `service/app.py`.
        """
        reponse = self.client.get("/api/progress")
        self.assertEqual(reponse.headers.get("Access-Control-Allow-Origin"), "*")
        # Les JSON sont réécrits pendant qu'une collecte tourne : un cache
        # ferait afficher au dashboard un état périmé sans le dire.
        self.assertEqual(reponse.headers.get("Cache-Control"), "no-store")

    def test_la_documentation_interactive_existe_et_liste_les_routes(self):
        """`/docs` n'est pas de la décoration : c'est le seul contrat d'API que
        personne n'a à maintenir à la main, donc le seul qui ne dérive pas.

        On vérifie le SCHÉMA, pas la page : `/docs` n'est qu'un peu de HTML
        autour d'`openapi.json`, et c'est ce dernier que lit un client.
        """
        schema = self.client.get("/openapi.json").json()
        for route in ("/api/results", "/api/today", "/api/recommend",
                      "/api/recompute", "/api/risk", "/api/profiles",
                      "/api/agents/run", "/api/agents/progress"):
            with self.subTest(route=route):
                self.assertIn(route, schema["paths"])
        # Et les corps POST sont DÉCRITS, sinon la documentation n'apprend rien
        # de ce qu'il faut envoyer — le point même de la bascule.
        self.assertIn("requestBody", schema["paths"]["/api/recommend"]["post"])

    def test_la_progression_annonce_la_grille_complete(self):
        _, corps = self._get("/api/progress")
        self.assertEqual(corps["planned"], 31)
        self.assertEqual(corps["collected"], 31)
        self.assertTrue(corps["complete"])




class TestPoidsDEquilibre(unittest.TestCase):
    """Le portefeuille d'équilibre, exposé pour le graphique comparatif.

    Ce n'est pas une approximation : le prior Π de Black-Litterman vient de
    l'OPTIMISATION INVERSE des poids de capitalisation, donc par construction
    l'équilibre EST la pondération par capitalisation. C'est le point de
    départ dont les vues du modèle font dévier — sans lui, le graphique
    montrerait une allocation sans montrer ce qu'elle a déplacé.
    """

    CAPS = {"BTC-USD": 1.2e12, "ETH-USD": 2.2e11, "SOL-USD": 4.2e10,
            "XRP-USD": 6.6e10, "USDT-USD": 1.8e11}

    def test_les_poids_somment_a_un(self):
        poids = api._poids_dequilibre(self.CAPS)
        # 1e-4 et non 1e-9 : les poids sont arrondis à 5 décimales, comme le
        # fait `clean_weights` de PyPortfolioOpt ailleurs dans le projet.
        self.assertAlmostEqual(sum(poids.values()), 1.0, places=4)

    def test_les_poids_sont_proportionnels_aux_capitalisations(self):
        poids = api._poids_dequilibre(self.CAPS)
        total = sum(self.CAPS.values())
        for t, cap in self.CAPS.items():
            self.assertAlmostEqual(poids[t], cap / total, places=4)

    def test_le_plafond_usdt_est_applique(self):
        """Sans lui, la comparaison opposerait deux portefeuilles soumis à des
        contraintes différentes, et l'écart parlerait de la contrainte autant
        que des vues."""
        caps = {"BTC-USD": 1e11, "ETH-USD": 1e11, "USDT-USD": 8e11}
        poids = api._poids_dequilibre(caps)
        self.assertAlmostEqual(poids["USDT-USD"], 0.30, places=4)
        self.assertAlmostEqual(sum(poids.values()), 1.0, places=4)

    def test_lexcedent_est_redistribue_proportionnellement(self):
        caps = {"BTC-USD": 3e11, "ETH-USD": 1e11, "USDT-USD": 8e11}
        poids = api._poids_dequilibre(caps)
        # BTC pèse trois fois ETH avant plafonnement : le rapport doit tenir.
        self.assertAlmostEqual(poids["BTC-USD"] / poids["ETH-USD"], 3.0, places=3)

    def test_des_capitalisations_nulles_ne_font_pas_diviser_par_zero(self):
        poids = api._poids_dequilibre({"BTC-USD": 0.0, "ETH-USD": 0.0})
        self.assertEqual(set(poids.values()), {0.0})


class TestPartDuChemin(unittest.TestCase):
    """Une seule définition dans tout le projet, pas deux qui dérivent."""

    # Valeurs RÉELLES relevées dans agents_report.json. ETH y est le cas
    # pathologique : sa vue est presque égale à son prior (écart 0,0007),
    # mais le posterior s'en éloigne franchement parce que les vues sur les
    # AUTRES actifs le déplacent par la covariance. Le ratio par actif y vaut
    # 1871 % — un nombre qui ne veut rien dire, et qu'une mesure globale évite.
    DIAGNOSTICS = {"per_asset": {
        "BTC-USD": {"prior": 0.04289, "view": 0.03800, "posterior": 0.03502},
        "ETH-USD": {"prior": 0.05070, "view": 0.05000, "posterior": 0.03760},
        "SOL-USD": {"prior": 0.04900, "view": -0.04500, "posterior": -0.03800},
        "XRP-USD": {"prior": 0.04700, "view": 0.05200, "posterior": 0.04580},
    }}

    def test_la_mesure_globale_differe_du_ratio_par_actif(self):
        """LE piège que cette fonction évite.

        Black-Litterman est multivarié : une vue sur un actif déplace les
        autres par la covariance. Sur ces valeurs réelles, la moyenne des
        ratios par actif dépasse 400 % — un portefeuille ne peut pas parcourir
        quatre fois le chemin vers la vue. La projection L2 globale, elle,
        reste bornée et interprétable.
        """
        par_actif = self.DIAGNOSTICS["per_asset"]
        ratios = [(b["posterior"] - b["prior"]) / (b["view"] - b["prior"])
                  for b in par_actif.values()]
        moyenne_par_actif = sum(ratios) / len(ratios)
        globale = api._part_du_chemin(self.DIAGNOSTICS)

        self.assertGreater(abs(moyenne_par_actif), 3.0,
                           "La fixture ne reproduit plus la pathologie.")
        self.assertLess(abs(globale), 1.5)
        self.assertGreater(abs(moyenne_par_actif - globale), 1.0,
                           "Les deux formulations coïncident : le test ne "
                           "distingue plus la mesure globale du ratio par actif.")

    def test_elle_coincide_avec_lanalyse_de_sensibilite(self):
        """`api.py` et `confidence_sensitivity.py` calculent le même nombre.
        S'ils divergeaient, le curseur du dashboard afficherait une valeur
        que l'analyse publiée contredirait."""
        import backend.confidence_sensitivity as sensibilite

        par_actif = self.DIAGNOSTICS["per_asset"]
        attendu = sensibilite.part_du_chemin_vers_la_vue(
            {t: b["prior"] for t, b in par_actif.items()},
            {t: b["view"] for t, b in par_actif.items()},
            {t: b["posterior"] for t, b in par_actif.items()},
        )
        self.assertAlmostEqual(api._part_du_chemin(self.DIAGNOSTICS), attendu, places=12)

    def test_un_posterior_reste_sur_le_prior_donne_zero(self):
        diag = {"per_asset": {"A": {"prior": 0.04, "view": 0.10, "posterior": 0.04}}}
        self.assertAlmostEqual(api._part_du_chemin(diag), 0.0, places=12)

    def test_un_posterior_arrive_sur_la_vue_donne_un(self):
        diag = {"per_asset": {"A": {"prior": 0.04, "view": 0.10, "posterior": 0.10}}}
        self.assertAlmostEqual(api._part_du_chemin(diag), 1.0, places=12)

    def test_une_vue_egale_au_prior_ne_divise_pas_par_zero(self):
        diag = {"per_asset": {"A": {"prior": 0.04, "view": 0.04, "posterior": 0.04}}}
        self.assertTrue(api._part_du_chemin(diag) != api._part_du_chemin(diag))  # NaN

    def test_des_diagnostics_vides_ne_levent_pas(self):
        self.assertTrue(api._part_du_chemin({}) != api._part_du_chemin({}))  # NaN



class TestLesEtiquettesDanalyseSontTraduitesPartout(unittest.TestCase):
    """Les étiquettes que les analyses écrivent en FRANÇAIS dans leur JSON.

    **Ce défaut ne se voit pas dans les sources, et c'est tout son intérêt.**
    Les libellés de `fee_sensitivity.json` — « IA repasse sous l'équipondéré
    (rang 4) » — n'existent NULLE PART dans le code des clients : ils arrivent
    par le réseau et sont affichés tels quels. Une relecture du dépôt, un
    `grep` sur les accents, une recherche de chaînes : rien ne les trouve. Il
    a fallu RENDRE la page pour le voir, et sur un site par ailleurs
    entièrement anglais.

    Le fichier étant gelé (résultat de recherche cité par le rapport), la
    traduction vit côté client, dans `libelles-analyses.ts`. Ce test lit le
    JSON réel et exige que chaque étiquette y soit couverte — c'est le seul
    contrôle qui survive à l'ajout d'un palier côté Python.
    """

    @classmethod
    def setUpClass(cls):
        racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(racine, "fee_sensitivity.json"), encoding="utf-8") as f:
            cls.fees = json.load(f)
        with open(os.path.join(racine, "frontend", "src", "lib",
                                "libelles-analyses.ts"), encoding="utf-8") as f:
            cls.site = f.read()

    def _etiquettes(self):
        """Tout ce que les clients AFFICHENT depuis ce fichier."""
        yield self.fees["note_modele"]
        for bascule in self.fees["bascules"]:
            yield bascule["libelle"]
        for nom, _taux in self.fees["ancrages"]:
            yield nom

    def test_le_site_traduit_tout_ce_quil_affiche(self):
        for etiquette in self._etiquettes():
            with self.subTest(etiquette=etiquette):
                self.assertIn(
                    etiquette, self.site,
                    "Cette étiquette manque à `libelles-analyses.ts` : elle "
                    "s'affichera en français dans la scène des frais.")

    def test_le_client_passe_par_sa_table(self):
        """Une table présente mais non APPELÉE ne traduit rien — et c'est
        exactement le genre de défaut qu'aucun test de contenu ne voit."""
        frais = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "frontend", "src", "components", "scroll", "frais-scene.tsx")
        with open(frais, encoding="utf-8") as f:
            scene = f.read()
        self.assertIn("traduireLibelle(b.libelle)", scene)
        self.assertIn("traduireLibelle(nom)", scene)


class TestRouteDesProfils(unittest.TestCase):
    """GET /api/profiles — la réponse à « modéré, ça se base sur quoi ? ».

    Le danger de cette route n'est pas qu'elle tombe : c'est qu'elle DIVERGE.
    Ses nombres vivent dans `risk_guard.PROFILS` ; s'ils étaient recopiés à la
    main dans la route, un futur ajustement d'une borne ferait mentir tous les
    écrans qui l'affichent, sans une erreur nulle part. Le test compare donc
    champ par champ à la source, sur TOUS les profils.
    """

    def test_chaque_profil_reflete_exactement_risk_guard(self):
        reponse = TestClient(api.app).get("/api/profiles")
        self.assertEqual(reponse.status_code, 200)
        corps = reponse.json()

        import backend.risk_guard as risk_guard
        self.assertEqual(set(corps["profils"]), set(risk_guard.PROFILS))
        for nom, limites in risk_guard.PROFILS.items():
            servi = corps["profils"][nom]
            with self.subTest(profil=nom):
                self.assertEqual(servi["poids_max_par_actif_risque"],
                                 limites.poids_max_par_actif)
                self.assertEqual(servi["nombre_effectif_actifs_min"],
                                 limites.nombre_effectif_actifs_min)
                self.assertEqual(servi["part_stablecoin_min"],
                                 limites.part_stablecoin_min)
                self.assertEqual(servi["part_stablecoin_max"],
                                 limites.part_stablecoin_max)
                self.assertEqual(servi["volatilite_annualisee_max"],
                                 limites.volatilite_annualisee_max)
                self.assertEqual(servi["perte_max_scenario"],
                                 limites.perte_max_scenario)
        # La précision que les chiffres seuls ne portent pas.
        self.assertIn("not industry standards", corps["avertissement"])

    def test_le_bareme_vient_des_constantes_du_moteur(self):
        """0.0015 a déjà vécu en dur dans api.py — exactement le doublon qui
        survivrait à un changement de barème et ferait mentir l'estimation."""
        from backend.noyau.benchmarks import SLIPPAGE_RATE, TRANSACTION_FEE_RATE
        self.assertEqual(api._bareme_tout_compris(),
                         TRANSACTION_FEE_RATE + SLIPPAGE_RATE)

    def test_le_turnover_vient_des_resultats_publies(self):
        """La friction est estimée AU turnover moyen publié, pas à un nombre
        écrit dans l'API. S'il change de campagne, l'estimation suit."""
        with open(api.RESULTS_FILE) as f:
            attendu = json.load(f)["metrics_by_strategy"]["ia"]["avg_turnover"]
        self.assertEqual(api._turnover_moyen_publie(), attendu)


if __name__ == "__main__":
    unittest.main()
