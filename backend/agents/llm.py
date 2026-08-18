"""
================================================================================
ACCES AUX MODELES — agents/llm.py
================================================================================

Point de passage UNIQUE de tous les agents vers un modèle de langage. Aucun
agent n'instancie ChatGroq ou ChatGoogleGenerativeAI directement : tout
passe par call_structured() ici.

Pourquoi centraliser :
  - la règle anti-fuite du futur (agents/config.py) est appliquée à chaque
    appel, automatiquement, sans dépendre de la vigilance de l'auteur de
    l'agent ;
  - la cadence (throttle) et les réessais sont écrits une fois pour toutes,
    comme pour Kraken et Groq dans black_litterman.py ;
  - chaque appel est journalisé, ce qui rend la chaîne de décision
    entièrement traçable dans le rapport final.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import Dict, List, Optional, Type

from pydantic import BaseModel

from .config import (
    AUDIT_TEMPERATURE,
    BACKOFF_BASE_SECONDS,
    BACKOFF_MAX_SECONDS,
    GEMINI_FALLBACK_CHAIN,
    GEMINI_MODEL,
    GROQ_MODEL,
    MAX_ATTEMPTS_FORMAT,
    MAX_ATTEMPTS_PER_CALL,
    MAX_ATTEMPTS_TRANSIENT,
    MIN_SECONDS_BETWEEN_CALLS,
    PROVIDER_GEMINI,
    PROVIDER_GROQ,
    RETRY_FORMAT_SECONDS,
    ProviderPolicy,
    gemini_model_for,
)


class FiltreDefsInoffensif(logging.Filter):
    """Éteint UN message du SDK Gemini : « Key '$defs' is not supported ».

    **Il a été prouvé inoffensif avant d'être éteint** — l'ordre compte, on
    ne fait pas taire un avertissement qu'on n'a pas compris. Mesuré le
    2026-08-06 sur les schémas réels du projet : dans
    `langchain_google_genai._function_utils`, `_dict_to_genai_schema` appelle
    `dereference_refs` AVANT `_format_json_schema_to_gapic`. Les `$ref` sont
    donc inlinés d'abord, et la clé `$defs` jetée ensuite est une coquille
    vide : les champs des modèles imbriqués (`AuditFinding.severite/titre/
    detail`, `ArbitrageActif.ticker/vue_retenue_pct/...`) arrivent entiers
    chez Gemini. `test_transport_structure.py` épingle cette preuve — si une
    mise à jour du SDK inversait l'ordre, c'est le test qui le dirait, pas ce
    filtre qui le cacherait.

    Pourquoi l'éteindre alors qu'il est bénin : il sort deux fois par période
    de collecte, au milieu des lignes qui portent la vraie information —
    réessais, quotas, bascules de modèle. Un lecteur du journal l'a signalé
    comme un défaut possible, ce qui est exactement le coût d'un faux signal.

    Le filtre est CHIRURGICAL : tout autre avertissement du même module —
    une clé réellement perdue, un `allOf` tronqué — continue de passer.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        return "'$defs' is not supported" not in record.getMessage()


logging.getLogger("langchain_google_genai._function_utils").addFilter(
    FiltreDefsInoffensif()
)


class AgentLLMError(RuntimeError):
    """Un appel a définitivement échoué après tous les réessais."""


class DailyQuotaExceeded(RuntimeError):
    """
    Quota JOURNALIER épuisé chez un fournisseur (à ne pas confondre avec une
    limite par minute, qui se traite par un simple backoff). Retenter dans
    la minute ne sert à rien : le système doit s'arrêter proprement et
    reprendre plus tard, exactement comme run_backtest_loop le fait déjà
    pour Groq dans le pipeline principal.
    """


# Horodatage monotone du dernier appel PAR FOURNISSEUR : le throttle de
# Gemini ne doit pas ralentir Groq et réciproquement.
_last_call_monotonic: Dict[str, float] = {PROVIDER_GEMINI: 0.0, PROVIDER_GROQ: 0.0}

# Verrou du throttle. Indispensable : LangGraph exécute les noeuds
# parallèles dans des THREADS, et sans verrou plusieurs agents pourraient
# lire le même horodatage et partir en même temps, contournant la limite de
# débit exactement au moment où on en a le plus besoin.
_throttle_lock = threading.Lock()

# Cache des clients : les construire à chaque appel coûte cher et ouvre une
# nouvelle session HTTP à chaque fois. Protégé lui aussi, deux threads
# pouvant demander le même client simultanément.
_client_cache: Dict[tuple, object] = {}
_client_lock = threading.Lock()

# Journal de tous les appels, versé tel quel dans le rapport final pour que
# la chaîne de décision soit inspectable après coup. list.append est atomique
# en CPython, mais le verrou rend l'intention explicite.
CALL_LOG: List[Dict] = []
_log_lock = threading.Lock()

# Modèles Gemini constatés épuisés pour la journée. Partagé entre tous les
# agents : dès qu'un agent découvre qu'un modèle est à sec, les autres
# évitent de gaspiller une requête dessus.
_exhausted_models: set = set()
_exhausted_lock = threading.Lock()

# Schémas pour lesquels ce processus a constaté que l'appel de fonction ne
# passe pas, et qui sont donc servis en mode JSON. Mémorisé une fois pour
# toutes : sans ça, chaque échantillon repaierait la découverte en huit
# tentatives perdues — et un actif n'en a que trois.
_schemas_en_mode_json: set = set()
_mode_json_lock = threading.Lock()


def _pick_available_model(preferred: str) -> Optional[str]:
    """
    Renvoie le modèle attitré s'il est encore disponible, sinon le premier
    modèle de repli qui ne soit pas déjà épuisé, sinon None (tout est à sec).
    """
    with _exhausted_lock:
        if preferred not in _exhausted_models:
            return preferred
        for candidate in GEMINI_FALLBACK_CHAIN:
            if candidate not in _exhausted_models:
                return candidate
        return None


def _build_client(provider: str, temperature: float, model: Optional[str] = None):
    """Instancie (et met en cache) le client LangChain du fournisseur demandé."""
    # La température ne fait pas partie de la clé de cache pour Gemini,
    # puisqu'elle n'y a aucun effet : sinon on créerait un client distinct
    # par température demandée, tous identiques.
    key = (provider, None if provider == PROVIDER_GEMINI else temperature, model)
    with _client_lock:
        if key in _client_cache:
            return _client_cache[key]

        if provider == PROVIDER_GEMINI:
            from langchain_google_genai import ChatGoogleGenerativeAI

            # On ne PASSE PAS temperature à Gemini 3.x : le paramètre y est
            # ignoré (voir GEMINI_IGNORES_TEMPERATURE dans config.py) et le
            # transmettre ne ferait qu'émettre un avertissement à chaque
            # appel, en laissant croire à un contrôle qu'on n'a pas.
            client = ChatGoogleGenerativeAI(model=model or GEMINI_MODEL)
        elif provider == PROVIDER_GROQ:
            from langchain_groq import ChatGroq

            client = ChatGroq(model=model or GROQ_MODEL, temperature=temperature)
        else:
            raise ValueError(f"Fournisseur inconnu : {provider!r}")

        _client_cache[key] = client
        return client


def _log(entry: Dict) -> None:
    """Ajoute une entrée au journal des appels, en sécurité multi-thread."""
    with _log_lock:
        CALL_LOG.append(entry)


def _is_rate_limit(message: str) -> bool:
    lowered = message.lower()
    return "429" in message or "resource_exhausted" in lowered or "rate limit" in lowered


def _is_transient_failure(message: str) -> bool:
    """Échec PASSAGER, qui mérite le budget long : le moment était mauvais,
    pas l'appel. Limite par minute, mais aussi réseau et serveur en
    difficulté — un timeout n'est pas un refus de format, et le compter dans
    le petit budget abandonnerait un échantillon récupérable après trois
    incidents de connexion.

    Les motifs sont des expressions entières, jamais des codes numériques
    nus : « 500 » en substring matcherait le « 500 000 » du quota Groq.
    """
    if _is_rate_limit(message):
        return True
    lowered = message.lower()
    return any(motif in lowered for motif in (
        "timeout", "timed out", "connection error", "connection reset",
        "connection aborted", "service unavailable", "internal server error",
        "bad gateway", "temporarily unavailable", "overloaded",
    ))


def _is_tool_call_failure(message: str) -> bool:
    """Le modèle n'a pas su produire un APPEL DE FONCTION valide.

    À ne pas confondre avec une limite de débit : réessayer à l'identique ne
    sert presque à rien, c'est le transport qu'il faut changer. Constaté sur
    llama-3.1-8b-instant, six tentatives sur six.
    """
    lowered = message.lower()
    return (
        "tool call validation failed" in lowered
        or "failed to call a function" in lowered
        or "tool_use_failed" in lowered
    )


def _resoudre(spec: Dict, defs: Dict) -> Dict:
    """Suit un $ref et aplatit les anyOf/allOf produits par Pydantic."""
    if "$ref" in spec:
        return defs.get(spec["$ref"].rsplit("/", 1)[-1], {})
    for cle in ("allOf", "anyOf", "oneOf"):
        if spec.get(cle):
            fusion = dict(spec)
            fusion.pop(cle)
            fusion.update(_resoudre(spec[cle][0], defs))
            return fusion
    return spec


def _exemple(spec: Dict, defs: Dict):
    """Une valeur d'exemple du bon TYPE pour un champ du schéma.

    L'énum renvoie sa première valeur réelle : montrer une option valide vaut
    mieux qu'un marqueur que le modèle recopierait tel quel.
    """
    spec = _resoudre(spec, defs)
    if spec.get("enum"):
        return spec["enum"][0]
    type_json = spec.get("type")
    if type_json == "number":
        return 0.0
    if type_json == "integer":
        return 0
    if type_json == "boolean":
        return True
    if type_json == "array":
        return [_exemple(spec.get("items") or {}, defs)]
    if type_json == "object":
        return {k: _exemple(v, defs) for k, v in (spec.get("properties") or {}).items()}
    return "..."


def _libelle_type(spec: Dict, defs: Dict) -> str:
    spec = _resoudre(spec, defs)
    if spec.get("enum"):
        options = ", ".join(json.dumps(v, ensure_ascii=False) for v in spec["enum"])
        return f"une valeur parmi {options}"
    return {
        "number": "nombre", "integer": "entier", "boolean": "true ou false",
        "array": "liste", "object": "objet",
    }.get(spec.get("type"), "texte")


def consigne_json(schema: Type[BaseModel]) -> str:
    """Instruction à ajouter au prompt quand on passe en mode JSON.

    Le mode JSON de Groq garantit un objet syntaxiquement VALIDE ; il ne
    connaît pas le schéma. C'est donc au prompt de le porter, et à Pydantic de
    valider derrière. Le mot « JSON » doit y figurer, l'API le refuse sinon.

    **Ne jamais y coller le JSON Schema brut.** Essayé, et échoué : le schéma
    est lui-même un objet avec des clés `description`, `properties`, `title`,
    et llama-3.1-8b-instant renvoyait alors `{"description": "Ce qu'un agent
    d'actif renvoie..."}` — il recopiait la spécification au lieu de la
    remplir. Un modèle de cette taille imite ce qu'on lui montre.

    On lui montre donc un EXEMPLE D'INSTANCE, plus la liste des champs avec
    leur type et ce qu'on attend dedans. La forme à imiter est alors la bonne.
    """
    schema_json = schema.model_json_schema()
    defs = schema_json.get("$defs", {})
    proprietes = schema_json.get("properties", {})

    lignes = []
    for nom, spec in proprietes.items():
        description = _resoudre(spec, defs).get("description") or spec.get("description") or ""
        lignes.append(f'- "{nom}" ({_libelle_type(spec, defs)}) : {description}'.rstrip(" :"))

    exemple = json.dumps(
        {nom: _exemple(spec, defs) for nom, spec in proprietes.items()},
        ensure_ascii=False,
    )

    return (
        "\n\nRéponds UNIQUEMENT par un objet JSON, sans aucun texte avant ni "
        "après, sans bloc de code, sans liste englobante.\n\n"
        "Champs attendus :\n" + "\n".join(lignes) + "\n\n"
        "Forme exacte de la réponse, à reproduire en remplaçant chaque valeur "
        "par la tienne :\n" + exemple
    )


def _is_daily_quota(message: str) -> bool:
    """
    Distingue un quota JOURNALIER d'une limite par minute. Groq nomme
    explicitement "tokens per day (TPD)" ; Gemini parle de "PerDay" dans
    l'identifiant de la métrique dépassée.
    """
    lowered = message.lower()
    return (
        "tokens per day" in lowered
        or "tpd" in lowered
        or "perday" in lowered
        or "requests per day" in lowered
    )


def _throttle(provider: str) -> None:
    """
    Fait respecter l'espacement minimum entre deux DEPARTS d'appel vers le
    même fournisseur, y compris quand plusieurs agents tournent en parallèle.

    Le verrou est tenu pendant l'attente (pour que deux threads ne se
    croient pas tous les deux autorisés à partir), mais relâché AVANT
    l'appel lui-même : les requêtes peuvent donc se chevaucher en vol, seuls
    leurs départs sont espacés. C'est bien du limiteur de débit, pas de la
    sérialisation pure.
    """
    min_gap = MIN_SECONDS_BETWEEN_CALLS.get(provider, 1.0)
    with _throttle_lock:
        elapsed = time.monotonic() - _last_call_monotonic.get(provider, 0.0)
        if elapsed < min_gap:
            time.sleep(min_gap - elapsed)
        _last_call_monotonic[provider] = time.monotonic()


def call_structured(
    *,
    prompt: str,
    schema: Type[BaseModel],
    policy: ProviderPolicy,
    produces_views: bool,
    agent_name: str,
    temperature: Optional[float] = None,
) -> BaseModel:
    """
    Interroge le modèle AUTORISE pour ce type d'agent et renvoie un objet
    Pydantic validé.

    produces_views : True si la réponse alimente une vue de marché (donc
    soumise à la règle anti-fuite du futur), False pour un agent auditeur
    ou narrateur. Ce paramètre n'est pas décoratif : c'est lui qui
    détermine le modèle réellement appelé.

    Chaque agent a son modèle attitré (MODEL_BY_AGENT), parce que le quota
    gratuit Gemini se compte PAR MODELE. Si ce modèle est épuisé pour la
    journée, on bascule automatiquement sur le suivant encore disponible
    (GEMINI_FALLBACK_CHAIN) plutôt que d'abandonner l'agent.

    Aucun repli INVENTE pour autant : basculer de modèle reste une vraie
    réponse d'un vrai modèle. Quand tous les modèles sont à sec, l'appel
    lève DailyQuotaExceeded — attendre quelques secondes n'y changerait rien.
    """
    provider = policy.provider_for(produces_views=produces_views)
    if temperature is None:
        temperature = AUDIT_TEMPERATURE

    model_name = gemini_model_for(agent_name) if provider == PROVIDER_GEMINI else GROQ_MODEL
    last_error = ""

    # Deux compteurs, pas un. Un 429 (ou un timeout) et un JSON mal formé
    # demandent des réponses opposées — attendre longtemps dans un cas,
    # abandonner vite dans l'autre — et les mélanger fait qu'un actif noyé
    # sous les 429 épuise le budget que le format aurait mérité, ou l'inverse.
    # Voir les deux constantes dans config.py.
    essais_transitoires = 0
    essais_format = 0

    for attempt in range(1, MAX_ATTEMPTS_PER_CALL + 1):
        # Si le modèle courant a été marqué épuisé (par cet agent ou par un
        # autre tournant en parallèle), on prend le suivant sans même tenter
        # l'appel : inutile de gaspiller une requête et 40s de backoff.
        if provider == PROVIDER_GEMINI:
            replacement = _pick_available_model(model_name)
            if replacement is None:
                raise DailyQuotaExceeded(
                    f"[{agent_name}] Tous les modèles Gemini configurés sont épuisés pour "
                    f"aujourd'hui (20 requêtes/jour/modèle sur le palier gratuit). "
                    f"Modèles à sec : {sorted(_exhausted_models)}."
                )
            if replacement != model_name:
                print(f"   [{agent_name}] {model_name} épuisé -> bascule sur {replacement}")
                model_name = replacement
        _throttle(provider)
        started = time.monotonic()
        try:
            client = _build_client(provider, temperature, model_name)
            with _mode_json_lock:
                en_mode_json = schema.__name__ in _schemas_en_mode_json
            methode = "json_mode" if en_mode_json else "function_calling"
            # Le mode JSON ne connaît pas le schéma : c'est le prompt qui le
            # porte, et Pydantic qui valide derrière.
            question = (prompt + consigne_json(schema)) if en_mode_json else prompt
            result = client.with_structured_output(schema, method=methode).invoke(question)
            if result is None:
                # Cas observé sur les sorties structurées : réponse vide et
                # non levée. On la traite comme un échec réessayable plutôt
                # que de laisser un None se propager dans la chaîne.
                raise ValueError("Le modèle a renvoyé une réponse structurée vide.")

            _log({
                "agent": agent_name,
                "provider": provider,
                "modele": model_name,
                "temperature": temperature,
                "produit_des_vues": produces_views,
                "tentatives": attempt,
                "essais_transitoires": essais_transitoires,
                "essais_format": essais_format,
                "duree_s": round(time.monotonic() - started, 2),
                "transport": methode,
                "statut": "ok",
            })
            return result

        except Exception as exc:  # noqa: BLE001 — on trie l'erreur juste après
            message = str(exc)
            last_error = f"{type(exc).__name__}: {message[:300]}"

            if _is_daily_quota(message):
                _log({
                    "agent": agent_name, "provider": provider, "modele": model_name,
                    "statut": "quota_journalier", "detail": message[:300],
                })
                if provider == PROVIDER_GROQ:
                    # Groq n'a qu'un modèle ici : rien vers quoi basculer.
                    raise DailyQuotaExceeded(
                        f"[{agent_name}] Quota journalier Groq épuisé : {message[:200]}"
                    ) from exc

                # Gemini : ce modèle-là est à sec, on le note et la
                # prochaine itération de la boucle basculera sur un autre.
                with _exhausted_lock:
                    _exhausted_models.add(model_name)
                if _pick_available_model(model_name) is None:
                    raise DailyQuotaExceeded(
                        f"[{agent_name}] Tous les modèles Gemini sont épuisés pour aujourd'hui "
                        f"({sorted(_exhausted_models)}). Le quota se réinitialise à minuit, "
                        "heure du Pacifique."
                    ) from exc
                continue  # bascule immédiate, sans backoff : ce n'est pas un souci de débit

            if _is_tool_call_failure(message):
                with _mode_json_lock:
                    nouveau = schema.__name__ not in _schemas_en_mode_json
                    _schemas_en_mode_json.add(schema.__name__)
                if nouveau:
                    print(f"   [{agent_name}] appel de fonction refusé par le modèle "
                          f"-> bascule en mode JSON pour {schema.__name__}")
                    _log({
                        "agent": agent_name, "provider": provider, "modele": model_name,
                        "statut": "bascule_json", "schema": schema.__name__,
                        "detail": last_error,
                    })
                    continue  # sans backoff : ce n'est pas un souci de débit

            # Classement de l'échec, et c'est lui qui décide du budget consommé.
            if _is_transient_failure(message):
                essais_transitoires += 1
                restants = MAX_ATTEMPTS_TRANSIENT - essais_transitoires
                nature, plafond = "transitoire", MAX_ATTEMPTS_TRANSIENT
                # Le backoff suit le nombre d'échecs transitoires essuyés, pas
                # le numéro de tentative : sinon un premier échec de format
                # ferait démarrer l'attente à 8 s pour un 429 qui n'en méritait
                # que 4.
                wait = min(BACKOFF_BASE_SECONDS * (2 ** (essais_transitoires - 1)),
                           BACKOFF_MAX_SECONDS)
            else:
                essais_format += 1
                restants = MAX_ATTEMPTS_FORMAT - essais_format
                nature, plafond = "format", MAX_ATTEMPTS_FORMAT
                wait = RETRY_FORMAT_SECONDS

            if restants <= 0 or attempt == MAX_ATTEMPTS_PER_CALL:
                _log({
                    "agent": agent_name, "provider": provider, "modele": model_name,
                    "statut": "echec", "tentatives": attempt, "nature": nature,
                    "essais_transitoires": essais_transitoires,
                    "essais_format": essais_format,
                    "detail": last_error,
                })
                raise AgentLLMError(
                    f"[{agent_name}] Echec définitif ({nature}) après {attempt} tentative(s) "
                    f"— {essais_transitoires} transitoire(s), {essais_format} de format — "
                    f"({provider}/{model_name}) : {last_error}"
                ) from exc

            # Le coût est annoncé à chaque ligne : combien il reste dans CE
            # budget, et pourquoi. Un journal qui n'affiche qu'un compteur
            # global laisse croire qu'on réessaie utilement alors qu'on
            # repaie huit fois le même refus de format.
            print(f"   [{agent_name}] échec {nature} "
                  f"({plafond - restants}/{plafond}) : {last_error[:90]} "
                  f"-> nouvelle tentative dans {wait:.0f}s")
            time.sleep(wait)

    raise AgentLLMError(f"[{agent_name}] Sortie de boucle inattendue : {last_error}")


def models_used_by(agent_name: str) -> str:
    """
    Modèle(s) RELLEMENT utilisé(s) par un agent, lu dans le journal des
    appels et non dans la configuration : après une bascule de quota, le
    modèle attitré n'est plus celui qui a répondu, et un rapport de
    traçabilité qui afficherait la configuration mentirait.
    """
    with _log_lock:
        used = [e["modele"] for e in CALL_LOG
                if e.get("agent") == agent_name and e.get("statut") == "ok"]
    # dict.fromkeys : dédoublonne en conservant l'ordre d'utilisation.
    return ", ".join(dict.fromkeys(used)) if used else "aucun appel réussi"


def describe_providers(policy: ProviderPolicy) -> Dict[str, str]:
    """Résumé lisible de qui répond à quoi, pour l'en-tête du rapport."""
    return {
        "mode": policy.mode,
        "modele_vues": (
            f"{GROQ_MODEL} (Groq)" if policy.provider_for(produces_views=True) == PROVIDER_GROQ
            else f"{GEMINI_MODEL} (Gemini)"
        ),
        "modele_audit": f"{GEMINI_MODEL} (Gemini)",
        # AFFICHÉ par le dashboard et l'app : c'est la règle anti-fuite du
        # futur, expliquée à qui regarde l'écran. En anglais comme les
        # interfaces ; les PROMPTS, eux, ne bougent pas — les traduire
        # changerait les sorties d'agents.
        "regle": (
            "In backtest, views must come from Llama (knowledge cutoff late 2023): "
            "Gemini knows the tested period and would bias the test. The auditor "
            "agents, which produce no view, use Gemini in both modes."
        ),
    }
