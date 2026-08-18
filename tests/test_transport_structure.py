"""Le repli en mode JSON quand le modèle ne sait pas appeler une fonction.

Constaté sur la première période du bras B : `llama-3.1-8b-instant` échoue
SIX fois sur six à produire un appel de fonction valide pour `AssetView`.

Le bras A ne rencontre pas ce mur, et la différence tient au schéma demandé :
ses vues ne contiennent que des nombres et un énum de tickers, quand celles du
bras B portent deux champs de PROSE FRANÇAISE — `raisonnement` et
`risque_principal`. Le modèle doit alors échapper correctement des chaînes
longues et accentuées à l'intérieur des arguments de l'appel, et c'est là
qu'il casse.

Le repli ne change ni le modèle, ni la question, ni ce qui est demandé : il
change le TRANSPORT. Le mode JSON de Groq contraint la sortie à un objet
syntaxiquement valide, et Pydantic valide le schéma derrière.

Aucun appel de modèle, aucune clé d'API : le client est simulé.
"""

import contextlib
import io
import json
import logging
import unittest
from typing import List

from pydantic import BaseModel, Field

import backend.agents.llm as llm
from backend.agents.config import MODE_BACKTEST, ProviderPolicy
from backend.agents.schemas import AssetView, AuditReport, ChiefDecision, MacroBrief


class VueFactice(BaseModel):
    """Même forme que `AssetView` : un nombre et de la prose."""

    rendement_attendu_pct: float = Field(description="En points de pourcentage.")
    raisonnement: str = Field(description="Deux à quatre phrases.")


ERREURS_REELLES = [
    # Copiées de la sortie de la première période du bras B.
    "BadRequestError: Error code: 400 - {'error': {'message': 'tool call "
    "validation failed: parameters for tool ... did not match schema'}}",
    "BadRequestError: Error code: 400 - {'error': {'message': \"Failed to call "
    "a function. Please adjust your prompt.\"}}",
]


class TestReconnaissanceDeLErreur(unittest.TestCase):

    def test_les_erreurs_reellement_observees_sont_reconnues(self):
        for message in ERREURS_REELLES:
            self.assertTrue(llm._is_tool_call_failure(message), message[:60])

    def test_une_limite_de_debit_nest_pas_un_echec_dappel(self):
        """Les deux se traitent à l'opposé : l'une par le temps, l'autre par
        le transport. Les confondre ferait basculer en JSON pour un simple
        429, ou attendre 32 s pour un défaut de format."""
        debit = "RateLimitError: Error code: 429 - Rate limit reached for model"
        self.assertFalse(llm._is_tool_call_failure(debit))
        self.assertTrue(llm._is_rate_limit(debit))

    def test_un_quota_journalier_nest_pas_un_echec_dappel(self):
        quota = "Error code: 429 - tokens per day (TPD) limit reached"
        self.assertFalse(llm._is_tool_call_failure(quota))
        self.assertTrue(llm._is_daily_quota(quota))


class TestConsigneJson(unittest.TestCase):
    """La consigne doit MONTRER une instance, pas décrire une spécification.

    Première version, et son échec : elle collait le JSON Schema brut. Le
    schéma est lui-même un objet avec des clés `description`, `properties`,
    `title` — et llama-3.1-8b-instant renvoyait alors
    `{"description": "Ce qu'un agent d'actif renvoie..."}`. Il recopiait la
    spécification au lieu de la remplir. Un modèle de cette taille imite ce
    qu'on lui montre : il faut donc lui montrer la bonne chose.
    """

    def test_le_mot_json_est_present(self):
        """L'API de Groq refuse le mode JSON si le prompt ne le mentionne pas."""
        self.assertIn("JSON", llm.consigne_json(VueFactice))

    def test_les_champs_attendus_sont_nommes(self):
        consigne = llm.consigne_json(VueFactice)
        self.assertIn("rendement_attendu_pct", consigne)
        self.assertIn("raisonnement", consigne)

    def test_le_json_schema_brut_nest_PAS_transmis(self):
        """La régression exacte à empêcher.

        Si ces clés réapparaissent, c'est qu'on a recollé la spécification, et
        le modèle se remettra à la recopier."""
        consigne = llm.consigne_json(VueFactice)
        for cle_de_schema in ('"properties"', '"$defs"', '"title"', '"type":'):
            self.assertNotIn(cle_de_schema, consigne,
                             f"{cle_de_schema} trahit un JSON Schema recollé.")

    def test_un_exemple_dinstance_est_fourni(self):
        """C'est la forme à imiter. Sans elle, il ne reste qu'une description."""
        consigne = llm.consigne_json(VueFactice)
        debut = consigne.rindex("{")
        exemple = json.loads(consigne[debut:])
        self.assertEqual(set(exemple), {"rendement_attendu_pct", "raisonnement"})
        self.assertIsInstance(exemple["rendement_attendu_pct"], float)

    def test_les_options_dun_enum_sont_listees(self):
        """Le modèle doit voir les valeurs acceptables, pas deviner."""
        consigne = llm.consigne_json(AssetView)
        for option in ("haussier", "neutre", "baissier"):
            self.assertIn(option, consigne)

    def test_les_objets_imbriques_sont_resolus(self):
        """`ChiefDecision.arbitrages` est une liste d'objets référencés par
        $ref. Un exemple qui afficherait `["..."]` induirait en erreur."""
        consigne = llm.consigne_json(ChiefDecision)
        exemple = json.loads(consigne[consigne.rindex("{\"lecture_globale"):])
        premier = exemple["arbitrages"][0]
        self.assertIn("ticker", premier)
        self.assertIn("vue_retenue_pct", premier)

    def test_les_schemas_reels_du_projet_produisent_une_consigne_valide(self):
        """Tous les agents passent par ce chemin, pas seulement ceux d'actif."""
        for schema in (AssetView, MacroBrief, ChiefDecision, AuditReport):
            consigne = llm.consigne_json(schema)
            exemple = json.loads(consigne[consigne.rindex("\n") + 1:])
            self.assertEqual(set(exemple), set(schema.model_json_schema()["properties"]),
                             f"{schema.__name__} : l'exemple ne couvre pas tous les champs.")


class _ClientFactice:
    """Refuse l'appel de fonction, accepte le mode JSON."""

    def __init__(self, journal: List[str], echoue_aussi_en_json=False):
        self.journal = journal
        self.echoue_aussi_en_json = echoue_aussi_en_json

    def with_structured_output(self, schema, method="function_calling"):
        self.journal.append(method)
        client = self

        class _Runnable:
            def invoke(self, question):
                if method == "function_calling" or client.echoue_aussi_en_json:
                    raise RuntimeError(
                        "Error code: 400 - {'error': {'message': 'tool call "
                        "validation failed: parameters'}}"
                    )
                assert "JSON" in question, "La consigne JSON n'a pas été ajoutée au prompt."
                return VueFactice(rendement_attendu_pct=4.2, raisonnement="Parce que.")

        return _Runnable()


class TestBasculeEffective(unittest.TestCase):

    def setUp(self):
        self.journal: List[str] = []
        self._vrai_client = llm._build_client
        self._vrai_throttle = llm._throttle
        llm._build_client = lambda *a, **k: _ClientFactice(self.journal)
        llm._throttle = lambda provider: None  # pas d'attente réelle en test
        llm._schemas_en_mode_json.clear()
        self._journal_appels = list(llm.CALL_LOG)
        self._vrai_delai = llm.RETRY_FORMAT_SECONDS
        llm.RETRY_FORMAT_SECONDS = 0.0

    def tearDown(self):
        llm._build_client = self._vrai_client
        llm._throttle = self._vrai_throttle
        llm.RETRY_FORMAT_SECONDS = self._vrai_delai
        llm._schemas_en_mode_json.clear()
        llm.CALL_LOG[:] = self._journal_appels

    def _appel(self):
        # La bascule s'annonce sur stdout — utile en collecte, bruyant ici.
        with contextlib.redirect_stdout(io.StringIO()):
            return self._appel_bruyant()

    def _appel_bruyant(self):
        return llm.call_structured(
            prompt="Donne ta vue sur BTC.",
            schema=VueFactice,
            policy=ProviderPolicy(MODE_BACKTEST),
            produces_views=True,
            agent_name="agent_test",
        )

    def test_lappel_aboutit_apres_bascule(self):
        """Ce qui échouait huit fois de suite doit maintenant réussir."""
        resultat = self._appel()
        self.assertAlmostEqual(resultat.rendement_attendu_pct, 4.2)
        self.assertEqual(self.journal, ["function_calling", "json_mode"])

    def test_la_bascule_est_immediate_sans_epuiser_les_tentatives(self):
        """Réessayer huit fois à l'identique ne sert à rien quand l'échec est
        systématique — et coûte 16 s par échantillon, sur 3 échantillons et
        5 actifs."""
        self._appel()
        self.assertLessEqual(len(self.journal), 2)

    def test_la_bascule_est_memorisee_pour_les_appels_suivants(self):
        """Sinon chaque échantillon repaierait la découverte."""
        self._appel()
        self.journal.clear()
        self._appel()
        self.assertEqual(self.journal, ["json_mode"],
                         "Le second appel est reparti en appel de fonction.")

    def test_le_transport_utilise_est_journalise(self):
        """La traçabilité de la chaîne de décision est un principe du projet :
        on doit pouvoir dire par quel transport chaque vue est arrivée."""
        self._appel()
        transports = [e.get("transport") for e in llm.CALL_LOG if e.get("statut") == "ok"]
        self.assertIn("json_mode", transports)

    def test_un_echec_des_deux_cotes_reste_un_echec(self):
        """Le repli ne doit pas transformer une panne réelle en boucle infinie."""
        llm._build_client = lambda *a, **k: _ClientFactice(
            self.journal, echoue_aussi_en_json=True
        )
        with self.assertRaises(llm.AgentLLMError):
            self._appel()


class TestSchemaGeminiEntier(unittest.TestCase):
    """« Key '$defs' is not supported in schema, ignoring » — bénin, et PROUVÉ tel.

    L'avertissement sortait à chaque appel d'auditeur et se lisait comme un
    schéma amputé : `AuditReport.constats` est une liste d'`AuditFinding`,
    modèle imbriqué, donc rangé sous `$defs` — si la clé était jetée telle
    quelle, Gemini recevrait « une liste » sans savoir de quoi.

    Mesuré dans le SDK installé : `dereference_refs` inline les `$ref` AVANT
    que `_format_json_schema_to_gapic` ne jette `$defs`. La clé jetée est une
    coquille déjà vidée. Ces tests épinglent la preuve ; si une mise à jour du
    SDK inversait l'ordre, ils échoueraient — et il faudrait alors ROUVRIR la
    question du transport, pas retirer le filtre en silence.
    """

    @classmethod
    def setUpClass(cls):
        try:
            from langchain_core.utils.json_schema import dereference_refs
            from langchain_google_genai._function_utils import (
                _format_json_schema_to_gapic,
            )
        except ImportError as exc:  # pragma: no cover — dépend de la version
            raise unittest.SkipTest(  # noqa: B904 — voir la parenthèse fermante
                f"Internes du SDK introuvables ({exc}) : la preuve ne peut plus "
                "être rejouée. Si le SDK a changé, revérifier À LA MAIN que les "
                "modèles imbriqués survivent avant de garder le filtre $defs."
            )
        cls.convertir = staticmethod(
            lambda schema: _format_json_schema_to_gapic(dereference_refs(schema))
        )

    def test_les_modeles_imbriques_survivent_a_la_conversion(self):
        converti = self.convertir(AuditReport.model_json_schema())
        champs = converti["properties"]["constats"]["items"]["properties"]
        self.assertEqual(sorted(champs), ["detail", "severite", "titre"])

        converti = self.convertir(ChiefDecision.model_json_schema())
        champs = converti["properties"]["arbitrages"]["items"]["properties"]
        for attendu in ("ticker", "vue_retenue_pct", "confiance_retenue"):
            self.assertIn(attendu, champs)

    def test_aucune_reference_pendante_apres_conversion(self):
        """Un `$ref` résiduel désignerait une définition jetée avec `$defs` —
        c'est le scénario où l'avertissement cesserait d'être bénin."""
        for modele in (AuditReport, ChiefDecision, AssetView, MacroBrief):
            with self.subTest(modele=modele.__name__):
                self.assertNotIn("$ref", json.dumps(self.convertir(
                    modele.model_json_schema())))


class TestFiltreDefs(unittest.TestCase):
    """Le filtre qui éteint l'avertissement doit être CHIRURGICAL.

    Un filtre trop large avalerait les avertissements qui portent une vraie
    perte — « Only first value for 'allOf' is supported », une clé inconnue —
    et le journal de collecte redeviendrait aveugle au moment précis où il
    doit parler.
    """

    def _record(self, message: str) -> "logging.LogRecord":
        return logging.LogRecord(
            name="langchain_google_genai._function_utils", level=logging.WARNING,
            pathname=__file__, lineno=1, msg=message, args=(), exc_info=None,
        )

    def test_le_message_defs_est_eteint(self):
        filtre = llm.FiltreDefsInoffensif()
        self.assertFalse(filtre.filter(
            self._record("Key '$defs' is not supported in schema, ignoring")))

    def test_tout_autre_avertissement_du_module_passe(self):
        filtre = llm.FiltreDefsInoffensif()
        for message in (
            "Key 'default' is not supported in schema, ignoring",
            "Only first value for 'allOf' key is supported. Got 2, ignoring!",
            "Value 'None' is not supported in schema, ignoring v=None",
        ):
            with self.subTest(message=message):
                self.assertTrue(filtre.filter(self._record(message)))

    def test_le_filtre_est_reellement_pose_sur_le_bon_logger(self):
        """Un filtre défini mais jamais posé laisserait tout passer — le mode
        de panne le plus probable, et aucun autre test ne le verrait."""
        logger = logging.getLogger("langchain_google_genai._function_utils")
        self.assertTrue(
            any(isinstance(f, llm.FiltreDefsInoffensif) for f in logger.filters),
            "L'import d'agents.llm doit poser FiltreDefsInoffensif sur le "
            "logger de _function_utils.")


if __name__ == "__main__":
    unittest.main()
