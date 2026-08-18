"""Le contrat entre le web et l'API, vérifié champ par champ.

Le web déclare le contrat de l'API dans `frontend/src/lib/types.ts` — une
redéclaration inévitable, TypeScript n'ayant aucun moyen de lire les
dictionnaires que Python renvoie. Cette duplication n'a pas à être
silencieuse, et c'est tout l'objet de ce fichier.

**Le mode de défaillance à attraper n'est pas une erreur.** Une clé renommée
côté Python ne casse aucune compilation TypeScript : le champ vaut
`undefined`, la valeur s'affiche « — », et l'écran a l'air de fonctionner.
C'est déjà arrivé sur le dashboard HTML avec `reco.corrections`, qui n'a
jamais existé et faisait afficher « aucune correction » alors que le
garde-fou avait corrigé.

Aucun navigateur, aucun réseau, aucun appel de modèle : on lit du texte et on
appelle des fonctions déterministes.
"""

import json
import os
import re
import unittest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(RACINE, "frontend", "src")


def _lire(*chemin: str) -> str:
    with open(os.path.join(WEB, *chemin), encoding="utf-8") as f:
        return f.read()


def _charger_json(nom: str) -> dict:
    with open(os.path.join(RACINE, nom), encoding="utf-8") as f:
        return json.load(f)


def _texte_affiche(source: str) -> str:
    """Le texte QUE L'UTILISATEUR VOIT, blancs normalisés.

    Deux nettoyages, et le premier n'est pas cosmétique : les commentaires
    sont retirés. Un composant documente souvent la formulation qu'il
    S'INTERDIT — « pas “portefeuille optimisé par IA” » — et chercher cette
    formulation dans la source brute la trouverait dans son propre
    avertissement. Le test conclurait à une faute là où il y a une précaution.

    Ensuite les blancs sont écrasés et les entités HTML rendues : le JSX coupe
    ses phrases au gré de la largeur de ligne, donc chercher une phrase entière
    dans la source échoue dès qu'un reformatage passe.
    """
    sans_bloc = re.sub(r"/\*.*?\*/", " ", source, flags=re.DOTALL)
    sans_ligne = re.sub(r"^\s*//.*$", " ", sans_bloc, flags=re.MULTILINE)
    lisible = sans_ligne.replace("&apos;", "'").replace("&nbsp;", " ")
    return re.sub(r"\s+", " ", lisible)


def _code(source: str) -> str:
    """La source SANS ses commentaires — pour les contrôles portant sur le CODE.

    Le piège, payé quatre fois dans ce projet : ces fichiers CITENT en
    commentaire ce qu'ils s'interdisent (`scrollIntoView`, `lenis?.scrollTo`)
    pour expliquer pourquoi ils ne l'emploient pas. Chercher dans la source
    brute compte la citation comme une faute — et, dans l'autre sens, un code
    supprimé passerait encore le contrôle grâce à son propre commentaire.
    """
    sans_bloc = re.sub(r"/\*.*?\*/", " ", source, flags=re.DOTALL)
    return re.sub(r"^\s*//.*$", " ", sans_bloc, flags=re.MULTILINE)


def _champs_declares(types_ts: str, interface: str) -> set:
    """Les noms de champs déclarés dans une interface TypeScript.

    Analyse volontairement grossière — on cherche `nom:` ou `nom?:` en début
    de ligne dans le corps de l'interface. Ça suffit : le but n'est pas de
    comprendre TypeScript, c'est de récupérer une liste de clés à confronter
    à ce que Python produit.
    """
    debut = types_ts.index(f"export interface {interface} {{")
    corps = types_ts[debut : types_ts.index("\n}", debut)]
    return set(re.findall(r"^\s{2}(\w+)\??:", corps, re.MULTILINE))


class TestContratDesAnalyses(unittest.TestCase):
    """Les trois analyses que le web expose depuis qu'il ne se contente plus
    du récit : calibration, frais, robustesse.

    Ce sont les résultats NÉGATIFS du projet. Le dashboard HTML en était
    jusqu'ici le seul client, et c'est précisément la moitié de la
    démonstration qui manquait au web.
    """

    @classmethod
    def setUpClass(cls):
        cls.types = _lire("lib", "types.ts")

    def test_la_calibration_declaree_correspond_au_fichier_produit(self):
        reel = _charger_json("confidence_calibration.json")
        declares = _champs_declares(self.types, "CalibrationReport")
        self.assertTrue(declares, "Le motif d'extraction est cassé.")
        self.assertLessEqual(
            declares, set(reel),
            f"Champs déclarés côté web et absents de "
            f"confidence_calibration.json : {sorted(declares - set(reel))}. "
            "Ils vaudront `undefined` sans lever la moindre erreur.",
        )

    def test_les_tranches_declarees_correspondent(self):
        reel = _charger_json("confidence_calibration.json")
        declares = _champs_declares(self.types, "CalibrationBucket")
        for cle in ("buckets_tous", "buckets_hors_stablecoin"):
            with self.subTest(bucket=cle):
                self.assertLessEqual(declares, set(reel[cle][0]))

    def test_les_frais_declares_correspondent_au_fichier_produit(self):
        reel = _charger_json("fee_sensitivity.json")
        declares = _champs_declares(self.types, "FeesReport")
        self.assertLessEqual(
            declares, set(reel),
            f"Champs déclarés et absents de fee_sensitivity.json : "
            f"{sorted(declares - set(reel))}.",
        )
        palier = _champs_declares(self.types, "FeeStep")
        self.assertLessEqual(palier, set(reel["paliers"][0]))

    def test_la_puissance_declaree_correspond_au_fichier_produit(self):
        reel = _charger_json("power_analysis.json")
        declares = _champs_declares(self.types, "PowerReport")
        self.assertLessEqual(
            declares, set(reel),
            f"Champs déclarés et absents de power_analysis.json : "
            f"{sorted(declares - set(reel))}.",
        )
        duel = _champs_declares(self.types, "DuelPuissance")
        self.assertLessEqual(duel, set(reel["duel_publie"]))

    def test_les_regimes_declares_correspondent_au_fichier_produit(self):
        reel = _charger_json("robustness_analysis.json")
        declares = _champs_declares(self.types, "RobustnessReport")
        self.assertLessEqual(
            declares, set(reel),
            f"Champs déclarés et absents de robustness_analysis.json : "
            f"{sorted(declares - set(reel))}.",
        )
        regime = _champs_declares(self.types, "Regime")
        self.assertLessEqual(regime, set(reel["regimes"]["lateral"]))


class TestContratDuRisque(unittest.TestCase):
    """`/api/risk` est la seule route de cette famille qui CALCULE.

    Elle ne lit aucun fichier : on ne peut donc pas confronter la déclaration
    à un JSON du dépôt, il faut appeler le moteur. Les prix sont construits,
    pas téléchargés — rien n'est publié ici, on vérifie une forme.
    """

    @classmethod
    def setUpClass(cls):
        import numpy as np
        import pandas as pd

        import backend.risk as risk
        import backend.risk_guard as risk_guard

        rng = np.random.default_rng(11)
        n = 400
        index = pd.date_range("2025-01-01", periods=n, freq="D")
        btc = 100 * np.cumprod(1 + rng.normal(0.001, 0.03, n))
        eth = 100 * np.cumprod(1 + rng.normal(0.000, 0.04, n))
        usdt = np.full(n, 1.0)
        prix = pd.DataFrame(
            {"BTC-USD": btc, "ETH-USD": eth, "USDT-USD": usdt}, index=index
        )
        poids = {"BTC-USD": 0.6, "ETH-USD": 0.25, "USDT-USD": 0.15}

        cls.types = _lire("lib", "types.ts")
        cls.rapport = risk.risk_report(prix, poids, horizon_days=30)
        cls.garde = risk_guard.enforce(
            poids, risk_guard.PROFILS["modere"], prices=prix, horizon_days=30
        )

    def test_le_rapport_de_risque_declare_correspond(self):
        declares = _champs_declares(self.types, "RiskReport")
        self.assertLessEqual(
            declares, set(self.rapport),
            f"Champs déclarés et absents de risk.risk_report : "
            f"{sorted(declares - set(self.rapport))}.",
        )

    def test_les_pertes_de_queue_declarees_correspondent(self):
        declares = _champs_declares(self.types, "TailLoss")
        reel = set(self.rapport["pertes_de_queue"]["95"])
        self.assertLessEqual(declares, reel, f"Absents : {sorted(declares - reel)}")

    def test_la_concentration_declaree_correspond(self):
        declares = _champs_declares(self.types, "Concentration")
        self.assertLessEqual(declares, set(self.rapport["concentration"]))

    def test_les_stress_tests_sont_une_liste_et_declarent_leur_impact(self):
        """Le type les déclare en LISTE : l'ordre des scénarios est voulu, et
        un dictionnaire le perdrait."""
        self.assertIsInstance(self.rapport["stress_tests"], list)
        declares = _champs_declares(self.types, "StressScenario")
        self.assertLessEqual(declares, set(self.rapport["stress_tests"][0]))

    def test_le_garde_fou_declare_correspond(self):
        declares = _champs_declares(self.types, "RiskGuardReport")
        self.assertLessEqual(
            declares, set(self.garde),
            f"Champs déclarés et absents de risk_guard.enforce : "
            f"{sorted(declares - set(self.garde))}. C'est exactement la faute "
            "de `reco.corrections` : silencieuse, et elle fait dire au "
            "garde-fou qu'il n'a rien corrigé.",
        )


class TestContratDeLaRecommandation(unittest.TestCase):
    """La couche produit, servie au web : `POST /api/recommend`.

    Deux producteurs à confronter, parce que la réponse est assemblée en deux
    temps : `recommendation.construire` produit l'objet, et `api.py` fabrique
    le bloc `hypotheses` qu'il lui injecte. Un renommage dans l'un OU l'autre
    laisserait l'écran afficher « undefined » sans une erreur.
    """

    @classmethod
    def setUpClass(cls):
        import numpy as np
        import pandas as pd

        import backend.recommendation as reco

        rng = np.random.default_rng(23)
        n = 400
        index = pd.date_range("2025-01-01", periods=n, freq="D")
        tickers = ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "USDT-USD"]
        prix = pd.DataFrame(
            {t: (np.full(n, 1.0) if t == "USDT-USD"
                 else 100 * np.cumprod(1 + rng.normal(0.001, 0.03, n)))
             for t in tickers},
            index=index,
        )
        profil = reco.UserProfile(
            capital=5000.0, devise="EUR", profil_risque="modere",
            horizon_jours=180, actifs_autorises=None, rebalancement_jours=30,
        )
        cls.reponse = reco.construire(
            profil=profil,
            poids_optimiseur={"BTC-USD": 0.35, "ETH-USD": 0.2, "SOL-USD": 0.15,
                              "XRP-USD": 0.1, "USDT-USD": 0.2},
            hypotheses={"source": "contrat"},
            creee_le="2026-08-04",
            prices=prix,
        ).to_dict()
        cls.types = _lire("lib", "types.ts")

    def test_la_recommandation_declaree_correspond(self):
        declares = _champs_declares(self.types, "Recommandation")
        self.assertTrue(declares, "Le motif d'extraction est cassé.")
        self.assertLessEqual(
            declares, set(self.reponse),
            f"Champs déclarés côté web et absents de "
            f"recommendation.construire : {sorted(declares - set(self.reponse))}.",
        )

    def test_le_profil_declare_correspond(self):
        declares = _champs_declares(self.types, "ProfilUtilisateur")
        self.assertLessEqual(declares, set(self.reponse["profil"]))

    def test_les_montants_suivent_les_poids_apres_garde_fou(self):
        """Le choix de données que le tableau met en scène : `poids` est
        l'allocation APRÈS garde-fou, et les montants la suivent. Des montants
        calculés sur les poids d'AVANT afficheraient des euros que le système
        refuse précisément de recommander."""
        poids = self.reponse["poids"]
        montants = self.reponse["montants"]
        capital = self.reponse["profil"]["capital"]
        self.assertEqual(set(poids), set(montants))
        self.assertEqual(poids, self.reponse["garde_fou"]["poids_apres"])
        self.assertAlmostEqual(sum(montants.values()), capital, places=2)

    def test_les_hypotheses_declarees_sont_celles_que_lapi_fabrique(self):
        """Le bloc `hypotheses` est écrit à DEUX endroits, et il faut les deux.

        La route pose ce qui décrit l'appel (marché retenu, fenêtre, âge des
        vues) ; `recommendation.construire` ajoute ce qui décrit le profil
        (`horizon`, `limites_appliquees`, `execution_automatique`). Chaque champ
        déclaré côté TypeScript doit apparaître comme clé littérale dans l'un
        des deux — sinon il vaut `undefined` à l'écran, sans une erreur.

        ⚠️ **Ce test passait pour une mauvaise raison.** Il lisait `api.py` en
        entier, et y trouvait `"horizon"`… dans la validation du paramètre de
        requête de `/api/today`, qui n'a rien à voir. Le découpage vers
        `service/` l'a rendu visible en resserrant la source sur la fonction :
        `inspect.getsource` ne peut pas attraper une occurrence d'un autre
        fichier. La correction est de citer les DEUX producteurs, pas de
        rélargir la fenêtre.
        """
        import inspect

        from backend import recommendation
        from backend.service.routes import produit

        producteurs = (inspect.getsource(produit.recommander)
                       + inspect.getsource(recommendation.construire))
        declares = _champs_declares(self.types, "HypothesesRecommandation")
        self.assertTrue(declares)
        for champ in declares:
            with self.subTest(champ=champ):
                self.assertIn(
                    f'"{champ}"', producteurs,
                    f"`{champ}` est déclaré côté web mais ni la route ni "
                    "`construire` ne le produisent : il vaudra `undefined` "
                    "sans une erreur.",
                )


class TestLectureDesScenes(unittest.TestCase):
    """Ce que les scènes AFFICHENT, et pas seulement ce qu'elles peuvent lire.

    Un contrôle de noms de champs ne dit rien du sens : on peut lire la bonne
    clé et raconter la mauvaise histoire avec. Les tests ci-dessous épinglent
    les quelques choix de lecture qui, s'ils étaient inversés, produiraient un
    écran faux sans qu'aucune valeur ne soit fausse.
    """

    @classmethod
    def setUpClass(cls):
        cls.calibration = _lire("components", "scroll", "calibration-scene.tsx")
        cls.frais = _lire("components", "scroll", "frais-scene.tsx")
        cls.regimes = _lire("components", "scroll", "regimes-scene.tsx")
        cls.risque = _lire("components", "scroll", "risque-scene.tsx")
        cls.puissance = _lire("components", "scroll", "puissance-scene.tsx")
        cls.atelier = _lire("components", "recommandation",
                            "atelier-recommandation.tsx")
        cls.accueil = _lire("components", "scroll", "accueil-scene.tsx")
        cls.atelier_texte = _texte_affiche(cls.atelier)
        # Blancs normalisés : le JSX coupe ses phrases au gré de la largeur de
        # ligne, donc chercher « Aucun ordre n » dans la source échoue dès que
        # le reformatage passe. On cherche dans le TEXTE, pas dans sa mise en
        # page — et `&apos;` redevient une apostrophe.
        cls.accueil_texte = _texte_affiche(cls.accueil)

    def test_laccueil_ne_montre_JAMAIS_le_brut_sans_le_net(self):
        """La règle la plus stricte du projet, appliquée à l'écran d'accueil.

        « Meilleur rendement brut des neuf » est exact, et seul il laisse
        croire à une supériorité robuste qui n'existe pas : l'avance sur BTC
        achat-conservation vaut 0,20 point sur 31 périodes, et 0,008 % de
        frais suffit à renverser le classement. Les trois chiffres vont donc
        ensemble ou pas du tout.
        """
        # « 50.6 » et non « 50,6 » : le site est passé en anglais, et le
        # séparateur décimal avec lui (`formatPercentPlain` dans `utils.ts`).
        self.assertIn("50.6", self.accueil,
                      "La probabilité que l'avantage soit réel — un tirage "
                      "sur deux — fait partie du même énoncé.")

        # Et chaque chiffre lit SA source. Vérifier seulement que les deux
        # clés apparaissent quelque part ne prouve rien : une version où le
        # bloc « NET » lisait les métriques brutes passait ce contrôle-là
        # (constaté par mutation), et affichait +36,06 % sous l'étiquette
        # « une fois les frais payés ».
        for etiquette, attendu, interdit in (
            ("GROSS return", "ia.gross_cumulative_return", "ia.cumulative_return"),
            ("NET, once fees", "ia.cumulative_return", "ia.gross_cumulative_return"),
        ):
            debut = self.accueil.index(f'libelle="{etiquette}')
            bloc = self.accueil[debut : self.accueil.index("/>", debut)]
            with self.subTest(etiquette=etiquette):
                self.assertIn(attendu, bloc)
                self.assertNotIn(
                    interdit, bloc,
                    f"Le bloc « {etiquette} » lit la mauvaise métrique : "
                    "brut et net diffèrent de 3,7 points sur la stratégie IA "
                    "et le classement s'inverse entre les deux.")
        # Le rang est CALCULÉ, jamais écrit : une campagne rejouée qui
        # changerait le classement rendrait un « 3ᵉ » codé en dur faux sans
        # que rien ne le signale.
        self.assertIn("rangNet", self.accueil)
        self.assertIn("rangBrut", self.accueil)

    def test_les_chiffres_de_laccueil_correspondent_au_backtest_publie(self):
        """Ce que l'accueil affichera, recalculé en Python depuis le JSON.

        L'accroche ne porte aucun chiffre en dur ; ce test vérifie que la
        formule qu'elle applique donne bien les valeurs publiées — sinon la
        première chose que le lecteur voit contredirait le rapport.
        """
        metriques = _charger_json("backtest_results.json")["metrics_by_strategy"]
        ia, btc = metriques["ia"], metriques["btc_hold"]

        rang_brut = sum(
            1 for m in metriques.values()
            if m["gross_cumulative_return"] > ia["gross_cumulative_return"]) + 1
        rang_net = sum(
            1 for m in metriques.values()
            if m["cumulative_return"] > ia["cumulative_return"]) + 1

        self.assertEqual(rang_brut, 1, "L'IA est première en BRUT.")
        self.assertEqual(rang_net, 3, "Et troisième en NET.")
        avance = ia["gross_cumulative_return"] - btc["gross_cumulative_return"]
        self.assertLess(
            avance, 0.01,
            "L'avance brute sur BTC est inférieure à un point : c'est ce qui "
            "rend obligatoire de l'afficher avec un qualificatif restrictif.")
        # Le mot est « only » depuis le passage du site en anglais. Ce qu'il
        # protège n'a pas changé : le nombre « +0,20 pt » affiché nu se lit
        # comme une avance, et c'est un dixième du bruit d'échantillonnage.
        self.assertIn("only", self.accueil_texte)

    def test_laccueil_ne_se_credite_pas_avant_de_se_prouver(self):
        """**Ce test a remplacé son contraire, et il faut dire pourquoi.**

        Il exigeait la présence de « jamais un conseil en investissement » et
        d'une ligne de crédit au-dessus du titre. Les deux sont parties
        le 2026-08-06, sur retour de l'auteur : une mention de non-conseil ne
        dit rien que les quinze écrans suivants ne démontrent, et une ligne de
        crédit demande au lecteur de créditer le travail avant de l'avoir vu.

        Ce qui reste protégé est le seul risque réel de cette suppression :
        que l'écran d'accueil se remette à s'annoncer au lieu de montrer. Les
        affirmations trop fortes, elles, sont couvertes ailleurs et pour tout
        le dépôt par `test_vocabulaire_scientifique.py`.
        """
        for formule in ("conseil en investissement",
                        "Ce site est la démonstration"):
            with self.subTest(formule=formule):
                self.assertNotIn(
                    formule, self.accueil_texte,
                    f"« {formule} » est revenu sur l'accueil : c'est de la "
                    "mise en avant ou de la formalité, pas un résultat.")

    def test_laccueil_dit_que_lIA_ne_calcule_pas_lallocation(self):
        """Le principe central du projet. Un lecteur qui repart en croyant
        qu'un LLM a choisi les poids a tout compris de travers."""
        self.assertIn("without ever letting them compute an allocation",
                      self.accueil_texte)
        self.assertIn("with no AI in it", self.accueil_texte)

    def test_latelier_dit_CE_QUI_POURRAIT_LE_RENDRE_FAUX(self):
        """La section la plus importante de l'écran, et elle manquait.

        C'est le seul endroit du projet où un chiffre sort en EUROS. Une
        interface qui produirait une répartition sans porter les limites
        mesurées ferait exactement ce que quinze écrans de démonstration
        s'interdisent — et elle serait le seul endroit à le faire.

        Les quatre limites ne sont pas des précautions vagues : chacune est un
        résultat du projet, avec son ordre de grandeur. « Les marchés sont
        risqués » serait pire que rien, en donnant l'apparence de la prudence
        sans son contenu.
        """
        # `<CeQuiPourraitLaRendreFausse` — l'USAGE en JSX, pas la définition.
        # Chercher le nom seul passait alors même que le bloc n'était plus
        # rendu : la fonction existait toujours, morte dans le fichier.
        # Vérifié par mutation, et c'est exactement le genre de test sans
        # dents que ce dépôt combat ailleurs.
        self.assertIn("<CeQuiPourraitLaRendreFausse", self.atelier,
                      "Le bloc des limites n'est plus RENDU : la répartition "
                      "en euros sortirait sans ce qui la relativise.")
        # Écrits à l'anglaise depuis le passage du site en anglais. Ce que
        # le test protège est inchangé : chaque limite porte son ORDRE DE
        # GRANDEUR, sans quoi elle redevient une précaution vague.
        for chiffre in ("50.6%", "0.20 points", "47.1%", "−0.046"):
            with self.subTest(chiffre=chiffre):
                self.assertIn(chiffre, self.atelier,
                              f"{chiffre} manque : la limite devient une "
                              "précaution vague au lieu d'un résultat.")

    def test_latelier_ne_promet_pas_une_superiorite_quil_a_refutee(self):
        """Le vocabulaire d'une interface est une affirmation, au même titre
        qu'un chiffre.

        « Portefeuille optimisé par IA » promet une supériorité que le projet
        a lui-même mesurée comme indistinguable du hasard. La formulation
        retenue — « répartition produite par le modèle » — est exacte et ne
        contredit pas les écrans précédents.
        """
        self.assertIn("produced by the model", self.atelier_texte)
        for interdit in ("ai-optimised portfolio", "ai-optimized portfolio",
                         "smart portfolio", "best allocation",
                         "optimisé par IA", "optimisée par IA"):
            with self.subTest(interdit=interdit):
                self.assertNotIn(interdit.lower(), self.atelier_texte.lower())

    def test_les_primitives_dinterface_sont_celles_du_projet(self):
        """Le garde-fou contre le collage de bibliothèques.

        Le site a une identité visuelle, et elle est fragile : importer une
        bibliothèque de composants apporterait ses rayons de bordure, ses
        ombres et ses gris. Deux bibliothèques, et l'utilisateur voit un
        assemblage.

        Ce test ne vérifie pas une esthétique — il vérifie que l'atelier
        s'habille chez `components/ui`, et que ces primitives ne dépendent
        d'aucun paquet d'interface tiers.
        """
        ui = _lire("components", "ui", "index.tsx")
        for paquet in ("@radix-ui", "@headlessui", "shadcn", "@mui",
                       "react-aria", "@chakra"):
            with self.subTest(paquet=paquet):
                self.assertNotIn(paquet, ui,
                                 f"{paquet} est importé : les jetons du "
                                 "projet ne sont plus la seule source.")
        self.assertIn('from "@/components/ui"', self.atelier)

    def test_les_controles_restent_utilisables_au_clavier(self):
        """Un curseur qu'on ne peut pas déplacer aux flèches est inutilisable
        pour régler une valeur au point près — or c'est ce qu'on demande ici.

        Le curseur s'appuie sur un `input[type=range]` natif rendu invisible :
        il apporte le clavier, le tactile et la sémantique ARIA correctement.
        Le réécrire à la main est le piège classique — ça marche à la souris,
        et plus au clavier.
        """
        ui = _lire("components", "ui", "index.tsx")
        self.assertIn('type="range"', ui)
        self.assertIn('role="radiogroup"', ui)
        self.assertIn("ArrowRight", ui)
        self.assertIn('role="tooltip"', ui)
        self.assertIn("Escape", ui,
                      "Une infobulle qu'on ne peut pas fermer au clavier "
                      "piège l'utilisateur qui l'a ouverte au focus.")

    def test_le_glossaire_nest_ecrit_quune_fois(self):
        """Une définition recopiée à trois endroits finit par diverger, et
        deux écrans expliquent alors le même mot différemment. Sur un site
        dont l'argument est la rigueur, c'est le pire endroit où se
        contredire."""
        ui = _lire("components", "ui", "index.tsx")
        self.assertIn("export const DEFINITIONS", ui)
        self.assertIn("DEFINITIONS.var", self.atelier)
        # La VaR expliquée doit dire ce que le projet en dit ailleurs :
        # empirique, jamais la racine du temps.
        debut = ui.index("export const DEFINITIONS")
        glossaire = ui[debut:]
        self.assertIn("square root of time", glossaire)
        self.assertIn("ρ = −0.046", glossaire)

    def test_deux_scenes_qui_se_suivent_se_chevauchent(self):
        """Sans ce chevauchement, chaque chapitre finit sur un écran de NOIR.

        Mécanique : l'enfant collant d'une scène se décolle un écran avant la
        fin de sa section, puis parcourt cette distance à progression 1 — donc
        déjà éteint par son propre fondu de sortie. Mesuré dans le navigateur
        avant correction : 900 à 1200 px de vide entre les chapitres, à quatre
        endroits du récit.

        Le sélecteur d'adjacence est la formulation exacte du besoin. Une
        marge basse posée sur CHAQUE scène — la première version — remontait
        aussi ce qui vient après le récit, et l'atelier de recommandation
        passait sous la scène du risque, recouvert en s'en allant.
        """
        css = _lire("app", "globals.css")
        self.assertIn(".scene + .scene", css,
                      "La règle de chevauchement a disparu : le récit "
                      "retrouvera un écran de noir entre chaque chapitre.")
        self.assertIn("margin-top: -100vh", css)
        self.assertNotIn("marginBottom: \"-100vh\"", _lire("components", "scroll", "stage.tsx"),
                         "Une marge BASSE sur chaque scène remonte aussi le "
                         "contenu qui suit le récit.")
        # Et `Stage` doit poser la classe, sinon la règle ne s'applique à rien.
        self.assertIn('"scene relative"', _lire("components", "scroll", "stage.tsx"))

    def test_le_pied_de_page_ne_depend_pas_de_la_hauteur_du_document(self):
        """Il restait INVISIBLE, et sa mention « pas un conseil » avec lui.

        Sa fenêtre était `useScroll()` sur le document entier. Or la page
        GRANDIT après le premier rendu — les analyses ajoutent quatre scènes —
        donc la progression mesurée et la réalité divergent : opacité calculée
        0 tout en bas de page, vérifié dans le navigateur.

        `whileInView` ne dépend d'aucune mesure globale.
        """
        # Le pied vit dans le RÉCIT depuis que `page.tsx` a été ramenée à ce
        # qu'elle doit faire : charger les données et décider s'il y a de quoi
        # raconter. Le composant, lui, n'a pas changé.
        recit = _lire("components", "recit", "recit.tsx")
        pied = recit[recit.index("function MethodFooter"):]
        self.assertIn("whileInView", pied)
        self.assertNotIn("scrollYProgress", pied,
                         "Le pied de page est de nouveau suspendu à la "
                         "hauteur du document, qui change après le rendu.")

    def test_toutes_les_fenetres_de_laccueil_finissent_a_1(self):
        """Le piège Motion déjà payé, et qui ne se voit pas en relisant.

        Une liste d'images qui s'arrête avant 1 laisse Motion RETIRER le style
        en ligne au-delà de sa dernière borne : l'opacité retombe à sa valeur
        de base — 1 — et le bloc qu'on venait d'éteindre réapparaît par-dessus
        le suivant. Mesuré dans le navigateur sur l'opacité calculée.
        """
        listes = re.findall(r"useTransform\(\s*progress,\s*\[([^\]]+)\]",
                            self.accueil)
        self.assertEqual(len(listes), 3, "Trois temps attendus sur l'accueil.")
        for brut in listes:
            bornes = [float(x.strip()) for x in brut.split(",")]
            with self.subTest(bornes=bornes):
                self.assertEqual(
                    bornes[-1], 1.0,
                    f"La fenêtre {bornes} ne finit pas à 1 : le bloc "
                    "réapparaîtra en fin de scène.")
                self.assertEqual(bornes, sorted(bornes),
                                 "Bornes non croissantes : Motion lève, et "
                                 "l'exception emporte le défilement.")

    def test_latelier_affiche_la_perte_extreme_avec_un_SIGNE_MOINS(self):
        """`historical_var` renvoie la perte en POSITIF (0,158 = « on perd
        15,8 % »).

        `formatPercent` préfixe « + » à toute valeur ≥ 0 : sous l'étiquette
        « perte extrême », l'écran affichait donc **+15,8 %** — un signe de
        gain sur une perte. Le dashboard HTML affiche ce même champ avec le
        signe moins ; deux interfaces qui racontent l'inverse du même nombre,
        et aucune valeur n'est fausse. Sur un site dont l'argument est la
        rigueur, ça vaut un chiffre faux.
        """
        self.assertNotIn("formatPercent(perte95", self.atelier)
        self.assertIn("MINUS + formatPercentPlain(Math.abs(perte95", self.atelier)

    def test_la_var_produite_par_le_moteur_est_bien_POSITIVE(self):
        """Le contrôle qui donne son mordant au précédent.

        Si `risk.py` se mettait à renvoyer la perte en négatif, préfixer un
        moins afficherait « −−15,8 % » ou pire un gain. Le test ci-dessus
        n'aurait alors plus aucun sens, et rien ne le dirait.
        """
        import numpy as np
        import pandas as pd

        import backend.risk as risk

        rng = np.random.default_rng(17)
        n = 300
        index = pd.date_range("2025-01-01", periods=n, freq="D")
        prix = pd.DataFrame({
            "BTC-USD": 100 * np.cumprod(1 + rng.normal(0.0, 0.03, n)),
            "ETH-USD": 100 * np.cumprod(1 + rng.normal(0.0, 0.04, n)),
        }, index=index)
        rapport = risk.risk_report(prix, {"BTC-USD": 0.6, "ETH-USD": 0.4},
                                   horizon_days=30)
        for niveau in ("95", "99"):
            with self.subTest(niveau=niveau):
                self.assertGreater(
                    rapport["pertes_de_queue"][niveau]["var_horizon_empirique"], 0,
                    "La VaR est exprimée en perte POSITIVE : c'est ce qui "
                    "oblige l'affichage à poser le signe lui-même.",
                )

    def test_latelier_survit_a_un_rapport_de_risque_indisponible(self):
        """LE défaut bloquant, épinglé.

        `recommendation.construire` renvoie `{"indisponible": "..."}` quand la
        fenêtre est trop courte pour un quantile de queue — un état VOULU,
        pas une panne. Lire `pertes_de_queue` sans garde levait `TypeError`,
        et sans limite d'erreur React, Next remplaçait la PAGE ENTIÈRE par un
        écran blanc : quinze scènes qui n'avaient rien à voir disparaissaient
        avec le bloc fautif.
        """
        self.assertIn("risqueEstDisponible", self.atelier,
                      "L'accès aux champs de RiskReport doit passer par le "
                      "narrower, seul chemin où TypeScript peut aider.")
        types = _lire("lib", "types.ts")
        self.assertIn("RisqueIndisponible", types)
        self.assertIn("RiskReport | RisqueIndisponible | null", types,
                      "Un type non-nullable rendait le compilateur aveugle "
                      "au cas dégradé — c'est là que le défaut est né.")

    def test_le_site_a_un_filet_derreur_de_dernier_recours(self):
        """Une exception ne doit JAMAIS pouvoir emporter tout le récit.

        La garde ci-dessus corrige le défaut connu ; `error.tsx` couvre la
        classe qu'on n'a pas prévue. Son absence est ce qui a transformé un
        bug local en écran blanc complet.
        """
        chemin = os.path.join(WEB, "app", "error.tsx")
        self.assertTrue(os.path.exists(chemin),
                        "frontend/src/app/error.tsx manque : la prochaine "
                        "exception effacera de nouveau la page entière.")
        source = _lire("app", "error.tsx")
        self.assertIn("error.message", source,
                      "L'écran d'erreur doit montrer le message RÉEL — une "
                      "phrase rassurante sur un site dont l'argument est la "
                      "rigueur serait contradictoire avec tout le reste.")
        self.assertIn("reset", source)

    def test_latelier_cite_la_var_empirique_et_jamais_la_racine_du_temps(self):
        """L'onglet Risque montre les DEUX VaR côte à côte parce que leur
        écart est son propos. L'atelier, lui, cite UN chiffre à quelqu'un qui
        décide d'un montant : ce doit être l'empirique, seule. Afficher la
        racine du temps ici publierait un −93 % dénué de sens comme si c'était
        une mesure."""
        self.assertIn("var_horizon_empirique", self.atelier)
        self.assertNotIn("var_horizon_racine_t", self.atelier)

    def test_latelier_naffiche_avant_apres_que_sur_les_lignes_corrigees(self):
        """Sur les lignes intactes, la colonne répéterait le même nombre et
        noierait la seule qui compte — même position que le dashboard et
        l'app iOS, et elle doit rester tenue à trois endroits."""
        self.assertIn("poids_avant", self.atelier)
        self.assertIn("garde.modifie", self.atelier)
        self.assertIn("1e-6", self.atelier,
                      "Le seuil de détection d'une ligne corrigée a disparu : "
                      "sans lui, un bruit d'arrondi afficherait avant → après "
                      "sur toutes les lignes.")

    def test_latelier_affiche_lage_des_vues_et_alerte_hors_horizon(self):
        """Une recommandation appuyée sur des vues périmées qui ne le dit pas
        est indiscernable d'une recommandation fraîche. L'alerte lit
        `vues_hors_de_leur_horizon` — le drapeau que l'API calcule — et
        l'âge s'affiche même quand tout va bien."""
        self.assertIn("vues_hors_de_leur_horizon", self.atelier)
        self.assertIn("age_des_vues_jours", self.atelier)

    def test_latelier_repartit_les_montants_et_non_les_poids_bruts(self):
        """Les euros affichés viennent de `montants` (plus forts restes, somme
        exacte) — jamais d'une multiplication `capital × poids` refaite côté
        client, qui recréerait la faute des centimes que `repartir_capital`
        évite."""
        self.assertIn("reco.montants", self.atelier)
        self.assertNotIn("capital *", self.atelier)
        self.assertNotIn("* capital", self.atelier)

    def test_le_rho_groupe_nest_jamais_montre_sans_ses_deux_controles(self):
        """ρ = −0,565 sur l'échantillon complet ressemble à une calibration
        excellente. C'est USDT à lui seul.

        La scène affiche le chiffre groupé — il fait partie du récit — mais
        elle doit obligatoirement enchaîner sur le hors-stablecoin PUIS sur la
        corrélation partielle. Sans le troisième temps, elle publie le piège.
        """
        for cle in ("global", "hors_stablecoin", "information_residuelle",
                    "confiance_vs_erreur_hors_ampleur_vue"):
            with self.subTest(cle=cle):
                self.assertIn(cle, self.calibration)

    def test_les_tranches_affichees_sont_celles_hors_stablecoin(self):
        """Avec USDT, les tranches se rangent proprement et racontent
        l'inverse — même artefact que le ρ groupé, un cran plus bas."""
        self.assertIn("buckets_hors_stablecoin", self.calibration)
        self.assertNotIn("buckets_tous", self.calibration)

    def test_le_duel_brut_ne_vient_pas_des_metriques_publiees(self):
        """`metrics_by_strategy` porte les rendements NETS.

        Les étiqueter « brut » — ce qu'une première version faisait — affichait
        le duel net sous le nom du duel brut : −3,28 pt là où le titre annonce
        un cinquième de point, et dans le mauvais sens.
        """
        bloc = self.frais[self.frais.index("export function MargeDerisoire"):]
        self.assertIn("grille?.find((p) => p.taux === 0)", bloc,
                      "Le duel brut doit venir du palier à coût nul.")
        self.assertIn("Brut", bloc)
        self.assertIn("Net", bloc)

    def test_les_deux_duels_ne_donnent_pas_le_meme_ecart(self):
        """Le contrôle qui donne du mordant au précédent.

        Sans lui, confondre les deux sources resterait sans conséquence
        observable et le test de lecture ne protégerait rien.
        """
        frais = _charger_json("fee_sensitivity.json")
        resultats = _charger_json("backtest_results.json")
        brut = next(p for p in frais["grille"] if p["taux"] == 0.0)["net"]
        net = resultats["metrics_by_strategy"]

        ecart_brut = brut["ia"] - brut["btc_hold"]
        ecart_net = (net["ia"]["cumulative_return"]
                     - net["btc_hold"]["cumulative_return"])

        self.assertGreater(ecart_brut, 0, "En brut, l'IA devance BTC.")
        self.assertLess(ecart_net, 0, "En net, elle passe derrière.")
        self.assertNotAlmostEqual(
            ecart_brut, ecart_net, places=3,
            msg="Les deux duels doivent différer, sinon les confondre serait "
                "sans conséquence et le contrôle de lecture ne servirait à rien.",
        )

    def test_laxe_des_frais_reste_lineaire(self):
        """Une échelle logarithmique donnerait à la fenêtre « IA première »
        une largeur confortable et détruirait l'argument de la scène.

        Le rythme du curseur, lui, a le droit d'être non linéaire : il ne
        porte aucune affirmation, seulement le temps qu'on passe quelque part.
        """
        debut = self.frais.index("function AxeDesFrais")
        bloc = self.frais[debut : self.frais.index("function LigneStrategie", debut)]
        # La conversion taux → position est une simple division par le
        # plafond de l'axe. Toute fonction de compression la remplacerait.
        self.assertIn("t / tauxMax", bloc)
        for interdit in ("Math.log", "Math.pow", "Math.sqrt", "Math.exp"):
            with self.subTest(interdit=interdit):
                self.assertNotIn(interdit, bloc)

    def test_le_seuil_des_regimes_est_montre_avec_son_balayage(self):
        """Le seuil de ±10 % a été choisi sur ces données. Montrer les trois
        régimes sans le balayage présenterait un découpage qui s'est bien
        passé comme s'il était un résultat."""
        self.assertIn("sensibilite_seuil_regime", self.regimes)
        self.assertIn("par_seuil", self.regimes)

    def test_la_scene_de_risque_montre_les_deux_var_et_les_distingue(self):
        """Ici, contrairement à la recommandation, afficher la VaR en racine
        du temps est le SUJET : c'est l'écart entre les deux qui chiffre
        l'erreur. Ce qui est interdit, c'est de les confondre."""
        self.assertIn("var_horizon_racine_t", self.risque)
        self.assertIn("var_horizon_empirique", self.risque)
        self.assertIn("rolling windows", self.risque)
        self.assertIn("this is the one we quote", self.risque)

    def test_la_puissance_cite_le_seuil_corrige_et_non_le_naif(self):
        """Le MDE non corrigé est OPTIMISTE : il promet une finesse de
        détection que le dispositif n'a pas. C'est la version corrigée de
        l'autocorrélation qui se publie."""
        self.assertIn("effet_minimal_detectable_corrige", self.puissance)
        self.assertNotIn(
            "effet_minimal_detectable_par_periode", self.puissance,
            "La scène affiche le seuil naïf : elle annonce le dispositif plus "
            "fin qu'il n'est.",
        )

    def test_la_puissance_ne_normalise_pas_chaque_duel_sur_lui_meme(self):
        """L'échelle est COMMUNE aux 36 duels et aux deux colonnes. Normaliser
        chaque ligne sur son propre maximum ferait paraître tous les duels
        également serrés — exactement le contraire de ce que le graphique doit
        montrer."""
        self.assertIn("const echelle = Math.max(", self.puissance)
        self.assertIn("echelle={echelle}", self.puissance)

    def test_la_puissance_dit_que_le_proxy_est_un_proxy(self):
        """`ia` contre `ia_partial` n'est pas le bras C. L'écran doit le dire
        là où le chiffre est lu."""
        self.assertIn("proxy", self.puissance.lower())

    def test_le_journal_du_garde_fou_porte_ses_raisons(self):
        """Un poids doit toujours être attribuable au modèle ou au garde-fou,
        jamais indéterminé."""
        self.assertIn("entree.raison", self.risque)
        self.assertIn("contrainte_non_resoluble", self.risque)


class TestRessourceATroisEtats(unittest.TestCase):
    """Une ressource absente et un serveur éteint ne sont pas la même panne.

    Le front renvoyait `T | null` pour les deux, donc n'affichait qu'un seul
    message — le plus fréquent, « lance d'abord telle commande » — et envoyait
    chercher au mauvais endroit quand l'API était simplement arrêtée.
    """

    @classmethod
    def setUpClass(cls):
        cls.api = _lire("lib", "api.ts")
        cls.types = _lire("lib", "types.ts")
        # Le récit vit sur /research depuis la refonte produit du 2026-08-10 :
        # même chargement en deux temps, même page — déplacée, pas réécrite.
        cls.page = _lire("app", "research", "page.tsx")
        cls.recit = _lire("components", "recit", "recit.tsx")

    def test_les_trois_etats_sont_declares(self):
        for etat in ('etat: "presente"', 'etat: "absente"', 'etat: "en_erreur"'):
            with self.subTest(etat=etat):
                self.assertIn(etat, self.types)

    def test_un_404_devient_absente_et_non_une_erreur(self):
        """L'API renvoie 404 avec la commande à lancer quand une analyse n'a
        pas été produite. C'est un état NORMAL du projet."""
        self.assertIn("reponse.status === 404", self.api)
        self.assertIn('etat: "absente"', self.api)

    def test_un_corps_non_json_accuse_lapi_arretee_pas_la_reponse(self):
        """**Constaté sur un poste réel, pas en relecture.**

        Quand l'API n'est pas lancée, `fetch` sur `/backend/*` RÉUSSIT : c'est
        Next qui répond sa page « Internal Server Error » en texte brut, donc
        la branche « API injoignable » du `catch` réseau n'est jamais
        atteinte. L'ancienne formulation — « Réponse illisible (HTTP 500) » —
        accusait la réponse, et l'utilisateur a suivi le conseil affiché en
        relançant la chaîne d'agents : une recherche de panne dans les
        données, pour un serveur simplement absent.

        Le diagnostic est sûr parce qu'un corps non-JSON ne peut PAS venir de
        l'API : toutes ses réponses, les 500 compris, portent l'enveloppe
        JSON `{"error": ...}` (`ReponseJSON`, `allow_nan=False`). Un corps
        illisible sur `/backend/*` signe donc la réécriture qui n'a trouvé
        personne — et le message doit nommer CETTE cause, avec la commande qui
        la répare.
        """
        # Depuis la factorisation, le diagnostic vit dans `lireEnveloppe` — LE
        # lecteur unique de l'enveloppe — et les deux chemins l'empruntent
        # STRUCTURELLEMENT au lieu d'en porter chacun une copie. La première
        # version de ce test COMPTAIT la phrase dans les deux copies ; compter
        # est ce qu'on fait quand la structure ne garantit rien.
        sans_commentaires = re.sub(r"^\s*//.*$", " ", self.api, flags=re.MULTILINE)
        self.assertEqual(
            sans_commentaires.count("found nobody on port 8787"), 1,
            "Le diagnostic doit vivre à UN endroit : lireEnveloppe. Deux "
            "copies recommenceraient à diverger.")
        self.assertIn("async function lireEnveloppe", self.api)
        # ⚠️ On épingle l'USAGE du lecteur unique, pas la FORME de l'appel.
        # La version précédente cherchait `return lireEnveloppe<T>(reponse,
        # chemin)` mot pour mot ; elle a rougi le jour où `charger` a gagné un
        # réessai et gardé le résultat dans une variable — sur un code
        # parfaitement correct. Un test qui fige une tournure interdit la
        # refonte au lieu de protéger le contrat.
        corps = self.api.split("async function charger<T>")[1].split("\n}")[0]
        self.assertIn("lireEnveloppe<T>(reponse, chemin)", corps,
                      "`charger` n'emprunte plus le lecteur unique.")
        self.assertIn("lireEnveloppe<Recommandation>", self.api,
                      "`demanderRecommandation` n'emprunte plus le lecteur "
                      "unique.")
        self.assertIn("demarrer.sh", self.api,
                      "Le message doit porter la commande qui répare.")
        # L'interdiction se vérifie HORS commentaires elle aussi : le fichier
        # CITE la formulation fautive pour expliquer pourquoi elle est partie —
        # le droit de citer pour interdire, comme partout dans ce dépôt.
        self.assertNotIn(
            "Réponse illisible", sans_commentaires,
            "« Réponse illisible » est revenu dans le CODE : ce message "
            "accuse la réponse au lieu du serveur absent, et envoie chercher "
            "la panne dans les données.")

    def test_le_message_du_serveur_remonte_jusqua_lecran(self):
        """`_COMMANDE_POUR` porte la commande exacte. La remplacer par une
        phrase générique obligerait à aller la chercher dans le dépôt."""
        # Les deux messages traversent, mais plus depuis le même fichier :
        # `page.tsx` décide s'il y a de quoi raconter (donc lit `agents`), et
        # le récit affiche l'état du marché (donc lit `today`).
        self.assertIn("messageDe(data.agents)", self.page)
        self.assertIn("messageDe(data.today)", self.recit)

    def test_la_projection_de_lhorizon_traverse_jusqua_lecran(self):
        """`ProjectionHorizon` (TS) contre `projeter_lhorizon` (Python).

        Une clé renommée côté Python ne casse aucune compilation : le champ
        vaut `undefined`, le bloc « friction estimée » disparaît de l'écran,
        et l'horizon redevient exactement le curseur décoratif qu'il était —
        le défaut d'origine, silencieusement de retour.
        """
        import backend.recommendation as reco

        types_ts = _lire("lib", "types.ts")
        projection = reco.projeter_lhorizon(
            reco.UserProfile(capital=1000, horizon_jours=180), 0.5, 0.0015)
        self.assertEqual(_champs_declares(types_ts, "ProjectionHorizon"),
                         set(projection))
        for champ in projection["friction_estimee"]:
            with self.subTest(champ=champ):
                self.assertIn(champ, types_ts)

        atelier = _lire("components", "recommandation",
                        "atelier-recommandation.tsx")
        # Le coût de friction arrive POSITIF (une perte, comme la VaR) : le
        # signe moins est posé à l'affichage, et il doit l'être — un « + »
        # devant un coût se lirait comme un gain.
        self.assertIn("MINUS}${h.friction_estimee.cout_cumule_pct", atelier)
        # Et l'écran dit ce que l'horizon NE change PAS — c'est la question
        # qui a révélé le défaut.
        self.assertIn("does not change the allocation", _texte_affiche(atelier))

    def test_les_bornes_de_profil_sont_lues_sur_lapi_jamais_recopiees(self):
        """La réponse à « modéré, ça se base sur quoi ? » vient de
        `/api/profiles`, qui vient de `risk_guard.PROFILS`.

        Recopier 0,45 ou 0,65 dans le composant marcherait aujourd'hui et
        mentirait au premier ajustement d'une borne — sans erreur nulle part.
        """

        atelier = _lire("components", "recommandation",
                        "atelier-recommandation.tsx")
        self.assertIn('fetch("/backend/profiles")', atelier)
        self.assertIn("decrireLesBornes", atelier)

        # La phrase affichée est CALCULÉE depuis l'objet de l'API : chercher
        # « aucun nombre en dur » par sous-chaîne produirait des faux positifs
        # (0.9fr d'une grille CSS contient « 0.9 » — constaté). On épingle le
        # câblage réel : chaque borne affichée est lue sur le paramètre.
        debut = atelier.index("function decrireLesBornes")
        corps = atelier[debut:atelier.index("\n}", debut)]
        for champ in ("poids_max_par_actif_risque", "part_stablecoin_min",
                      "part_stablecoin_max", "volatilite_annualisee_max",
                      "nombre_effectif_actifs_min", "perte_max_scenario"):
            with self.subTest(champ=champ):
                self.assertIn(f"b.{champ}", corps,
                              "Cette borne n'est plus lue depuis l'API : "
                              "elle est soit absente, soit recopiée en dur.")

        types_ts = _lire("lib", "types.ts")
        self.assertEqual(
            _champs_declares(types_ts, "BornesProfil"),
            {"poids_max_par_actif_risque", "nombre_effectif_actifs_min",
             "part_stablecoin_min", "part_stablecoin_max",
             "volatilite_annualisee_max", "cvar_95_horizon_max",
             "perte_max_scenario"},
            "BornesProfil doit refléter ce que _serve_profiles produit.")

    def test_la_fenetre_destimation_nest_plus_confondue_avec_lhorizon(self):
        """« fenêtre 181 j » sous une volatilité laissait croire que ce nombre
        devait suivre l'horizon de détention — question posée, à raison. Le
        libellé doit dire ce que c'est : de l'HISTORIQUE d'estimation."""
        atelier = _lire("components", "recommandation",
                        "atelier-recommandation.tsx")
        self.assertIn("estimated over ${risque.fenetre.jours} d of history",
                      atelier)
        ui = _lire("components", "ui", "index.tsx")
        self.assertIn("fenetreEstimation", ui)
        self.assertIn("the horizon says how far ahead we project", ui)

    def test_lenis_observe_le_body_pas_le_documentElement(self):
        """La molette doit suivre la CROISSANCE de la page.

        Mesuré au navigateur, molette réelle : sur cette page, la boîte de
        `<html>` fait la hauteur de l'écran et ne grandit jamais — c'est
        `body` qui porte les ~46 000 px du récit. Le `ResizeObserver` que
        Lenis pose par défaut sur `documentElement` ne tire donc JAMAIS
        (zéro déclenchement sur une croissance de 620 px), sa limite de
        défilement date du chargement, et toute section apparue après —
        le journal des agents, précisément — devient inaccessible à la
        molette pendant que la sélection de texte, native, y descend.

        `content: document.body` répare ; le retirer ferait revenir le
        défaut sans casser ni compilation ni aucun autre test.
        """
        lenis = _lire("components", "scroll", "lenis-provider.tsx")
        # Sur la source SANS commentaires : le commentaire qui justifie ce
        # choix cite la ligne qu'il justifie, et chercher dans le brut la
        # trouverait là même une fois le code retiré. Vérifié par mutation —
        # la première version de ce test survivait exactement à ça.
        self.assertIn("content: document.body", _texte_affiche(lenis))

    def test_les_analyses_ne_bloquent_pas_laffichage_du_recit(self):
        """Une page qui refuse de s'afficher parce qu'une moitié manque est
        inutilisable pendant tout le développement."""
        self.assertIn("fetchAnalyses()", self.page)
        # Le récit est rendu à partir de `data`, jamais conditionné à
        # `analyses` : les quatre scènes d'analyse sont montées séparément.
        self.assertIn("if (!data) return <BootScreen />", self.page)
        self.assertNotIn("if (!analyses) return", self.page)


class TestChargementEnDeuxTemps(unittest.TestCase):
    """Le récit s'affiche en millisecondes ; le marché du jour ARRIVE (P2-1).

    Le défaut corrigé : `fetchDashboardData` joignait `/backend/today` — la
    seule ressource qui interroge Binance, Kraken et CoinGecko, donc plusieurs
    secondes — aux trois fichiers JSON servis instantanément, dans un même
    `Promise.all`. Toute la page attendait la seule ressource lente, alors
    que le récit complet est servable sans elle.
    """

    @classmethod
    def setUpClass(cls):
        cls.api = _lire("lib", "api.ts")
        # Le récit vit sur /research depuis la refonte produit du 2026-08-10 :
        # même chargement en deux temps, même page — déplacée, pas réécrite.
        cls.page = _lire("app", "research", "page.tsx")
        cls.accueil = _lire("components", "scroll", "accueil-scene.tsx")

    def test_le_socle_du_recit_ne_charge_pas_today(self):
        debut = self.api.index("export async function fetchRecitData")
        # Hors commentaires : le bloc CITE `/backend/today` pour expliquer
        # pourquoi il ne le charge pas — le droit de citer pour interdire.
        bloc = re.sub(r"^\s*//.*$", " ",
                      self.api[debut:self.api.index("\n}", debut)],
                      flags=re.MULTILINE)
        self.assertNotIn(
            "/backend/today", bloc,
            "`/backend/today` est revenu dans le chargement du récit : la "
            "page entière attendra de nouveau plusieurs secondes de réseau "
            "pour des scènes servables depuis des fichiers.")
        for rapide in ("/backend/agents", "/backend/results", "/backend/robustness"):
            self.assertIn(rapide, bloc)

    def test_today_a_son_propre_chargement_et_la_page_appelle_les_deux(self):
        self.assertIn("export function fetchToday", self.api)
        self.assertIn("fetchRecitData()", self.page)
        self.assertIn("fetchToday()", self.page)

    def test_lattente_nest_pas_affichee_comme_une_panne(self):
        """Pendant le recalcul, `today` vaut `null` SANS message d'erreur.
        L'accueil doit dire « recalcul en cours » — pas « l'API n'a pas
        répondu », qui enverrait vérifier un serveur en parfaite santé."""
        self.assertIn("marcheEnCours", self.accueil)
        texte = _texte_affiche(self.accueil)
        self.assertIn("Recalculating", texte)
        # La troisième branche — l'échec — ne SUPPOSE plus la cause. L'audit
        # navigateur du 2026-08-05 a montré l'API en train de répondre un 500
        # dont le message nommait la cause exacte (clé CoinGecko absente),
        # pendant que l'écran affirmait « l'API n'a pas répondu ». Le titre
        # est neutre ; la cause vient du serveur via `messageMarche`.
        self.assertIn("The exact cause, as the server gave it", texte)
        self.assertNotIn("The local API did not answer", texte,
                         "Ce titre statique accuse un serveur qui a peut-être "
                         "parfaitement répondu — la cause doit venir de lui.")


class TestAtelierReactif(unittest.TestCase):
    """La refonte de l'atelier : préréglages, recalcul, comparaison.

    Trois comportements, et le deuxième porte un vrai bug potentiel : depuis
    que changer de profil relance le calcul tout seul, deux réponses peuvent
    se croiser — sans garde, la plus LENTE écraserait la plus récente et
    l'écran montrerait la répartition d'un profil déjà quitté, sans erreur.
    """

    @classmethod
    def setUpClass(cls):
        cls.atelier = _lire("components", "recommandation",
                            "atelier-recommandation.tsx")

    def test_les_prereglages_existent_et_demandent_apres_le_rendu(self):
        self.assertIn("PREREGLAGES_CAPITAL", self.atelier)
        # Le piège épinglé : demander dans le onClick capturerait l'ANCIEN
        # capital (l'état React n'est à jour qu'au rendu suivant), et l'écran
        # afficherait la répartition du montant précédent sous le nouveau.
        self.assertIn("demandePreregleeRef", self.atelier)

    def test_les_reponses_perimees_ne_touchent_pas_lecran(self):
        self.assertIn("requeteCourante", self.atelier)
        self.assertIn("numero === requeteCourante.current", self.atelier)

    def test_le_recalcul_suit_profil_et_horizon_mais_pas_la_frappe(self):
        """Recalculer pendant qu'on tape un montant enverrait des requêtes
        sur des états intermédiaires (« 1 », « 10 », « 100 »)."""
        self.assertIn("}, [profil, horizon]);", self.atelier)
        self.assertIn("demanderRef", self.atelier)

    def test_la_comparaison_est_sequentielle_et_se_perime(self):
        """Séquentielle : les trois recalculs partagent l'instantané de marché
        que la première requête met en cache — en parallèle, chacune raterait
        le cache et paierait son aller-retour vers Binance et Kraken.
        Périmable : un capital ou un horizon qui change efface la comparaison,
        sinon trois colonnes calculées sur un ancien réglage resteraient
        affichées sous un formulaire qui en montre un autre."""
        debut = self.atelier.index("const comparer = useCallback")
        fin = self.atelier.index("\n  }, [capital, horizon, prefs]);", debut)
        bloc = self.atelier[debut:fin]
        self.assertIn("for (const p of PROFILS)", bloc)
        self.assertIn("await demanderRecommandation", bloc)
        self.assertNotIn("Promise.all", bloc)
        # ⚠️ `prefs` est dans les dépendances depuis que la comparaison porte
        # les contraintes de l'utilisateur. L'omettre figerait la fermeture sur
        # les préférences du montage : les trois colonnes seraient calculées
        # avec des règles que l'écran a cessé d'afficher, sans erreur nulle
        # part. La péremption sur capital/horizon reste, elle, la raison
        # d'origine de ce test.
        self.assertIn("setComparaison(null);\n  }, [capital, horizon, prefs]);",
                      self.atelier)

    def test_la_comparaison_respecte_les_conventions_de_lecran(self):
        """La VaR est une PERTE : signe posé à l'affichage, et rien — jamais
        un zéro — quand le rapport de risque est dégradé."""
        debut = self.atelier.index("function Comparaison")
        bloc = self.atelier[debut:]
        self.assertIn("risqueEstDisponible", bloc)
        self.assertIn("MINUS", bloc)
        self.assertIn("Math.abs", bloc)


class TestNavigationDuRecit(unittest.TestCase):
    """Le sommaire MÈNE, les raccourcis existent, et tout passe par Lenis.

    Deux modes de panne visés, aucun ne lève d'erreur :

    - une ancre du sommaire qui ne résout vers aucun `id` rendu : le clic ne
      fait RIEN, et l'utilisateur conclut que le sommaire est décoratif ;
    - un déplacement par `scrollIntoView` : il marche à l'œil, puis la page
      saute en arrière au coup de molette suivant, parce que Lenis tient sa
      propre position cible — le piège déjà payé sur la salle des agents.
    """

    @classmethod
    def setUpClass(cls):
        cls.chapitres = _lire("lib", "chapitres.ts")
        cls.accueil = _lire("components", "scroll", "accueil-scene.tsx")
        cls.raccourcis = _lire("components", "ui", "raccourcis.tsx")
        cls.rendu = (
            _lire("components", "recit", "recit.tsx")
            + _lire("components", "recommandation", "atelier-recommandation.tsx")
            + _lire("components", "agents", "salle-des-agents.tsx"))

    def test_chaque_ancre_du_sommaire_resout_vers_un_id_rendu(self):
        """⚠ Les ancres ne doivent JAMAIS viser une carte de chapitre : les
        cartes ne se montent que si les trois images de synthèse se décodent,
        donc leurs `id` n'existent pas sur un clone frais — le sommaire serait
        cliquable chez l'auteur et mort partout ailleurs."""
        # Le fichier porte DEUX listes depuis le 2026-08-10 : les six
        # chapitres du sommaire d'accueil, et le sommaire détaillé du récit
        # (`NAVIGATEUR_RECHERCHE`, dix-sept sujets, testé chez lui dans
        # `test_produit_web`). On ne lit ici que la PREMIÈRE — sans cette
        # découpe, le compte de six deviendrait vingt-trois et le test
        # échouerait sur une addition parfaitement voulue.
        bloc_chapitres = self.chapitres[:self.chapitres.index(
            "NAVIGATEUR_RECHERCHE")]
        ancres = re.findall(r'ancre: "([a-z-]+)"', bloc_chapitres)
        self.assertEqual(len(ancres), 6, "Six chapitres, six ancres.")
        for ancre in ancres:
            with self.subTest(ancre=ancre):
                self.assertNotIn("chapitre", ancre)
                self.assertIn(f'id="{ancre}"', self.rendu,
                              f"L'ancre `{ancre}` ne résout vers aucun id : "
                              "le clic ne fera rien, sans erreur.")

    def test_les_raccourcis_menent_aux_deux_ecrans_interactifs(self):
        """Deux liens, pas six : seuls les écrans où l'on AGIT méritent un
        accès permanent — un sommaire flottant complet doublerait celui de
        l'accueil et transformerait le récit en site à onglets."""
        self.assertIn('"#atelier"', self.raccourcis)
        self.assertIn('"#salle-des-agents"', self.raccourcis)
        self.assertIn("<RaccourcisFlottants", _lire("components", "recit", "recit.tsx"),
                      "Le composant existe mais n'est plus RENDU.")

    def test_tout_deplacement_passe_par_lenis(self):
        # Hors commentaires (`_code`) : ces fichiers CITENT `scrollIntoView`
        # pour expliquer pourquoi ils ne l'emploient pas — le droit de citer
        # pour interdire, vérifié sur le code seul.
        for nom, source in (("accueil", self.accueil),
                            ("raccourcis", self.raccourcis),
                            ("today-scene", _lire("components", "scroll", "today-scene.tsx"))):
            with self.subTest(fichier=nom):
                self.assertNotIn("scrollIntoView", _code(source))
        self.assertIn("useLenis", self.accueil)
        self.assertIn("useLenis", self.raccourcis)

    def test_sous_mouvement_reduit_les_liens_restent_vivants(self):
        """Sous `prefers-reduced-motion`, Lenis n'est PAS monté (voulu :
        l'inertie est une cause directe de nausée pour certaines personnes) et
        `useLenis()` rend `null`. Un appelant écrit `lenis?.scrollTo(...)` ne
        fait alors RIEN : le sommaire, les raccourcis et le lien des horloges
        étaient des liens MORTS pour exactement les utilisateurs qui ont
        demandé moins de mouvement — une pénalité, pas un respect de leur
        préférence. Tout déplacement passe donc par `allerA`, dont le repli
        est un saut natif sans animation — le comportement correct dans ce
        cas, pas un pis-aller."""
        provider = _code(_lire("components", "scroll", "lenis-provider.tsx"))
        self.assertIn("export function allerA", provider)
        self.assertIn(
            "window.scrollTo", provider,
            "Le repli natif a disparu d'`allerA` : sans lui, la fonction "
            "redevient un `lenis?.scrollTo` déguisé et les liens meurent "
            "sous mouvement réduit.")
        for nom, source in (("accueil", self.accueil),
                            ("raccourcis", self.raccourcis),
                            ("today-scene", _lire("components", "scroll", "today-scene.tsx"))):
            with self.subTest(fichier=nom):
                propre = _code(source)
                self.assertIn(
                    "allerA(lenis", propre,
                    "Ce composant ne passe plus par `allerA` : sous "
                    "mouvement réduit, son lien ne fera rien — sans erreur.")
                self.assertNotIn("lenis?.scrollTo", propre)

    def test_le_seuil_des_raccourcis_lit_des_pixels_pas_une_progression(self):
        """La page GRANDIT après le premier rendu (les analyses ajoutent
        quatre scènes) : toute fenêtre liée à la hauteur TOTALE se périme —
        c'est le piège qui a rendu le pied de page invisible. `scrollY` en
        pixels absolus n'en dépend pas."""
        self.assertIn("scrollY", self.raccourcis)
        self.assertNotIn("scrollYProgress", self.raccourcis)

    def test_le_sommaire_invisible_ne_capte_pas_les_clics(self):
        """Les trois panneaux de l'accueil sont empilés en absolu et le
        sommaire est peint en dernier : depuis qu'il porte des boutons,
        invisible il capturerait les clics au-dessus du premier écran."""
        self.assertIn("pointerEvents: sommaireCliquable", self.accueil)

    def test_les_deux_horloges_sont_expliquees_au_point_de_confusion(self):
        """Constaté par l'AUTEUR du projet : « les calculs sont à jour mais
        les vues ne le sont pas, je ne comprends pas ». Deux dates côte à côte
        sans la raison de leur écart se lisent comme un bug. La phrase doit
        dire l'asymétrie de coût ET offrir l'action."""
        texte = _texte_affiche(_lire("components", "scroll", "today-scene.tsx"))
        # Traduit avec l'écran ; les trois pièces protégées sont les mêmes —
        # « c'est voulu », le coût nul du marché, et l'ACTION vers les agents.
        self.assertIn("that is intended", texte)
        self.assertIn("costs no model call", texte)
        self.assertIn("agent room", texte)


class TestMetadonneesDuSite(unittest.TestCase):
    """La description du `layout` est la phrase que les moteurs de recherche
    et les aperçus de lien montrent — le premier contact avec le projet,
    avant tout écran. Elle a dit « allocation par agents IA » : la
    formulation exacte que le principe n°4 interdit partout ailleurs. Si
    cette phrase-là fait allouer l'IA, tout le site dément son propre aperçu
    de lien — et aucun autre contrôle ne lit les métadonnées, qui ne sont pas
    du texte affiché par un composant."""

    def test_la_description_ne_fait_pas_allouer_lia(self):
        source = _lire("app", "layout.tsx")
        m = re.search(r'const DESCRIPTION\s*=\s*\n?\s*"([^"]+)"', source)
        self.assertIsNotNone(m, "La description a disparu du layout.")
        description = m.group(1)
        # Traduite avec la page. Les formulations interdites le sont dans les
        # DEUX langues : l'ancienne pour qu'elle ne revienne pas par copie
        # d'un état antérieur, l'anglaise parce que c'est celle qu'un lecteur
        # verrait aujourd'hui.
        for interdit in ("par agents", "par l'IA", "par IA",
                         "allocation by agents", "allocated by AI",
                         "AI-allocated"):
            self.assertNotIn(interdit, description)
        # Les deux rôles, dans le bon sens : les agents produisent des VUES,
        # Black-Litterman produit les POIDS.
        self.assertIn("views", description)
        self.assertIn("Black-Litterman", description)
        self.assertIn("weights", description)

    def test_les_TROIS_emplacements_servent_la_MEME_description(self):
        """⚠️ Contrôle rendu nécessaire par l'arrivée de l'aperçu de lien.

        La description alimente désormais trois emplacements — la balise
        `description`, Open Graph et la carte Twitter. Le contrôle
        ci-dessus n'en lit qu'UN : une seconde description écrite en dur dans
        le bloc `openGraph` échapperait donc à la règle du principe n°4, et
        ce serait précisément celle qu'une messagerie afficherait.

        On exige donc qu'aucune description LITTÉRALE ne subsiste : les trois
        emplacements citent la constante.
        """
        source = _lire("app", "layout.tsx")
        code = re.sub(r"/\*.*?\*/", " ", source, flags=re.DOTALL)
        code = re.sub(r"^\s*//.*$", " ", code, flags=re.MULTILINE)
        emplacements = re.findall(r"description:\s*(\S+)", code)
        self.assertEqual(len(emplacements), 3,
                         f"3 emplacements attendus, {len(emplacements)} trouvés.")
        for valeur in emplacements:
            with self.subTest(valeur=valeur):
                self.assertTrue(valeur.startswith("DESCRIPTION"),
                                f"Description écrite en dur : {valeur}")


class TestMouvementReduit(unittest.TestCase):
    """`prefers-reduced-motion` est une préférence SYSTÈME, pas un réglage du
    site : la personne l'a posée avant d'arriver, souvent parce que le
    mouvement la rend malade. Trois couches doivent la respecter, chacune la
    sienne — et aucune ne couvre les deux autres :

    - le CSS global neutralise les animations et transitions déclaratives ;
    - Lenis ne se monte pas — l'inertie est le mouvement le plus enveloppant
      de la page, elle toucherait chaque coup de molette ;
    - les cartes de chapitre coupent leurs tuiles 3D elles-mêmes : les
      transformations pilotées par le défilement sont des styles EN LIGNE
      recalculés par Motion, que ni le CSS ni l'absence de Lenis n'atteignent.

    Le quatrième morceau — les liens qui restent vivants quand Lenis est
    absent — est tenu par `TestNavigationDuRecit`.
    """

    def test_le_css_global_neutralise_les_animations_declaratives(self):
        self.assertIn("@media (prefers-reduced-motion: reduce)",
                      _lire("app", "globals.css"))

    def test_lenis_ne_se_monte_pas_sous_mouvement_reduit(self):
        provider = _code(_lire("components", "scroll", "lenis-provider.tsx"))
        self.assertIn('matchMedia("(prefers-reduced-motion: reduce)")',
                      provider,
                      "Le provider ne consulte plus la préférence : Lenis "
                      "imposerait son inertie à qui a demandé le contraire.")

    def test_les_cartes_coupent_leurs_tuiles_3d(self):
        """Le bloc CSS ne peut PAS couvrir ce cas : la dislocation en tuiles
        fuyant en profondeur est faite de transformations en ligne recalculées
        par Motion au fil du défilement — aucune `animation` ni `transition`
        CSS n'y participe. La carte lit donc la préférence elle-même."""
        source = _code(_lire("components", "scroll", "sequence-cinematique.tsx"))
        self.assertIn("useReducedMotion", source)
        # La condition de MONTAGE des tuiles, pas une occurrence quelconque :
        # `!mouvementReduit` apparaît aussi dans la branche « révélation », et
        # une première version de ce test s'en contentait — la mutation qui
        # retire la garde des seules tuiles passait alors sans bruit.
        en_tuiles = re.search(r"const enTuiles = (.+);", source)
        self.assertIsNotNone(en_tuiles, "La condition `enTuiles` a disparu.")
        self.assertIn(
            "!mouvementReduit", en_tuiles.group(1),
            "Les tuiles 3D ne consultent plus la préférence : la dislocation "
            "jouerait pour exactement les utilisateurs qui ont demandé moins "
            "de mouvement.")


class TestOuvertureCinematique(unittest.TestCase):
    """L'habillage doit rester de l'habillage.

    La scène « Ouverture » est la seule du site qui n'affiche aucune donnée :
    trois images de synthèse montées au défilement. C'est précisément ce qui
    la rend dangereuse. Posée entre des graphiques mesurés, une image de
    synthèse portant un chiffre serait lue comme une visualisation de
    résultats, et cette confusion coûterait la crédibilité de tout le reste —
    pas seulement celle de la scène.

    Les trois contrôles ci-dessous couvrent les trois façons dont ça peut
    déraper : afficher un chiffre, perdre la mention, ou rendre la scène
    obligatoire alors que les images ne sont pas dans le dépôt.
    """

    @classmethod
    def setUpClass(cls):
        cls.source = _lire("components", "scroll", "sequence-cinematique.tsx")
        cls.recit = _lire("components", "recit", "recit.tsx")

    #: Balises de texte que la carte n'a AUCUNE raison d'employer. Le contrôle
    #: des chiffres ne lit que `<p>` et `<h2>` ; l'une de celles-ci ouvrirait
    #: un chemin de texte non contrôlé.
    BALISES_INTERDITES = ("<span", "<h1", "<h3", "<strong", "<li", "<td",
                          "<button")

    def test_la_carte_naffiche_AUCUN_chiffre_de_son_cru(self):
        """Un pourcentage sur une image de synthèse serait pris pour un
        résultat, et rien à l'écran ne dirait le contraire.

        Deux précautions rendent le contrôle honnête :

        - on lit les BALISES DE TEXTE, pas la source entière. Le fichier est
          plein de nombres parfaitement légitimes — bornes d'animation, degrés
          de rotation, taille de la grille — et les chercher dans le code ne
          prouverait rien ;
        - on retire les INTERPOLATIONS. Le titre et la ligne de contexte
          viennent de `lib/chapitres.ts`, où « 31 périodes, neuf stratégies »
          est vérifié à sa source et déjà affiché par le sommaire de
          l'accueil. Ce qu'on interdit, c'est un chiffre que la CARTE
          inventerait — et le numéro de chapitre, lui, est calculé, donc il ne
          peut pas mentir sur une mesure.
        """
        textes = re.findall(
            r"<(?:motion\.)?(?:p|h2)\b[^>]*>(.*?)</(?:motion\.)?(?:p|h2)>",
            self.source, re.DOTALL,
        )
        self.assertGreaterEqual(
            len(textes), 3,
            "Numéro, titre, contexte et mention : moins de trois blocs "
            "signifie que l'extraction est cassée, donc que ce test ne "
            "protège plus rien.",
        )
        for brut in textes:
            litteral = re.sub(r"\{[^{}]*\}", "", brut).strip()
            with self.subTest(texte=litteral or "(interpolation seule)"):
                self.assertNotRegex(
                    litteral, r"\d",
                    "La carte est de l'habillage : elle n'invente aucun "
                    "chiffre. Un nombre écrit ici serait lu comme une mesure "
                    "du projet.",
                )
                self.assertNotIn("%", litteral)

        for balise in self.BALISES_INTERDITES:
            with self.subTest(balise=balise):
                self.assertNotIn(
                    balise, self.source,
                    "Le contrôle des chiffres ne lit que <p> et <h2> : une "
                    "autre balise de texte le contournerait.",
                )

    def test_la_mention_est_RENDUE_pas_seulement_definie(self):
        """Définir `Mention` ne l'affiche pas.

        Et elle n'est pas négociable : une image de synthèse posée entre des
        graphiques mesurés se lit comme une visualisation de résultats si rien
        ne dit le contraire.
        """
        self.assertIn("<Mention opacity=", self.source)
        self.assertIn("illustration, no data", self.source)

    def test_la_carte_nexiste_QUE_si_les_images_sont_la(self):
        """Les trois plans ne sont pas versionnés.

        Un clone frais du dépôt — et la CI — n'a pas ces fichiers. Si les
        cartes se montaient quand même, elles feraient défiler trois écrans de
        noir au milieu du récit, et le site n'aurait l'air cassé que pour ceux
        qui ne l'ont pas construit.
        """
        self.assertIn("usePlansCinematiques()", self.recit)
        self.assertIn("if (!plans) return null;", self.recit)
        # Tout ou rien : deux plans sur trois donnent un montage amputé, ce
        # qui est pire que pas de montage.
        self.assertIn("tout ou rien", self.source)

    def test_les_titres_de_chapitre_ont_UNE_seule_source(self):
        """Le sommaire de l'accueil et les cartes doivent dire la même chose.

        Ils affichent les mêmes six titres. Deux copies d'une liste finissent
        par diverger, et la divergence serait ici particulièrement méchante :
        le sommaire annoncerait « Le backtest rejoué » et le chapitre
        s'ouvrirait sur un autre titre, sans qu'aucune compilation ni aucun
        autre test ne bronche.
        """
        accueil = _lire("components", "scroll", "accueil-scene.tsx")
        for fichier, source in (("accueil-scene.tsx", accueil),
                                ("sequence-cinematique.tsx", self.source)):
            with self.subTest(fichier=fichier):
                self.assertIn('from "@/lib/chapitres"', source)
                # Une liste locale rouvrirait exactement le défaut.
                self.assertNotIn("const ETAPES", source)

        chapitres = _lire("lib", "chapitres.ts")
        titres = re.findall(r'titre:\s*"([^"]+)"', chapitres)
        self.assertEqual(len(titres), 6, "Le récit annonce « Six temps ».")

        # Les cartes illustrent des chapitres qui EXISTENT. Un index hors
        # liste ne casse pas la compilation — TypeScript indexe un tableau
        # sans contrôle de borne — mais rend `undefined` au moment du rendu.
        index = [int(i) for i in re.findall(r"index:\s*(\d+)", chapitres)]
        self.assertEqual(len(index), 3, "Trois cartes, pas six : une image "
                                        "devant chaque chapitre ferait du "
                                        "récit un diaporama.")
        for i in index:
            self.assertLess(i, len(titres))

    def test_les_fenetres_de_defilement_restent_dans_zero_un(self):
        """La panne qui emporte TOUTE la page, pas seulement cette scène.

        Motion lève « Offsets must be null or in the range [0,1] » — ou
        « monotonically non-decreasing » — et l'exception empêche Lenis de
        s'initialiser : la page s'affiche et reste figée, sans message. Le
        contrôle porte sur toutes les scènes, pas seulement l'ouverture : la
        règle est la même partout et le coût d'un oubli est identique.
        """
        dossier = os.path.join(WEB, "components", "scroll")
        vus = 0
        for nom in sorted(os.listdir(dossier)):
            if not nom.endswith(".tsx"):
                continue
            with open(os.path.join(dossier, nom), encoding="utf-8") as f:
                source = f.read()
            # Uniquement les fenêtres posées sur `progress` lui-même : c'est
            # là que [0,1] est une obligation. Les valeurs dérivées ont leurs
            # propres bornes, documentées sur place.
            for brut in re.findall(r"useTransform\(\s*progress\s*,\s*\[([^\]]*)\]",
                                   source):
                if not re.fullmatch(r"[\d\s.,]+", brut):
                    continue  # bornes calculées : `borne()` et `fenetreDeFondu`
                bornes = [float(x) for x in brut.split(",")]
                vus += 1
                with self.subTest(fichier=nom, bornes=bornes):
                    self.assertTrue(all(0.0 <= b <= 1.0 for b in bornes))
                    self.assertEqual(bornes, sorted(bornes),
                                     "Bornes décroissantes : Motion refuse et "
                                     "la page entière cesse de défiler.")
        self.assertGreater(vus, 20, "Aucune fenêtre lue : l'extraction est "
                                    "cassée, donc le test ne protège plus rien.")

    def test_lindicateur_de_defilement_seteint_pour_de_bon(self):
        """Le défaut de RÉAPPARITION, sur la primitive partagée.

        Au-delà de sa dernière borne, une fenêtre cesse de s'appliquer et la
        propriété retombe sur sa valeur de base. `ScrollCue` n'a pas de classe
        `opacity-0` — c'est un élément visible au repos, c'est tout son rôle —
        donc une fenêtre `[0, 0.12]` le rallumait à pleine opacité pour le
        reste de la scène. Le mot « défiler » réapparaissait par-dessus la
        scène suivante ; invisible tant qu'une image pleine largeur le
        recouvrait, flagrant dès qu'une carte de chapitre a cessé de le faire.

        Le contrôle vise CETTE primitive et pas toutes les fenêtres du site :
        partout ailleurs le motif du projet est une base `opacity-0`, et la
        retombée y est alors inoffensive. Une règle générale produirait des
        dizaines de faux positifs — vérifié, elle en produisait.
        """
        source = _lire("components", "scroll", "stage.tsx")
        corps = source[source.index("export function ScrollCue") :]
        fenetre = re.search(r"useTransform\(\s*progress\s*,\s*\[([^\]]*)\]", corps)
        self.assertIsNotNone(fenetre, "ScrollCue n'anime plus son opacité au "
                                      "défilement : ce test ne protège plus rien.")
        bornes = [float(x) for x in fenetre.group(1).split(",")]
        self.assertEqual(
            bornes[-1], 1.0,
            "La fenêtre d'opacité de ScrollCue doit finir à 1, sinon "
            "l'indicateur se rallume au-delà de sa dernière borne.")


class TestSaisieDuMontant(unittest.TestCase):
    """`analyserMontant` — la seule règle de lecture d'un montant en euros.

    **Le défaut visé ne produit aucune erreur.** Le champ acceptait la
    convention française (`.replace(",", ".")`). Depuis que la page est en
    anglais, un visiteur qui tape `5,000` veut cinq mille : cette règle lui
    aurait calculé, sans un message nulle part, une répartition de 5 € — sur
    le seul écran du projet qui sort un montant en euros.

    Le test rejoue la règle EN PYTHON depuis les cas qu'elle doit trancher.
    Il ne peut pas exécuter le TypeScript sans ajouter un moteur JS au dépôt,
    donc il épingle les deux choses qu'une réécriture casserait en silence :
    la forme du motif de groupes, et le refus explicite de toute virgule
    résiduelle. Les deux ensemble suffisent — l'un sans l'autre laisserait
    passer `1,23` lu comme `123`.
    """

    @classmethod
    def setUpClass(cls):
        source = _lire("components", "ui", "index.tsx")
        debut = source.index("export function analyserMontant")
        cls.corps = source[debut : source.index("\n}", debut)]

    def test_la_virgule_decimale_francaise_nest_plus_convertie(self):
        """`.replace(",", ".")` de retour = « 2500,50 » devient 2500.5 sur une
        page anglaise, où la virgule groupe les milliers. La règle doit
        REFUSER l'ambiguïté, pas la trancher."""
        self.assertNotIn('.replace(",", ".")', self.corps,
                         "La conversion française est revenue : « 5,000 » "
                         "serait lu 5 sur une page anglaise.")

    def test_les_groupes_de_milliers_anglais_sont_reconnus_en_entier(self):
        """Le motif est ancré des DEUX côtés. Sans `^` et `$`, « 1,23 »
        contient un groupe valide quelque part et deviendrait 123."""
        self.assertIn(r"/^\d{1,3}(,\d{3})+(\.\d+)?$/", self.corps,
                      "Le motif des groupes de milliers a changé de forme : "
                      "vérifier qu'il reste ancré, sinon « 1,23 » passe "
                      "pour 123.")

    def test_toute_virgule_restante_invalide_la_saisie(self):
        """Le filet : ce qui n'est pas un groupe anglais bien formé et porte
        encore une virgule est REFUSÉ. Le champ se marque invalide et le
        bouton se désactive — visible, contrairement à un montant faux."""
        self.assertIn('if (nettoye.includes(",")) return null;', self.corps)

    def test_latelier_relit_le_montant_avec_la_MEME_regle(self):
        """Deux analyses du même texte finiraient par accepter à l'écran ce
        que l'envoi refuse, ou l'inverse."""
        atelier = _lire("components", "recommandation",
                        "atelier-recommandation.tsx")
        self.assertIn("analyserMontant(capital)", atelier)
        self.assertNotIn("Number(capital)", atelier,
                         "L'atelier relit le montant avec sa propre règle.")



class TestLeContratDeSaisieInvalide(unittest.TestCase):
    """« Rouge, mais quand même envoyé » — le mauvais contrat, corrigé.

    Signalé à l'usage. Le contrat attendu tient en trois temps, et les trois
    doivent être vrais EN MÊME TEMPS :

        saisie invalide → message visible → envoi éteint

    Un seul des trois qui manque suffit à casser la promesse. Le site
    éteignait bien son bouton, mais la touche Entrée envoyait quand même —
    deux chemins d'envoi qui se comportaient différemment pour la même valeur.

    La validation du serveur reste l'autorité : ceci évite un aller-retour
    pour une faute visible localement, ça ne la remplace pas.
    """

    @classmethod
    def setUpClass(cls):
        cls.atelier = _lire("components", "recommandation",
                            "atelier-recommandation.tsx")
        cls.ui = _lire("components", "ui", "index.tsx")

    def test_entree_et_le_bouton_se_comportent_pareil_sur_le_site(self):
        """⚠️ Le contrat, jamais la TOURNURE.

        La seconde assertion figeait `disabled={enCours || !montantValide}`
        mot pour mot ; elle a rougi le jour où le bouton a gagné une
        troisième raison légitime de rester désarmé (la lecture des
        préférences en cours), sur du code strictement meilleur. Un test qui
        épingle une expression interdit la refonte au lieu de protéger le
        contrat — le dépôt l'a déjà payé sur `charger`.

        Ce qui doit être vrai : Entrée n'envoie rien que le bouton refuse, et
        le bouton reste désarmé sur un montant invalide comme pendant un
        calcul.
        """
        self.assertIn("onSubmit={montantValide ? demander : undefined}", self.atelier,
                      "Entrée envoie encore une saisie que le bouton refuse.")
        # La garde du bouton, quelles que soient ses AUTRES raisons de l'être.
        m = re.search(r"disabled=\{([^}]*)\}", self.atelier)
        self.assertIsNotNone(m, "Le bouton principal n'a plus de garde.")
        garde = m.group(1)
        for morceau in ("enCours", "!montantValide"):
            with self.subTest(morceau=morceau):
                self.assertIn(morceau, garde)

    def test_le_site_dit_CE_QUI_ne_va_pas(self):
        """`invalide` colore, il n'explique pas. Sur le seul écran qui sort un
        montant en euros, une bordure rouge sans phrase laisse deviner."""
        self.assertIn("erreur={", self.atelier)
        self.assertIn("erreur?: string | null;", self.ui)
        self.assertIn('role="alert"', self.ui)



if __name__ == "__main__":
    unittest.main()
