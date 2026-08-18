"""Ce qui fait qu'une collecte de trois jours aboutit — ou pas.

Ce fichier n'existe pas pour vérifier des calculs. Il existe parce que la
campagne du bras C coûte deux à trois jours de quota Groq, et que **chacun des
défauts épinglés ici l'aurait fait échouer en silence ou en pure perte.**

Quatre familles, dans l'ordre où elles frappent :

1. **La chaîne ne démarrait pas.** `progress` était appelé 24 fois dans
   `agents/graph.py` sans jamais y être importé. Le premier nœud levait
   `NameError`, à chaque période, sans consommer un seul jeton — et les
   576 tests passaient, parce qu'aucun n'appelait `build_agents_graph`.
   Le contrôle ci-dessous ne cherche pas ce nom-là : il vérifie que **tout**
   nom global du paquet se résout, donc il attrape la classe entière.

2. **Les réessais se payaient au mauvais endroit.** Un budget unique de huit
   tentatives traitait pareillement un 429 (attendre marche) et un format
   refusé (attendre ne sert à rien). Deux budgets séparés maintenant.

3. **Une période perdue arrêtait la session.** Un `break` sur toute exception,
   et comme la reprise repart de la première période manquante, la période
   fautive devenait un mur permanent : le lendemain elle échouait à nouveau,
   avant les trente autres.

4. **Le résultat n'était pas vérifiable avant d'être commité.** D'où le
   dry-run de second niveau, qui rejoue chaque allocation depuis les seules
   entrées stockées.

Aucun réseau, aucun appel de modèle, aucune clé d'API : les clients sont
simulés et les prix synthétiques.
"""

import builtins
import contextlib
import dis
import importlib
import io
import os
import pkgutil
import tempfile
import types
import unittest

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

import backend.agents.llm as llm
import backend.agents.market_agents as ma
from backend import collect_agents_campaign as collecte
from backend.agents.config import (
    MAX_ATTEMPTS_FORMAT,
    MAX_ATTEMPTS_PER_CALL,
    MAX_ATTEMPTS_TRANSIENT,
    MIN_SAMPLES_FOR_DISPERSION,
    MODE_BACKTEST,
    N_SAMPLES_PER_ASSET,
    ProviderPolicy,
)
from backend.agents.schemas import AssetView, MacroBrief

TICKERS = ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "USDT-USD"]


def _muet(fonction, *args, **kwargs):
    """Exécute sans déverser la sortie de collecte dans le filet.

    Ces fonctions impriment beaucoup, et c'est leur intérêt en usage réel :
    c'est le journal qu'on relit le lendemain. Un filet illisible est un filet
    qu'on ne lit plus, donc c'est au test de se taire.
    """
    tampon = io.StringIO()
    with contextlib.redirect_stdout(tampon):
        resultat = fonction(*args, **kwargs)
    return resultat, tampon.getvalue()


# =============================================================================
# 1. Le défaut qui tuait la chaîne au premier nœud
# =============================================================================

def _noms_globaux(code) -> set:
    """Tous les noms que ce code lit ou écrit dans les globales du module.

    On passe par le bytecode et non par un `grep` : un appel `progress.debut()`
    au fond d'une fonction imbriquée dans une autre fonction est un
    `LOAD_GLOBAL progress` comme les autres, et c'était exactement le cas —
    les nœuds du graphe sont des closures définies dans `build_agents_graph`.
    """
    noms = set()
    for instruction in dis.get_instructions(code):
        if instruction.opname in ("LOAD_GLOBAL", "STORE_GLOBAL", "DELETE_GLOBAL"):
            noms.add(instruction.argval)
    for constante in code.co_consts:
        if isinstance(constante, types.CodeType):
            noms |= _noms_globaux(constante)
    return noms


class TestTousLesNomsGlobauxSeResolvent(unittest.TestCase):
    """LE test de ce fichier, et le seul qui aurait évité trois jours perdus.

    `agents/graph.py` utilisait `progress` 24 fois sans l'importer. Aucune
    erreur d'analyse statique, aucun test rouge : Python ne résout un nom
    global qu'à l'exécution, et rien dans le filet n'exécutait le graphe.

    Ce contrôle-ci n'a pas besoin d'exécuter quoi que ce soit. Il lit le
    bytecode, y relève chaque nom global, et vérifie qu'il existe — soit dans
    le module, soit dans les builtins. C'est un compilateur au rabais, mais
    c'est précisément le rabais qui manquait.
    """

    def _modules_du_paquet(self, paquet):
        modules = []
        for info in pkgutil.iter_modules(paquet.__path__):
            module = importlib.import_module(f"{paquet.__name__}.{info.name}")
            if getattr(module, "__file__", None):
                modules.append(module)
        return modules

    def test_le_paquet_agents_na_aucun_nom_non_importe(self):
        import backend.agents as agents

        manquants = []
        for module in self._modules_du_paquet(agents):
            with open(module.__file__, encoding="utf-8") as f:
                code = compile(f.read(), module.__file__, "exec")
            for nom in sorted(_noms_globaux(code)):
                if nom not in vars(module) and not hasattr(builtins, nom):
                    manquants.append(f"{module.__name__}.{nom}")

        self.assertEqual(
            manquants, [],
            "\n\nCes noms sont utilisés sans jamais être importés ni définis.\n"
            "Python ne s'en aperçoit qu'à l'exécution — donc en pleine "
            "collecte, après des heures.\n"
            f"    {manquants}\n",
        )

    def test_progress_est_bien_le_nom_qui_manquait(self):
        """Le cas précis, épinglé en plus du contrôle général.

        Le contrôle générique ci-dessus suffirait, mais il passerait aussi si
        quelqu'un « réparait » le défaut en supprimant les appels au journal.
        Ce test-ci exige que le journal soit toujours branché.
        """
        # Les deux sous-modules sont importés pour leur EFFET : ils se
        # rattachent au paquet, et c'est `agents.graph` / `agents.run_agents`
        # qu'on interroge ensuite. Le nom local ne sert à rien, le module si.
        import backend.agents.graph  # noqa: F401
        import backend.agents.run_agents  # noqa: F401
        from backend import agents

        self.assertTrue(hasattr(agents.graph, "progress"))
        self.assertTrue(hasattr(agents.run_agents, "progress"))

    def test_le_graphe_se_construit_sans_reseau(self):
        """La construction ne doit rien appeler : c'est l'invocation qui coûte.

        Si ce test se met un jour à exiger une clé ou du réseau, c'est qu'un
        appel a fui dans `build_agents_graph`, et la collecte échouerait alors
        avant même de savoir quelles périodes elle voulait.
        """
        from backend.agents.graph import build_agents_graph

        self.assertIsNotNone(build_agents_graph(ProviderPolicy(MODE_BACKTEST)))


# =============================================================================
# 2. Deux budgets de réessai, parce que les échecs n'ont pas la même nature
# =============================================================================

class VueFactice(BaseModel):
    rendement_attendu_pct: float = Field(description="En points de pourcentage.")


class _ClientQuiEchoue:
    """Lève toujours la même erreur, et compte combien de fois on l'a appelé."""

    def __init__(self, message: str, journal: list):
        self.message = message
        self.journal = journal

    def with_structured_output(self, schema, method="function_calling"):
        client = self

        class _Runnable:
            def invoke(self, question):
                client.journal.append(method)
                raise RuntimeError(client.message)

        return _Runnable()


class TestBudgetsDeReessaiSepares(unittest.TestCase):
    """Un 429 et un JSON mal formé demandent des réponses opposées.

    Le premier dit « tu es arrivé trop tôt » : attendre est la seule chose qui
    marche, et abandonner jette un échantillon qui aurait abouti. Le second dit
    « je ne sais pas produire cette forme » : attendre n'y change rien, et huit
    tentatives donnent huit fois le même refus. Constaté six sur six sur
    `AssetView`.

    Un budget unique servait donc mal les deux. Les mesures ci-dessous portent
    sur le NOMBRE D'APPELS RÉELLEMENT PAYÉS, pas sur les constantes.
    """

    def setUp(self):
        self.journal = []
        self._vrai_client = llm._build_client
        self._vrai_throttle = llm._throttle
        self._vrai_backoff = llm.BACKOFF_BASE_SECONDS
        self._vrai_format = llm.RETRY_FORMAT_SECONDS
        self._journal_appels = list(llm.CALL_LOG)
        llm._throttle = lambda fournisseur: None
        llm.BACKOFF_BASE_SECONDS = 0.0
        llm.RETRY_FORMAT_SECONDS = 0.0
        llm._schemas_en_mode_json.clear()

    def tearDown(self):
        llm._build_client = self._vrai_client
        llm._throttle = self._vrai_throttle
        llm.BACKOFF_BASE_SECONDS = self._vrai_backoff
        llm.RETRY_FORMAT_SECONDS = self._vrai_format
        llm.CALL_LOG[:] = self._journal_appels
        llm._schemas_en_mode_json.clear()

    def _appeler(self, message: str) -> int:
        llm._build_client = lambda *a, **k: _ClientQuiEchoue(message, self.journal)
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(llm.AgentLLMError):
                llm.call_structured(
                    prompt="Ta vue sur BTC ?",
                    schema=VueFactice,
                    policy=ProviderPolicy(MODE_BACKTEST),
                    produces_views=True,
                    agent_name="agent_test",
                )
        return len(self.journal)

    def test_un_format_invalide_est_abandonne_vite(self):
        """Le gaspillage exact que le relecteur a pointé.

        Huit tentatives sur un modèle qui ne sait pas produire la forme, c'est
        huit fois le même refus. Sur un actif du bras C — 3 échantillons — ça
        faisait 24 appels payés pour zéro vue.
        """
        appels = self._appeler("ValidationError: 3 validation errors for VueFactice")
        self.assertEqual(
            appels, MAX_ATTEMPTS_FORMAT,
            f"{appels} appels payés pour une erreur de format, "
            f"{MAX_ATTEMPTS_FORMAT} attendus.",
        )

    def test_une_limite_de_debit_garde_son_budget_long(self):
        """L'inverse : ici abandonner vite jetterait un échantillon récupérable.

        C'est pour ça que les deux budgets sont séparés plutôt que le budget
        unique simplement rabaissé — ce qui aurait « corrigé » le gaspillage en
        cassant la seule situation où réessayer sert.
        """
        appels = self._appeler("RateLimitError: Error code: 429 - Rate limit reached")
        self.assertEqual(appels, MAX_ATTEMPTS_TRANSIENT)

    def test_un_timeout_est_transitoire_pas_un_defaut_de_format(self):
        """Un timeout dit « le moment était mauvais », pas « la forme est
        mauvaise ». Le compter dans le petit budget abandonnerait un
        échantillon récupérable après trois incidents de connexion — la
        version du gaspillage qu'on aurait créée en corrigeant l'autre.
        """
        for message in ("APITimeoutError: Request timed out.",
                        "APIConnectionError: Connection error.",
                        "InternalServerError: Error code: 502 - Bad gateway"):
            self.journal.clear()
            appels = self._appeler(message)
            self.assertEqual(appels, MAX_ATTEMPTS_TRANSIENT, message)

    def test_le_quota_groq_en_tokens_nest_pas_pris_pour_une_erreur_serveur(self):
        """Le motif « 500 » n'est pas dans la liste, et c'est délibéré : le
        message du quota journalier Groq contient « Limit 500000 ». Un
        classement par code numérique nu prendrait un quota épuisé pour une
        panne passagère et réessaierait huit fois contre une fenêtre de 24 h.
        """
        self.assertFalse(llm._is_transient_failure(
            "tokens per day (TPD): Limit 500000, Used 499804"))

    def test_le_budget_de_format_est_bien_plus_court_que_celui_du_debit(self):
        """Sinon la séparation existe sans rien changer."""
        self.assertLess(MAX_ATTEMPTS_FORMAT, MAX_ATTEMPTS_TRANSIENT)

    def test_la_borne_dure_couvre_les_deux_budgets(self):
        """`MAX_ATTEMPTS_PER_CALL` borne la boucle elle-même.

        Sans elle, un classement d'erreur inattendu — ni débit ni format
        reconnu — pourrait tourner sans fin. Elle doit donc rester au moins
        aussi grande que le budget qu'elle encadre, sans quoi elle arrêterait
        un réessai de débit encore légitime.
        """
        self.assertGreaterEqual(MAX_ATTEMPTS_PER_CALL, MAX_ATTEMPTS_TRANSIENT)

    def test_le_cout_de_chaque_budget_part_dans_le_journal(self):
        """« Combien ça a coûté, et pourquoi » doit se lire après coup.

        Un compteur global dirait « 8 tentatives » sans distinguer huit
        attentes utiles de huit refus identiques — deux diagnostics opposés.
        """
        self._appeler("ValidationError: mauvais format")
        echec = [e for e in llm.CALL_LOG if e.get("statut") == "echec"][-1]
        self.assertEqual(echec["nature"], "format")
        self.assertEqual(echec["essais_format"], MAX_ATTEMPTS_FORMAT)
        self.assertEqual(echec["essais_transitoires"], 0)


# =============================================================================
# 3. Ne pas payer un appel dont on sait déjà qu'il sera inutilisable
# =============================================================================

def _prix_synthetiques(jours: int = 200) -> pd.DataFrame:
    dates = pd.date_range("2023-07-01", periods=jours, freq="D")
    return pd.DataFrame(
        {t: np.linspace(100.0, 150.0, jours) * (1.0 + i * 0.1)
         for i, t in enumerate(TICKERS)},
        index=dates,
    )


MACRO = MacroBrief(
    regime="neutre", synthese="Contexte sans direction nette.",
    facteurs_favorables=["liquidité", "flux"],
    facteurs_defavorables=["taux", "réglementation"],
)


class TestAbandonDesQueLeMinimumEstInatteignable(unittest.TestCase):
    """Le contrôle existait déjà, mais APRÈS la boucle.

    Avec 3 échantillons dont les deux premiers perdus, le troisième partait
    quand même — alors que le maximum atteignable valait déjà 1, et qu'il en
    faut 2 pour un écart-type. On payait un appel dont le résultat était
    connu d'avance comme inutilisable.
    """

    def setUp(self):
        self.prix = _prix_synthetiques()
        self.appels = []
        self._vrai_call = ma.call_structured

    def tearDown(self):
        ma.call_structured = self._vrai_call

    def _echantillonner(self, reussites: int):
        """Fait échouer tous les appels après les `reussites` premiers."""
        def stub(**kwargs):
            self.appels.append(kwargs["agent_name"])
            if len(self.appels) <= reussites:
                return AssetView(rendement_attendu_pct=3.0, signal="haussier",
                                 raisonnement="Parce que.", risque_principal="Aucun.")
            raise RuntimeError("format invalide")

        ma.call_structured = stub
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(RuntimeError):
                ma.run_asset_agent(
                    ticker="BTC-USD", policy=ProviderPolicy(MODE_BACKTEST),
                    macro=MACRO, as_of_date="2024-01-01", start_date="2023-07-01",
                    horizon_days=30, prices_all=self.prix,
                )
        return len(self.appels)

    def test_deux_echecs_daffilee_arretent_lechantillonnage(self):
        """0 réussi + 1 restant < 2 requis : le troisième appel est du gaspillage."""
        self.assertEqual(self._echantillonner(reussites=0), N_SAMPLES_PER_ASSET - 1)

    def test_un_echantillon_deja_acquis_justifie_de_tenter_le_dernier(self):
        """L'abandon doit être ARITHMÉTIQUE, pas « au premier échec ».

        Abandonner ici serait pire que le défaut corrigé : 1 réussi + 1 restant
        atteint exactement le minimum, donc le dernier appel peut encore sauver
        l'agent — et un agent perdu perd toute la période.
        """
        self.assertEqual(self._echantillonner(reussites=1), N_SAMPLES_PER_ASSET)

    def test_le_seuil_vient_dune_constante_partagee(self):
        """Deux littéraux `2` finiraient par diverger, et la divergence coûterait
        soit des appels inutiles, soit une vue fabriquée sur un seul échantillon."""
        self.assertEqual(MIN_SAMPLES_FOR_DISPERSION, 2)
        self.assertLessEqual(MIN_SAMPLES_FOR_DISPERSION, N_SAMPLES_PER_ASSET)


class TestAbandonDunePeriodeCondamnee(unittest.TestCase):
    """Quand un spécialiste tombe, la période est déjà perdue.

    `periode_exploitable` rejette toute période à laquelle il manque un
    spécialiste. Les appels qui suivent — les autres spécialistes, puis
    l'agent mère — sont donc payés pour un enregistrement qu'on jettera.
    """

    def test_le_mode_live_reste_tolerant_par_defaut(self):
        """En live, un agent tombé est une information à MONTRER.

        Le monde des agents affiche un personnage affaissé et l'arbitre qui
        travaille avec une opinion de moins ; l'allocation produite reste
        réelle. Activer l'abandon par défaut supprimerait cette scène et
        transformerait une dégradation visible en page vide.
        """
        import inspect

        from backend.agents.graph import build_agents_graph
        from backend.agents.run_agents import run

        for fonction in (build_agents_graph, run):
            defaut = inspect.signature(fonction).parameters[
                "abandon_si_un_specialiste_echoue"].default
            self.assertIs(defaut, False, f"{fonction.__name__} l'active par défaut.")

    def test_la_collecte_lactive_explicitement(self):
        """Et le contraire ne se verrait pas : sans ce test, retirer l'argument
        ne casserait rien — la collecte tournerait, simplement plus cher."""
        import backend.agents.run_agents as run_agents

        recu = {}

        def stub(**kwargs):
            recu.update(kwargs)
            raise RuntimeError("on ne veut que les arguments")

        vrai = run_agents.run
        vraie_pause = collecte.PAUSE_ENTRE_PERIODES_S
        run_agents.run = stub
        collecte.PAUSE_ENTRE_PERIODES_S = 0.0
        try:
            with tempfile.TemporaryDirectory() as dossier:
                _muet(collecte.collecter, max_periodes=1,
                      chemin=os.path.join(dossier, "campagne.json"))
        finally:
            run_agents.run = vrai
            collecte.PAUSE_ENTRE_PERIODES_S = vraie_pause

        self.assertIs(recu.get("abandon_si_un_specialiste_echoue"), True)
        self.assertEqual(recu.get("mode"), MODE_BACKTEST,
                         "Le mode backtest est ce qui force Llama : le perdre "
                         "rendrait la campagne silencieusement invalide.")
        self.assertIs(
            recu.get("rapport_sur_disque"), False,
            "La collecte laisse `run()` écraser agents_report.json : 31 rapports "
            "de backtest écraseraient le rapport LIVE que sert le produit, et le "
            "site présenterait des vues d'une période passée comme courantes — "
            "la confusion d'horloges exacte que le projet a déjà corrigée.",
        )

    def test_le_rapport_live_reste_ecrit_par_defaut(self):
        """L'inverse du test précédent : `python3 -m backend.agents.run_agents` doit
        continuer d'alimenter le produit. Un défaut à False rendrait le site
        éternellement périmé, sans erreur nulle part."""
        import inspect

        from backend.agents.run_agents import run

        self.assertIs(
            inspect.signature(run).parameters["rapport_sur_disque"].default, True)

    def test_run_honore_reellement_le_drapeau(self):
        """Vérifier l'ARGUMENT ne suffit pas : il faut vérifier l'EFFET.

        Première version de cette classe : elle contrôlait que la collecte
        passe `rapport_sur_disque=False`, et rien d'autre. Mutation essayée —
        `run()` écrit quel que soit le drapeau — : zéro test en échec. Le
        drapeau voyageait, personne ne regardait s'il servait.

        On exécute donc `run()` en entier avec un graphe factice, deux fois,
        et on regarde le disque. Le chemin du rapport est détourné vers un
        dossier temporaire : écrire le vrai `agents_report.json` depuis un
        test reviendrait à écraser le rapport live du produit — précisément
        le défaut qu'on teste.
        """
        import backend.agents.run_agents as run_agents

        class _AppFactice:
            def invoke(self, etat, config=None):
                return {"macro": None, "asset_reports": [], "audits": [],
                        "errors": [], "weights": {}, "consolidated_views": {}}

        vrai_graphe = run_agents.build_agents_graph
        vrai_chemin = run_agents.AGENTS_REPORT_FILE
        with tempfile.TemporaryDirectory() as dossier:
            run_agents.build_agents_graph = lambda *a, **k: _AppFactice()
            run_agents.AGENTS_REPORT_FILE = os.path.join(dossier, "rapport.json")
            try:
                for drapeau, attendu in ((False, False), (True, True)):
                    with contextlib.redirect_stdout(io.StringIO()):
                        run_agents.run(mode=MODE_BACKTEST, as_of_date="2024-06-01",
                                       rapport_sur_disque=drapeau)
                    self.assertIs(
                        os.path.exists(run_agents.AGENTS_REPORT_FILE), attendu,
                        f"rapport_sur_disque={drapeau} : le disque dit le contraire.")
                    if attendu:
                        os.remove(run_agents.AGENTS_REPORT_FILE)
            finally:
                run_agents.build_agents_graph = vrai_graphe
                run_agents.AGENTS_REPORT_FILE = vrai_chemin


# =============================================================================
# 4. Une période perdue n'est pas une session perdue
# =============================================================================

def _rapport(date: str) -> dict:
    """Rapport minimal au format de `agents/run_agents.run`, complet et cohérent."""
    return {
        "mode": "backtest",
        "date_analyse": date,
        "allocation": {t: 0.2 for t in TICKERS},
        "agents_actifs": [
            {"ticker": t, "agent": f"Agent {t[:3]}", "vue_moyenne_pct": 3.0,
             "dispersion_pct": 0.5, "confiance": 0.8, "echantillons_pct": [3.0] * 3,
             "n_echantillons_reussis": 3, "signal_majoritaire": "haussier",
             "modele": "llama-3.1-8b", "raisonnement": "Parce que.",
             "risque_principal": "Aucun."}
            for t in TICKERS
        ],
        "vues_consolidees": {
            t: {"vue_pct": 2.0, "confiance": 0.7, "source": "arbitrage agent mère",
                "vue_specialiste_pct": 3.0, "vue_proposee_pct": 2.0,
                "attenuation": 0.667}
            for t in TICKERS
        },
        "macro": {"regime": "neutre", "synthese": "Rien."},
        "agent_mere": {"niveau_de_conviction": "moyen"},
        "fournisseurs": {"modele_vues": "llama-3.1-8b"},
        "duree_execution_s": 142.0,
        "erreurs": [],
        "bl_diagnostics": {
            "risk_aversion_delta": 2.5, "horizon_days": 30, "scale": 1.0,
            "covariance": {a: {b: (0.02 if a == b else 0.01) for b in TICKERS}
                           for a in TICKERS},
            "per_asset": {t: {"prior": 0.04, "view": 0.02, "posterior": 0.03,
                              "confidence": 0.7, "market_cap": 1e12,
                              "volatility": 0.14}
                          for t in TICKERS},
        },
    }


class _CollecteSimulee:
    """Remplace `agents.run_agents.run` : réussit, échoue, ou épuise le quota."""

    def __init__(self, echecs=(), quota_a=None):
        self.echecs = set(echecs)
        self.quota_a = quota_a
        self.dates_vues = []

    def __call__(self, **kwargs):
        from backend.agents.llm import DailyQuotaExceeded

        date = kwargs["as_of_date"]
        self.dates_vues.append(date)
        if date == self.quota_a:
            raise DailyQuotaExceeded("tokens per day (TPD) limit reached")
        if date in self.echecs:
            raise RuntimeError(f"un spécialiste muet le {date}")
        return _rapport(date)


class TestUnePeriodePerdueNarretePasLaSession(unittest.TestCase):
    """Le `break` sur toute exception, et pourquoi il faisait un mur.

    La reprise repart de la première période manquante. Une période fautive
    arrêtait donc la session, puis rebloquait la suivante le lendemain, et
    ainsi de suite — franchissable seulement en éditant le code. Les trente
    autres périodes n'y étaient pour rien.
    """

    def setUp(self):
        import backend.agents.run_agents as run_agents

        self.run_agents = run_agents
        self._vrai_run = run_agents.run
        self._vraie_pause = collecte.PAUSE_ENTRE_PERIODES_S
        collecte.PAUSE_ENTRE_PERIODES_S = 0.0
        self.dossier = tempfile.TemporaryDirectory()
        self.chemin = os.path.join(self.dossier.name, "campagne.json")
        self.grille = collecte.charger_grille()

    def tearDown(self):
        self.run_agents.run = self._vrai_run
        collecte.PAUSE_ENTRE_PERIODES_S = self._vraie_pause
        self.dossier.cleanup()

    def _collecter(self, simulateur, max_periodes):
        self.run_agents.run = simulateur
        return _muet(collecte.collecter, max_periodes=max_periodes, chemin=self.chemin)

    def test_les_periodes_suivantes_sont_quand_meme_collectees(self):
        premiere = self.grille[0]["rebalance_date"]
        simulateur = _CollecteSimulee(echecs={premiere})
        rapport, _ = self._collecter(simulateur, max_periodes=3)

        self.assertEqual(rapport["collectees"], 2)
        self.assertEqual(len(rapport["rejetees"]), 1)
        self.assertEqual(
            len(simulateur.dates_vues), 3,
            "La session s'est arrêtée à la première période fautive.",
        )

    def test_une_periode_perdue_nest_PAS_marquee_perdue_sur_le_disque(self):
        """La tentation exacte à ne pas suivre.

        Enregistrer un `status: failed` ferait sauter la période à la reprise,
        et la campagne se refermerait sur 30 périodes en s'annonçant complète.
        C'est le défaut le plus cher du projet — un backtest aux trous
        invisibles — pas une optimisation.
        """
        premiere = self.grille[0]["rebalance_date"]
        self._collecter(_CollecteSimulee(echecs={premiere}), max_periodes=3)

        sur_disque = collecte.charger_deja_collecte(self.chemin)
        self.assertNotIn(premiere, sur_disque)

        # Et la relance la replanifie bien en tête.
        simulateur = _CollecteSimulee()
        self._collecter(simulateur, max_periodes=1)
        self.assertEqual(simulateur.dates_vues, [premiere])

    def test_le_quota_journalier_arrete_la_session(self):
        """La seule exception qui doit encore tout arrêter.

        La fenêtre est journalière : enchaîner sur la période suivante ferait
        échouer les trente restantes en cascade, pour rien.
        """
        deuxieme = self.grille[1]["rebalance_date"]
        simulateur = _CollecteSimulee(quota_a=deuxieme)
        rapport, sortie = self._collecter(simulateur, max_periodes=5)

        self.assertEqual(rapport["collectees"], 1)
        self.assertEqual(len(simulateur.dates_vues), 2)
        self.assertIn("quota journalier", rapport["arret"])
        self.assertIn("ARRÊT DE SESSION", sortie)

    def test_trois_echecs_daffilee_arretent_la_session(self):
        """Une période peut échouer seule ; trois d'affilée sont un symptôme.

        Réseau coupé, clé invalide, palier changé : continuer brûlerait le
        quota restant sur un mur.
        """
        trois = {g["rebalance_date"] for g in self.grille[:3]}
        simulateur = _CollecteSimulee(echecs=trois)
        rapport, _ = self._collecter(simulateur, max_periodes=10)

        self.assertEqual(len(simulateur.dates_vues), collecte.ECHECS_CONSECUTIFS_TOLERES)
        self.assertIn("d'affilée", rapport["arret"])

    def test_le_compteur_dechecs_consecutifs_est_remis_a_zero(self):
        """Sinon trois échecs ÉPARS sur une campagne de 31 périodes
        l'arrêteraient, alors qu'ils sont le régime normal."""
        eparses = {self.grille[0]["rebalance_date"], self.grille[2]["rebalance_date"],
                   self.grille[4]["rebalance_date"]}
        simulateur = _CollecteSimulee(echecs=eparses)
        rapport, _ = self._collecter(simulateur, max_periodes=6)

        self.assertIsNone(rapport["arret"])
        self.assertEqual(rapport["collectees"], 3)


class TestLaRepriseNeRecollectePasCeQuiEstAcquis(unittest.TestCase):
    """La garantie que le relecteur a demandé de vérifier explicitement.

    Elle n'est pas gratuite : `motif_de_recollecte` replanifie délibérément
    une période dépourvue des entrées du modèle. La frontière entre « saine,
    on n'y touche pas » et « incomplète, on la refait » est donc exactement ce
    qui décide si du quota est jeté.
    """

    def setUp(self):
        import backend.agents.run_agents as run_agents

        self.run_agents = run_agents
        self._vrai_run = run_agents.run
        self._vraie_pause = collecte.PAUSE_ENTRE_PERIODES_S
        collecte.PAUSE_ENTRE_PERIODES_S = 0.0
        self.dossier = tempfile.TemporaryDirectory()
        self.chemin = os.path.join(self.dossier.name, "campagne.json")

    def tearDown(self):
        self.run_agents.run = self._vrai_run
        collecte.PAUSE_ENTRE_PERIODES_S = self._vraie_pause
        self.dossier.cleanup()

    def test_une_periode_saine_nest_jamais_rappelee(self):
        grille = collecte.charger_grille()
        self.run_agents.run = _CollecteSimulee()
        _muet(collecte.collecter, max_periodes=2, chemin=self.chemin)

        second = _CollecteSimulee()
        self.run_agents.run = second
        _muet(collecte.collecter, max_periodes=2, chemin=self.chemin)

        deja_faites = {g["rebalance_date"] for g in grille[:2]}
        self.assertEqual(
            deja_faites & set(second.dates_vues), set(),
            "Une période déjà collectée a été refaite : du quota jeté.",
        )
        self.assertEqual(second.dates_vues,
                         [g["rebalance_date"] for g in grille[2:4]])

    def test_une_periode_amputee_de_ses_entrees_EST_rappelee(self):
        """Le contre-test, et il compte autant.

        Sans lui, « ne jamais recollecter » se satisferait en ne recollectant
        jamais rien — y compris les périodes qu'on sait inexploitables hors
        ligne.
        """
        grille = collecte.charger_grille()
        self.run_agents.run = _CollecteSimulee()
        _muet(collecte.collecter, max_periodes=1, chemin=self.chemin)

        # On retire les entrées du modèle, exactement comme l'aurait fait une
        # collecte antérieure au stockage de bl_diagnostics.
        sur_disque = collecte.charger_deja_collecte(self.chemin)
        date = grille[0]["rebalance_date"]
        sur_disque[date].pop("bl_diagnostics")
        collecte.enregistrer(sur_disque, self.chemin)

        second = _CollecteSimulee()
        self.run_agents.run = second
        _muet(collecte.collecter, max_periodes=1, chemin=self.chemin)
        self.assertEqual(second.dates_vues, [date])


class TestLeCoutEstVisible(unittest.TestCase):
    """« REJETÉE » sans son coût n'apprend rien.

    Le journal d'appels existait et partait dans le rapport ; personne ne le
    LISAIT pendant la collecte. On voyait défiler des verdicts sans jamais
    savoir combien d'appels avaient été payés pour y arriver — or c'est la
    seule grandeur qui décide si la campagne tient dans le quota.
    """

    def test_le_resume_separe_les_deux_natures_de_reessai(self):
        """Trente réessais de débit veulent dire « ralentis » ; trente de
        format veulent dire « ce modèle ne sait pas produire cette forme ».
        Deux décisions opposées, donc deux compteurs."""
        cout = collecte.resumer_le_cout([
            {"agent": "agent_BTC-USD", "statut": "ok", "essais_transitoires": 2,
             "essais_format": 0, "duree_s": 3.0, "transport": "json_mode"},
            {"agent": "agent_ETH-USD", "statut": "echec", "essais_transitoires": 0,
             "essais_format": 3},
            {"agent": "agent_ETH-USD", "statut": "bascule_json"},
        ])
        self.assertEqual(cout["reussis"], 1)
        self.assertEqual(cout["en_echec"], 1)
        self.assertEqual(cout["reessais_transitoires"], 2)
        self.assertEqual(cout["reessais_format"], 3)
        self.assertEqual(cout["bascules_json"], 1)
        self.assertEqual(cout["par_agent"]["agent_ETH-USD"]["format"], 3)

    def test_un_journal_vide_ne_leve_rien(self):
        """Le cas d'une période qui meurt avant le premier appel — c'était
        exactement l'état du dépôt avec `progress` non importé."""
        cout = collecte.resumer_le_cout([])
        self.assertEqual(cout["appels"], 0)
        self.assertEqual(cout["secondes_de_modele"], 0.0)

    def test_le_cout_part_sur_le_disque_avec_la_periode(self):
        """« Combien coûterait de la refaire ? » doit se répondre sans réseau,
        au même titre que les entrées du modèle."""
        import backend.agents.run_agents as run_agents

        vrai, vraie_pause = run_agents.run, collecte.PAUSE_ENTRE_PERIODES_S
        run_agents.run = _CollecteSimulee()
        collecte.PAUSE_ENTRE_PERIODES_S = 0.0
        try:
            with tempfile.TemporaryDirectory() as dossier:
                chemin = os.path.join(dossier, "campagne.json")
                _muet(collecte.collecter, max_periodes=1, chemin=chemin)
                periode = next(iter(collecte.charger_deja_collecte(chemin).values()))
        finally:
            run_agents.run = vrai
            collecte.PAUSE_ENTRE_PERIODES_S = vraie_pause

        self.assertIn("cout_de_collecte", periode)
        self.assertIn("reessais_format", periode["cout_de_collecte"])

    def test_le_cout_stocke_nempeche_pas_une_periode_detre_saine(self):
        """Un champ ajouté ne doit pas rendre inexploitables les périodes
        collectées avant lui — ni l'inverse."""
        periode = collecte.extraire_periode(_rapport("2024-01-01"),
                                            {"rebalance_date": "2024-01-01",
                                             "next_date": "2024-01-31",
                                             "lookback_days": 180, "horizon_days": 30,
                                             "naive_views": {t: 0.01 for t in TICKERS}})
        self.assertIsNone(collecte.motif_de_recollecte(periode))
        periode["cout_de_collecte"] = {"appels": 12}
        self.assertIsNone(collecte.motif_de_recollecte(periode))


# =============================================================================
# 5. Le dry-run de second niveau, et la détection git qu'il a fallu réparer
# =============================================================================

class TestDetectionDansLeDepot(unittest.TestCase):
    """`_est_suivi_par_git` ne gardait que le nom de fichier.

    Elle cherchait `os.path.basename(chemin)` depuis la racine du dépôt : une
    fois la vraie campagne indexée, TOUT chemin portant ce nom — y compris en
    zone temporaire — était déclaré « suivi ». La fonction répondait donc juste
    tant que la campagne n'existait pas, et faux exactement au moment où on la
    consulte.
    """

    def test_un_fichier_versionne_est_reconnu(self):
        self.assertIs(
            collecte._est_suivi_par_git(os.path.join(collecte.PROJECT_DIR, "README.md")),
            True)

    def test_un_homonyme_dun_fichier_VERSIONNE_nest_pas_reconnu(self):
        """Le défaut exact, et il fallait un homonyme d'un fichier RÉELLEMENT
        indexé pour l'attraper.

        Première version de ce test : un homonyme de
        `agents_campaign_progress.json`. Elle ne prouvait rien. Ce fichier
        n'est indexé sur aucune machine de développement — la campagne n'y a
        pas encore tourné — donc `git ls-files` répondait « non suivi » pour
        les deux implémentations, la bonne comme la mauvaise. Vérifié par
        mutation : rétablir `os.path.basename` ne faisait échouer aucun test.

        C'est la forme la plus insidieuse de faux filet : un test qui décrit
        le bon scénario, passe pour la bonne raison aujourd'hui, et passerait
        pour la mauvaise le jour où ça compte — c'est-à-dire après le
        `git add -f`, trois jours de quota plus tard.

        `README.md`, lui, est indexé partout. L'homonyme est donc décidé par
        le CHEMIN et par rien d'autre.
        """
        with tempfile.TemporaryDirectory() as dossier:
            homonyme = os.path.join(dossier, "README.md")
            with open(homonyme, "w", encoding="utf-8") as f:
                f.write("Rien à voir avec le dépôt.")
            self.assertIs(
                collecte._est_suivi_par_git(homonyme), False,
                "Un fichier hors du dépôt est déclaré versionné : la détection "
                "ne regarde que le nom, pas le chemin.",
            )

    def test_un_homonyme_de_la_campagne_non_plus(self):
        """Le scénario réel, gardé pour ce qu'il documente.

        Il ne peut pas échouer sur une machine où la campagne n'a jamais
        tourné — c'est le test au-dessus qui porte la démonstration — mais il
        devient le contrôle direct dès que le fichier est indexé.
        """
        with tempfile.TemporaryDirectory() as dossier:
            homonyme = os.path.join(dossier, "agents_campaign_progress.json")
            with open(homonyme, "w", encoding="utf-8") as f:
                f.write("[]")
            self.assertIs(collecte._est_suivi_par_git(homonyme), False)

    def test_un_dossier_inexistant_ne_leve_pas(self):
        self.assertIs(
            collecte._est_suivi_par_git("/nexiste/pas/campagne.json"), False)


class TestDryRunDeSecondNiveau(unittest.TestCase):
    """Rejouer hors ligne ce qui est DÉJÀ collecté.

    Le premier niveau dit ce qui SERAIT collecté ; il ne dit rien de ce qui
    l'a été. Or c'est là qu'est le risque coûteux : une campagne de trois
    jours dont on découvre à la fin qu'elle ne se rejoue pas est à refaire
    entièrement, et rien ne le signalerait avant.

    Le contrôle recalcule chaque allocation depuis les SEULES entrées stockées
    — capitalisations, covariance, aversion au risque, vues, confiances — et la
    confronte à celle du fichier.
    """

    @classmethod
    def setUpClass(cls):
        """Une campagne de deux périodes dont les poids sont ceux du rejeu.

        Ils sont produits par `allocation_pour`, c'est-à-dire par le chemin que
        le contrôle empruntera : la campagne est donc cohérente par
        construction, et un test qui échoue accuse le contrôle, pas la fixture.
        """
        from backend.market_cap_sensitivity import allocation_pour

        cls.grille = collecte.charger_grille()
        cls.dossier = tempfile.TemporaryDirectory()
        cls.chemin = os.path.join(cls.dossier.name, "campagne.json")

        periodes = {}
        for g in cls.grille[:2]:
            date = g["rebalance_date"]
            periode = collecte.extraire_periode(_rapport(date), g)
            caps = {t: 1e12 for t in TICKERS}
            cov = pd.DataFrame(
                [[(0.02 if a == b else 0.01) for b in TICKERS] for a in TICKERS],
                index=TICKERS, columns=TICKERS,
            )
            periode["weights"] = allocation_pour(
                caps, cov, periode["ai_views"], periode["ai_confidences"], 2.5)
            periodes[date] = periode
        collecte.enregistrer(periodes, cls.chemin)

    @classmethod
    def tearDownClass(cls):
        cls.dossier.cleanup()

    def test_une_campagne_coherente_est_declaree_rejouable(self):
        rapport, _ = _muet(collecte.verifier, self.chemin)
        self.assertEqual(rapport["saines"], 2)
        self.assertEqual(rapport["rejouees"], 2)
        self.assertEqual(rapport["divergentes"], [])
        self.assertLess(rapport["ecart_max"], collecte.TOLERANCE_REJEU)

    def test_une_allocation_qui_ne_se_rejoue_plus_est_signalee(self):
        """La mutation qui donne ses dents au contrôle.

        Sans elle, `verifier` pourrait ne rien recalculer du tout et tous les
        autres tests passeraient — c'est exactement le mode de défaillance
        d'une vérification qui n'a jamais échoué.
        """
        with tempfile.TemporaryDirectory() as dossier:
            chemin = os.path.join(dossier, "campagne.json")
            periodes = collecte.charger_deja_collecte(self.chemin)
            date = sorted(periodes)[0]
            poids = periodes[date]["weights"]
            poids["BTC-USD"] = poids.get("BTC-USD", 0.0) + 0.25
            poids["ETH-USD"] = poids.get("ETH-USD", 0.0) - 0.25
            collecte.enregistrer(periodes, chemin)

            rapport, sortie = _muet(collecte.verifier, chemin)

        self.assertEqual([d["date"] for d in rapport["divergentes"]], [date])
        self.assertIn("DIVERGENTES", sortie)

    def test_une_periode_sans_entrees_est_annoncee_a_refaire(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = os.path.join(dossier, "campagne.json")
            periodes = collecte.charger_deja_collecte(self.chemin)
            date = sorted(periodes)[0]
            periodes[date].pop("bl_diagnostics")
            collecte.enregistrer(periodes, chemin)

            rapport, _ = _muet(collecte.verifier, chemin)

        self.assertEqual([d["date"] for d in rapport["a_refaire"]], [date])
        self.assertEqual(rapport["saines"], 1)

    def test_il_confirme_que_la_reprise_epargne_les_periodes_saines(self):
        """Le contrôle demandé explicitement, et il se calcule avec la MÊME
        fonction que la collecte — pas avec une reformulation qui pourrait
        rester d'accord avec elle-même tout en divergeant du code réel."""
        rapport, sortie = _muet(collecte.verifier, self.chemin)
        self.assertEqual(rapport["recollectees_a_tort"], [])
        self.assertIn("aucune des 2 déjà saines", sortie)

    def test_une_campagne_absente_ne_leve_pas(self):
        """L'état d'un clone frais, et de tout conteneur d'intégration."""
        with tempfile.TemporaryDirectory() as dossier:
            rapport, _ = _muet(collecte.verifier,
                               os.path.join(dossier, "rien.json"))
        self.assertEqual(rapport["periodes"], 0)
        self.assertEqual(rapport["divergentes"], [])

    def test_le_niveau_1_reste_instantane(self):
        """Les deux niveaux ne se remplacent pas.

        Le premier doit rester utilisable pour vérifier un plan en une seconde ;
        s'il se mettait à rejouer les allocations, on cesserait de le lancer.
        """
        rapport, _ = _muet(collecte.collecter, dry_run=True)
        self.assertTrue(rapport["dry_run"])
        self.assertEqual(rapport["grille"], len(self.grille))


if __name__ == "__main__":
    unittest.main()
