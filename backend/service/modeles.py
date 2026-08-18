"""Les corps de requête, déclarés plutôt qu'analysés à la main.

**Ce que ces modèles remplacent.** Chaque route POST commençait par une dizaine
de lignes de `int(corps.get("horizon_jours", 180))` dans un `try/except`, avec
ses bornes écrites en clair au milieu de la logique. Ça marchait — et chaque
champ ajouté était une occasion de plus d'oublier une borne, dans un fichier où
personne ne relit le haut des fonctions.

**Où s'arrête la validation déclarée, et pourquoi.** Les règles de FORME sont
ici : types, bornes numériques, valeurs par défaut. Les règles de DOMAINE
restent à leur source :

- les profils de risque valides viennent de `risk_guard.PROFILS` ;
- les contraintes du profil utilisateur (capital positif, horizon plus long
  qu'un rebalancement, devise connue) viennent de `recommendation.UserProfile`.

Les recopier ici en `Enum` ou en `field_validator` donnerait deux déclarations
de la même règle, et la seconde survivrait au changement de la première — c'est
exactement le doublon que `chemins.py` et `_bareme_tout_compris` existent pour
supprimer ailleurs dans ce projet.

Conséquence pour l'appelant : une erreur de forme et une erreur de domaine
répondent **toutes deux 400**, avec la même enveloppe `{"error": ...}`. FastAPI
répondrait 422 aux premières ; `app.py` les ramène à 400, parce que trois codes
d'erreur imposeraient trois branches de lecture aux quatre clients et que c'est
là que naissent les écrans qui affichent « undefined ».
"""

from pydantic import BaseModel, ConfigDict, Field, field_validator

# Borne de longueur des listes reçues. `actifs_autorises` est le seul champ
# liste, filtré ensuite contre les cinq tickers du projet : au-delà d'une
# poignée d'entrées, une requête ne fait que gonfler le corps à analyser sans
# rien changer au résultat. La borne transforme un corps volumineux en 400
# clair au lieu d'un travail silencieux. 64 couvre très largement tout usage
# légitime (5 actifs).
MAX_LONGUEUR_LISTE = 64

# Bornes d'Idzorek. À 0 l'incertitude de la vue est infinie, à 1 elle est nulle
# et Ω devient singulière : le posterior colle EXACTEMENT à la vue et le prior
# de marché disparaît. On refuse plutôt que de renvoyer une erreur d'algèbre
# linéaire que le client ne saurait pas interpréter.
#
# Voir `experiments/preenregistrements/14-plafond-de-confiance.md` : la même
# dégénérescence se produit en production quand la dispersion mesurée est nulle.
CONFIANCE_MIN_CURSEUR = 0.01
CONFIANCE_MAX_CURSEUR = 0.99


class CorpsRecompute(BaseModel):
    """`POST /api/recompute` — rejouer Black-Litterman avec des vues à la main.

    Les vues sont en POINTS DE POURCENTAGE, comme partout où un humain les lit.
    La conversion en fraction se fait dans la route, une seule fois.
    """

    # `allow_inf_nan=False` : un flottant non fini (`NaN`, `inf`, `1e400`) est
    # rejeté À LA VALIDATION — donc un 400 clair — au lieu de traverser jusqu'à
    # l'optimiseur et d'y produire un 500. Constaté en test de sécurité :
    # `views_pct: {"BTC-USD": "nan"}` remontait « The server produced a
    # non-serialisable value » en 500, une erreur d'APPELANT déguisée en panne
    # serveur.
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    views_pct: dict[str, float] = Field(
        default_factory=dict,
        description="Vue par actif, en points de pourcentage sur l'horizon "
                    "du modèle. Exemple : {\"BTC-USD\": 2.5}.",
    )
    confidences: dict[str, float] = Field(
        default_factory=dict,
        description="Confiance par actif, dans [0,1]. Ignorée si "
                    "`ai_confidence_weight` est fourni.",
    )
    # ⚠ Les bornes sont déclarées pour le SCHÉMA (donc pour `/docs`) mais pas
    # comme contraintes `ge`/`le` de Pydantic, et c'est délibéré : une
    # contrainte `Field(ge=…)` s'exécute AVANT les `field_validator` et
    # court-circuite le message ci-dessous. Mesuré en exerçant la route — la
    # première version portait les deux, et le validateur n'a jamais tourné :
    # du code mort qui avait l'air de protéger quelque chose.
    ai_confidence_weight: "float | None" = Field(
        default=None,
        description="Le curseur unique du dashboard : une seule confiance "
                    "appliquée à tous les actifs. Prime sur `confidences`.",
        json_schema_extra={"minimum": CONFIANCE_MIN_CURSEUR,
                           "maximum": CONFIANCE_MAX_CURSEUR},
    )

    @field_validator("ai_confidence_weight")
    @classmethod
    def _bornes_idzorek(cls, valeur):
        """Le message compte autant que la borne.

        « Input should be less than or equal to 0.99 » n'apprend rien : la
        raison de la borne n'est pas une préférence, c'est une dégénérescence
        du modèle, et un appelant ne peut pas la deviner.
        """
        if valeur is not None and not CONFIANCE_MIN_CURSEUR <= valeur <= CONFIANCE_MAX_CURSEUR:
            raise ValueError(
                f"must be within [{CONFIANCE_MIN_CURSEUR}, {CONFIANCE_MAX_CURSEUR}]: "
                "at the exact bounds Idzorek degenerates (Ω zero or infinite), "
                "and the market prior disappears without any value being wrong."
            )
        return valeur


class CorpsRecommandation(BaseModel):
    """`POST /api/recommend` — traduire une allocation en montants pour quelqu'un.

    Aucune borne de domaine ici : elles vivent dans `recommendation.UserProfile`,
    qui est la déclaration du projet et refuse déjà un capital négatif, une
    devise inconnue ou un horizon plus court qu'un rebalancement. Les répéter
    donnerait deux vérités sur la même règle.
    """

    # `allow_inf_nan=False` : même raison que `CorpsRecompute`. `capital=NaN`
    # et `capital=1e400` passaient le contrôle `capital <= 0` de `UserProfile`
    # (NaN n'est ni positif ni négatif) puis échouaient en `int()` au fond du
    # calcul — un 500 `{"error": "ValueError: cannot convert float NaN to
    # integer"}` sur la seule route qui sort des euros. Rejeté ici en 400.
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    capital: float = Field(
        default=0.0, description="Montant à répartir, dans la devise indiquée.")
    devise: str = Field(default="EUR", description="EUR, USD…")
    profil_risque: str = Field(
        default="modere",
        description="Identifiant d'un profil de `risk_guard.PROFILS`. "
                    "`GET /api/profiles` en donne les bornes chiffrées.")
    horizon_jours: int = Field(
        default=180,
        description="Horizon de détention. Il DÉCIDE d'un calcul — nombre de "
                    "rebalancements à venir et friction cumulée — et n'est pas "
                    "seulement stocké.")
    rebalancement_jours: int = Field(
        default=30, description="Période de rebalancement. 30 dans le backtest.")
    actifs_autorises: "list[str] | None" = Field(
        default=None,
        max_length=MAX_LONGUEUR_LISTE,
        description="Restreint l'univers. `null` = les cinq actifs du projet.")
    contraintes: "ContraintesEntrantes | None" = Field(
        default=None,
        description="Les BORNES de l'utilisateur (exclusions, min, max). "
                    "Intersectées avec celles du profil : la plus stricte "
                    "gagne. `null` = comportement historique inchangé.")


class PortefeuilleAffiche(BaseModel):
    """Le portefeuille que l'utilisateur a SOUS LES YEUX, joint à sa question.

    ⚠️ **Pourquoi le client fournit ce contexte au lieu que le serveur le
    relise en base.** Ce n'est pas une facilité, c'est la seule version
    correcte : la question « pourquoi cette allocation ? » porte sur ce qui est
    À L'ÉCRAN — souvent une recommandation qui vient d'être calculée et que
    personne n'a encore sauvegardée. Un serveur qui irait chercher la dernière
    version enregistrée expliquerait un AUTRE portefeuille que celui affiché,
    et l'utilisateur n'aurait aucun moyen de s'en apercevoir.

    ⚠️ **Ces valeurs ne sont donc pas dignes de confiance, et elles n'ont pas
    besoin de l'être.** Elles ne servent qu'à composer une explication rendue à
    CELUI qui les a envoyées : aucune n'est stockée, aucune n'entre dans un
    calcul, aucune ne traverse vers un autre utilisateur. Un contexte fabriqué
    ne trompe que son auteur. Ce qui doit être borné ici, c'est la TAILLE et la
    FORME — pour qu'un corps hostile ne devienne pas un prompt de plusieurs
    pages sur le quota du propriétaire.
    """

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    allocation: dict[str, float] = Field(
        default_factory=dict,
        description="Poids par actif, entre 0 et 1, tels qu'affichés.")
    market_date: "str | None" = Field(
        default=None, max_length=40,
        description="Date de marché portée par la recommandation.")
    engine_version: "str | None" = Field(
        default=None, max_length=120,
        description="Identifiant de moteur porté par la recommandation.")

    @field_validator("allocation")
    @classmethod
    def _borne_lallocation(cls, valeur):
        """Cinq actifs suffisent ; la borne est là pour le corps hostile.

        Les poids sont bornés à [0,1] parce qu'ils sont FORMATÉS en
        pourcentage dans le contexte : un `1e12` y écrirait une ligne de
        chiffres qui ne dit plus rien et gonfle l'invite pour rien.
        """
        if len(valeur) > MAX_LONGUEUR_LISTE:
            raise ValueError(
                f"too many assets (max {MAX_LONGUEUR_LISTE})")
        for ticker, poids in valeur.items():
            if len(ticker) > 32:
                raise ValueError("asset names are bounded to 32 characters")
            if not 0.0 <= poids <= 1.0:
                raise ValueError(
                    f"weight for {ticker} must be a share between 0 and 1")
        return valeur


class CorpsAssistant(BaseModel):
    """`POST /api/assistant` — une question, et ce que l'écran montre.

    La LONGUEUR de la question n'est pas déclarée ici, et c'est délibéré :
    `assistant.LONGUEUR_MAX_QUESTION` est la déclaration, et la répéter
    donnerait deux vérités sur la même borne. Le corps entier est de toute
    façon plafonné à 64 Ko par `app.MAX_CORPS_OCTETS`, avant tout parseur.
    """

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    question: str = Field(description="Ce que l'utilisateur demande.")
    portefeuille: "PortefeuilleAffiche | None" = Field(
        default=None, description="Le portefeuille affiché, s'il y en a un.")
    # Le MÊME modèle que celui de `/api/recommend` : ce sont les mêmes
    # préférences, et leur donner deux formes selon la route ferait diverger
    # les deux lectures au premier champ ajouté.
    preferences: "ContraintesEntrantes | None" = Field(
        default=None, description="Les règles de l'utilisateur, s'il en a.")


class ContraintesEntrantes(BaseModel):
    """Les préférences de l'utilisateur, telles qu'elles arrivent du réseau.

    ⚠️ Ce modèle borne la TAILLE et la FORME ; la sémantique (une part est
    entre 0 et 1, un actif inconnu est refusé, un minimum ne dépasse pas un
    maximum) reste dans `contraintes.ContraintesUtilisateur`. Deux endroits
    qui valident la même règle finissent par diverger — et c'est celui du
    moteur qui doit avoir le dernier mot, puisque le dashboard HTML et les
    apps mobiles l'empruntent sans passer par Pydantic.

    `extra="forbid"` : une clé inconnue est refusée plutôt qu'ignorée. Un
    `poids_maximum` mal orthographié qui passerait en silence donnerait un
    portefeuille sans la contrainte que l'utilisateur croit avoir posée.
    """

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    exclus: "list[str] | None" = Field(
        default=None, max_length=MAX_LONGUEUR_LISTE,
        description="Tickers à exclure complètement (poids forcé à 0).")
    poids_min: "dict[str, float] | None" = Field(
        default=None, description="Part minimale par actif, entre 0 et 1.")
    poids_max: "dict[str, float] | None" = Field(
        default=None, description="Part maximale par actif, entre 0 et 1.")

    @field_validator("poids_min", "poids_max")
    @classmethod
    def _borne_le_nombre_dactifs(cls, valeur):
        """Les deux DICTIONNAIRES sont bornés, pas seulement la liste.

        ⚠️ Trouvé en relisant la route de l'assistant : `exclus` portait sa
        borne depuis le premier jour, `poids_min` et `poids_max` non. Sur
        `/api/recommend` la conséquence restait faible — `ContraintesUtilisateur`
        refuse ensuite tout ticker inconnu. Sur `/api/assistant`, en revanche,
        ces clés entrent DIRECTEMENT dans l'invite envoyée au modèle : un corps
        de 64 Ko (le plafond du serveur) porte quelques milliers d'entrées, donc
        une invite de plusieurs dizaines de kilo-octets payée sur le quota du
        propriétaire. Une borne à 64 couvre très largement les cinq actifs du
        projet.
        """
        if valeur is not None and len(valeur) > MAX_LONGUEUR_LISTE:
            raise ValueError(
                f"too many assets (max {MAX_LONGUEUR_LISTE})")
        return valeur


class CorpsSuppressionCompte(BaseModel):
    """`POST /api/account/delete` — la confirmation, et rien d'autre.

    ⚠️ **Aucun identifiant d'utilisateur n'est accepté ici**, et c'est le point
    de sécurité du modèle : le compte supprimé est celui du `sub` VÉRIFIÉ du
    jeton. Un champ `user_id` dans ce corps donnerait à tout porteur de compte
    le pouvoir de supprimer n'importe quel autre — la faille la plus banale de
    cette famille de routes. `extra="forbid"` fait rejeter en 400 toute clé
    qu'on tenterait d'y glisser.

    La confirmation est l'adresse du compte, recopiée à la main. Elle est
    comparée à celle du JETON ; la comparer à une adresse fournie ailleurs
    dans le corps en ferait une formalité qu'on remplit avec ce qu'on vient
    d'écrire.
    """

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    confirmation: str = Field(
        ...,
        max_length=320,  # la longueur maximale d'une adresse (RFC 5321)
        description="L'adresse du compte, recopiée exactement.",
    )
