/**
 * Types du contrat d'API, calqués sur les JSON produits par Python
 * (agents_report.json et backtest_results.json).
 *
 * Ils sont volontairement PARTIELS et tolérants : on ne déclare que ce que
 * l'interface consomme réellement, et les champs susceptibles d'être absents
 * (rapport produit avant l'ajout d'un diagnostic, agent tombé en cours
 * d'exécution) sont optionnels. Un front qui plante parce que le backend a
 * gagné un champ est un front mal typé.
 */

/** Diagnostic Black-Litterman pour un actif — le coeur du modèle. */
export interface AssetDiagnostic {
  /** Rendement d'équilibre implicite du marché, annualisé. */
  prior: number;
  /** Vue de l'IA telle qu'injectée, à l'horizon de prédiction. */
  view: number;
  /** La même vue ramenée à l'année : seule grandeur comparable au prior. */
  view_annualized: number;
  /** Synthèse Black-Litterman du prior et de la vue, annualisée. */
  posterior: number;
  /** Confiance [0,1], mesurée sur la dispersion des échantillons. */
  confidence: number;
  /** Déplacement effectif prior → posterior, en points de rendement. */
  shift: number;
  market_cap: number;
  /** Ecart-type annualisé du prior. */
  volatility: number;
  /**
   * Ecart-type annualisé du posterior. Optionnel : les rapports produits
   * avant l'ajout de ce champ ne l'ont pas, et l'interface retombe alors sur
   * la volatilité du prior plutôt que de refuser de s'afficher.
   */
  posterior_volatility?: number;
}

export interface BLDiagnostics {
  risk_aversion_delta: number;
  horizon_days: number | null;
  views_are_annualized: boolean;
  per_asset: Record<string, AssetDiagnostic>;
}

export interface MacroBrief {
  regime: "risk-on" | "risk-off" | "neutre" | string;
  synthese: string;
  facteurs_favorables: string[];
  facteurs_defavorables: string[];
}

export interface AssetAgent {
  ticker: string;
  agent: string;
  specialite: string;
  vue_moyenne_pct: number;
  dispersion_pct: number;
  confiance: number;
  signal_majoritaire: string;
  raisonnement: string;
  risque_principal: string;
  echantillons_pct: number[];
  n_echantillons_reussis: number;
  modele: string;
}

export interface ChiefDecision {
  lecture_globale: string;
  desaccords_notables: string[];
  niveau_de_conviction: string;
}

export interface Providers {
  mode: string;
  modele_vues: string;
  modele_audit: string;
  regle: string;
}

export interface AgentsReport {
  genere_le: string;
  mode: string;
  date_analyse: string;
  fenetre_debut: string;
  horizon_jours: number;
  tickers: string[];
  fournisseurs?: Providers;
  duree_execution_s: number;
  macro?: MacroBrief | null;
  agents_actifs: AssetAgent[];
  agent_mere?: ChiefDecision | null;
  vues_consolidees: Record<string, { vue_pct: number; confiance: number; source: string }>;
  allocation: Record<string, number>;
  /** Scénario courant : vues injectées telles quelles (horizon 30 jours). */
  bl_diagnostics?: BLDiagnostics | null;
  /** Scénario alternatif : mêmes vues ramenées à l'année avant injection. */
  bl_diagnostics_annualized?: BLDiagnostics | null;
  allocation_annualized?: Record<string, number> | null;
  n_appels_llm: number;
  erreurs: string[];
}

export interface StrategyMetrics {
  /** NET de frais et de glissement. C'est le chiffre publié du rapport. */
  cumulative_return: number;
  /** BRUT — avant coûts. Les confondre est la faute la plus fréquente du
   *  projet : sur la stratégie IA, l'écart vaut 3,7 points et il inverse le
   *  classement. Toujours étiqueter lequel des deux on affiche. */
  gross_cumulative_return: number;
  annualized_volatility: number;
  sharpe_ratio: number;
  max_drawdown: number;
  avg_turnover: number;
  total_cost: number;
}

export interface PeriodDetail {
  rebalance_date: string;
  next_date: string;
  returns: Record<string, number>;
  weights: Record<string, Record<string, number>>;
  actual_returns: Record<string, number>;
}

export interface BacktestResults {
  generated_at: string;
  n_periods_collected: number;
  n_periods_planned: number;
  tickers: string[];
  metrics_by_strategy: Record<string, StrategyMetrics>;
  strategy_labels: Record<string, string>;
  period_details: PeriodDetail[];
  gaps: string[][];
  avg_period_days: number;
  mae_ai: number;
  mae_naive: number;
  hit_rate: number;
}

/* ───────────────────── L'état du marché à la date du jour ─────────────────
 *
 * TROIS horloges cohabitent dans ce projet, et les confondre est la seule
 * façon de mentir sans écrire un chiffre faux :
 *
 *   1. le MARCHÉ — recalculé à chaque lancement, à la date du système ;
 *   2. les VUES — datées, produites par un appel de modèle un jour donné ;
 *   3. la RECHERCHE — les 31 périodes publiées, gelées par principe.
 *
 * Le site affichait `date_analyse` comme si c'était l'état du marché. Quatre
 * jours plus tard, il montrait toujours le même prix du Bitcoin sans que rien
 * ne le signale. Ces types existent pour que ça ne puisse plus arriver : la
 * fraîcheur est une donnée du contrat, pas une supposition du lecteur.
 */

export interface MarketAsset {
  prix: number;
  /** Variation sur l'horizon du modèle — la seule comparable au prior. */
  variation_horizon: number;
  /** Variation sur toute la fenêtre d'estimation. */
  variation_fenetre: number;
  market_cap: number;
  volatilite_horizon: number;
  /** Rendement d'équilibre implicite, à l'horizon. */
  prior: number;
}

export interface ViewsFreshness {
  disponibles: boolean;
  /** Présent seulement si `disponibles` est faux. */
  pourquoi?: string;
  commande: string;
  datees_du?: string;
  age_jours?: number;
  horizon_annonce_jours?: number;
  /** Vrai quand l'âge dépasse l'horizon que les vues annonçaient. */
  hors_de_leur_horizon?: boolean;
  mode?: string;
  modele?: string;
  valeurs?: Record<string, number>;
  confiances?: Record<string, number>;
}

export interface TodayState {
  date_du_jour: string;
  /** Dernière date réellement cotée : la bougie du jour est en cours. */
  derniere_cotation: string;
  cotation_du_jour_disponible: boolean;
  fenetre: { debut: string; fin: string; jours: number; lookback_demande: number };
  horizon_jours: number;
  tickers: string[];
  marche: Record<string, MarketAsset>;
  poids_equilibre: Record<string, number>;
  risk_aversion_delta: number;
  /** Toujours 0 : le prior d'équilibre ne coûte pas un appel de modèle. */
  appels_de_modele: number;
  vues: ViewsFreshness;
  avertissements: string[];
  posterior?: {
    allocation?: Record<string, number>;
    bl_diagnostics?: BLDiagnostics;
    part_du_chemin_vers_la_vue?: number;
    vues_datees_du?: string;
    age_des_vues_jours?: number;
    erreur?: string;
  };
}

/**
 * Robustesse : bootstrap et jackknife. Type volontairement partiel — on ne
 * déclare que les champs réellement affichés, et les clés de duel portent des
 * espaces, donc l'accès se fait par index.
 */
export interface Duel {
  ecart_observe: number;
  probabilite_a_bat_b: number;
  ecart_ic95_bas: number;
  ecart_ic95_haut: number;
  zero_dans_ic95: boolean;
}

export interface Jackknife {
  ecart_log_cumule: number;
  n_periodes: number;
  n_periodes_qui_inversent_le_signe: number;
  indices_les_plus_influents: number[];
  contributions_les_plus_influentes: number[];
  ecart_sans_la_plus_influente: number;
  verdict: string;
}

/** Un régime de marché : la seule piste du projet qui survit au bootstrap. */
export interface Regime {
  n_periodes: number;
  rendement_moyen_par_periode: Record<string, number>;
  classement: string[];
  rang_ia: number;
  ecart_type: Record<string, number>;
}

export interface RobustnessReport {
  n_periodes: number;
  n_tirages_bootstrap: number;
  duels: Record<string, Duel>;
  jackknife: Record<string, Jackknife>;
  /** Clés : `haussier`, `lateral`, `baissier`. */
  regimes?: Record<string, Regime>;
  /**
   * Le seuil de ±10 % a été choisi SUR ces données. Le balayer est ce qui
   * distingue une piste d'un artefact — sans lui, le classement par régime
   * n'est qu'un découpage qui s'est bien passé.
   */
  sensibilite_seuil_regime?: {
    par_seuil: Record<string, Record<string, { rang_ia: number; n_periodes: number }>>;
    [k: string]: unknown;
  };
  etiquettes_regimes?: { rebalance_date: string; regime: string; rendement_btc: number }[];
  lecture?: string[];
}

/* ───────────────────── Les analyses qui mettent le projet à l'épreuve ─────
 *
 * Ce sont les résultats NÉGATIFS : la consistance qui ne mesure pas la
 * fiabilité, et un classement qui bascule à 0,008 % de frais. Ils font la
 * moitié de la démonstration, et un seul écran était jusqu'ici le seul
 * client à les exposer.
 */

/** Une corrélation de rang, avec son seuil. Jamais l'un sans l'autre : un ρ
 *  sans sa p-valeur laisse croire à un résultat là où il n'y en a pas. */
export interface Correlation {
  spearman_rho: number;
  spearman_p: number;
  pearson_r?: number;
  pearson_p?: number;
  n?: number;
}

/** Une tranche de confiance : combien d'observations, et l'erreur dedans. */
export interface CalibrationBucket {
  tranche: number;
  n: number;
  confiance_min: number;
  confiance_max: number;
  confiance_moyenne: number;
  mae: number;
  mae_naive: number;
  /** Écart de MAE avec l'extrapolation naïve. Positif = l'IA fait mieux. */
  avantage_naive: number;
  direction_correcte: number;
}

/** Corrélation partielle : le contrôle décisif de la calibration. */
export interface CorrelationPartielle {
  rho_partiel: number;
  p: number;
}

export interface CalibrationReport {
  campagne: string;
  n_periodes: number;
  n_observations: number;
  mae_globale: number;
  mae_naive_globale: number;
  /** Chiffre GROUPÉ — porté par USDT seul. Ne jamais le citer isolément. */
  global: Correlation;
  hors_stablecoin: Correlation;
  buckets_tous: CalibrationBucket[];
  buckets_hors_stablecoin: CalibrationBucket[];
  permutation: {
    rho_observe: number;
    rho_null_moyen: number;
    rho_null_ecart_type: number;
    p_value_unilateral: number;
    n_permutations: number;
  };
  par_actif: Record<
    string,
    {
      n: number;
      confiance_moyenne: number;
      confiance_ecart_type: number;
      mae: number;
      mae_naive: number;
      spearman_rho: number;
      spearman_p: number;
    }
  >;
  /** Ce que la confiance mesure vraiment : l'ampleur de la vue, pas l'erreur. */
  confusion: Record<string, Correlation>;
  /** Une fois l'ampleur neutralisée, il ne reste rien. C'est le verdict. */
  information_residuelle: Record<string, Correlation | CorrelationPartielle>;
}

/** Un palier de la grille de frais : le classement complet à ce taux. */
export interface FeeStep {
  /** Taux tout compris (frais + glissement). Seule leur somme compte. */
  taux: number;
  net: Record<string, number>;
  sharpe: Record<string, number>;
  cout_total: Record<string, number>;
  classement: string[];
  rang_ia: number;
  devant_ia: string[];
}

export interface FeesReport {
  campagne: string;
  n_periodes: number;
  taux_publie: number;
  note_modele: string;
  /** Les stratégies à afficher, dans l'ordre voulu par Python. */
  ordre_colonnes: string[];
  paliers: FeeStep[];
  /** Les taux où le classement change — le cœur du résultat. */
  bascules: { libelle: string; taux: number }[];
  /** [libellé, taux] : des barèmes réels pour situer les bascules. */
  ancrages: [string, number][];
  /** Balayage fin (201 pas) : c'est lui qui permet de faire glisser un curseur. */
  grille?: { taux: number; net: Record<string, number>; rang_ia: number }[];
}

/* ───────────────────── Le rapport de risque ───────────────────── */

export interface TailLoss {
  var_1j: number;
  cvar_1j: number;
  var_gaussienne_1j: number;
  /** VaR mise à l'échelle en √t. Elle se trompe dans les DEUX sens. */
  var_horizon_racine_t: number;
  cvar_horizon_racine_t: number;
  /** VaR mesurée sur fenêtres glissantes — c'est celle-ci qu'on cite. */
  var_horizon_empirique: number | null;
}

export interface Concentration {
  hhi: number;
  /** 1/HHI : « tu détiens l'équivalent d'un actif et demi ». */
  nombre_effectif_actifs: number;
  poids_max: number;
  actif_principal: string;
  part_stablecoins: number;
}

export interface StressScenario {
  nom: string;
  type: string;
  note: string;
  chocs: Record<string, number>;
  /** Somme pondérée des chocs — exact pour du comptant sans levier. */
  impact_portefeuille: number;
}

export interface RiskReport {
  fenetre: { debut: string; fin: string; jours: number };
  horizon_jours: number;
  poids: Record<string, number>;
  /** Clé = niveau de confiance en pourcentage ("95", "99"). */
  pertes_de_queue: Record<string, TailLoss>;
  volatilite_annualisee: number;
  volatilite_annualisee_rebalancement_periodique?: number | null;
  max_drawdown_fenetre: number;
  max_drawdown_fenetre_rebalancement_periodique?: number | null;
  beta: { reference: string; valeur: number | null };
  concentration: Concentration;
  correlations: Record<string, unknown>;
  /** Une LISTE, pas un dictionnaire — l'ordre des scénarios est voulu. */
  stress_tests: StressScenario[];
  /** Le rapport se critique lui-même — c'est ce qui le distingue d'un argumentaire. */
  avertissements: string[];
}

/**
 * Verdict du garde-fou.
 *
 * Les noms de champs sont ceux de `risk_guard.enforce`, pas des noms
 * plausibles : une clé inventée ne casse aucune compilation, elle affiche
 * silencieusement « aucune correction » alors que le garde-fou a corrigé.
 * `test_api.py` confronte ces noms à ce que Python produit réellement.
 */
export interface RiskGuardReport {
  poids_avant: Record<string, number>;
  poids_apres: Record<string, number>;
  modifie: boolean;
  journal: { raison: string; [k: string]: unknown }[];
  verdict: Record<string, unknown>;
  contrainte_non_resoluble: Record<string, unknown> | null;
  profil: string;
}

export interface RiskResponse {
  profil: string;
  profils_disponibles: string[];
  allocation_evaluee: Record<string, number>;
  risque: RiskReport;
  garde_fou: RiskGuardReport;
}

/* ───────────────────── La recommandation ─────────────────────
 *
 * La couche produit : un profil (capital, tolérance, horizon) entre, une
 * répartition en euros sort — datée, traçable, et portant ses hypothèses.
 * Les noms de champs sont ceux de `recommendation.construire(...).to_dict()`,
 * confrontés par `test_contrat_web.py` : une clé renommée côté Python ne
 * casserait aucune compilation, le champ vaudrait `undefined` et l'écran
 * aurait l'air de marcher.
 */

/** Ce que l'utilisateur déclare. Mêmes noms que `recommendation.UserProfile`. */
export interface ProfilUtilisateur {
  capital: number;
  devise: string;
  profil_risque: string;
  horizon_jours: number;
  actifs_autorises: string[] | null;
  rebalancement_jours: number;
}

/**
 * Les hypothèses que la recommandation transporte avec elle.
 *
 * `age_des_vues_jours` n'est pas un détail : une recommandation d'aujourd'hui
 * appuyée sur des vues d'il y a six semaines est indiscernable d'une
 * recommandation fraîche si on ne l'affiche pas. Et quand les vues sortent de
 * l'horizon qu'elles annonçaient (`vues_hors_de_leur_horizon`), l'alerte doit
 * être VISIBLE — un drapeau dans un bloc replié ne suffit pas, personne ne
 * l'ouvre.
 */
export interface HypothesesRecommandation {
  source_allocation: string;
  marche_arrete_le: string;
  fenetre_estimation: string;
  vues_datees_du: string | null;
  age_des_vues_jours: number | null;
  vues_hors_de_leur_horizon: boolean;
  mode: string;
  horizon_vues_jours: number;
  campagne_backtest: string;
  bareme_frais_tout_compris: number;
  /** L'identifiant de MOTEUR — campagne, τ et plafond de confiance.
   *
   * Il était produit par la route et couvert par la seule signature d'index
   * ci-dessous, donc typé `unknown` : chaque lecture demandait un cast, et
   * `sauvegarder.tsx` en a redéclaré sa propre version. Le déclarer ici en
   * fait ce qu'il est — un champ du contrat, épinglé par
   * `test_contrat_web.py` contre ce que la route fabrique réellement. */
  engine_version?: string;
  /** Les contraintes CANONIQUES retenues, toujours présentes même vides :
   *  leur absence et « aucune contrainte » sont deux choses différentes pour
   *  qui relit une allocation six mois plus tard. */
  contraintes_utilisateur?: Record<string, unknown>;
  /** La vue de l'IA par actif, telle qu'elle est entrée dans le modèle —
   *  `vue` en DÉCIMAL (0,02 = +2 %), `confiance` dans [0,1].
   *
   *  ⚠️ Elle existe pour qu'un poids de 0 % puisse s'EXPLIQUER. Sans elle,
   *  une ligne à zéro se lit comme une absence — « le système ne connaît pas
   *  cet actif » — alors que c'est un résultat : il a été considéré, et
   *  l'optimiseur long-only n'a rien mis dessus. */
  vues_utilisees?: Record<string, { vue: number; confiance: number }>;
  horizon: ProjectionHorizon;
  [k: string]: unknown;
}

/**
 * Ce que l'horizon de détention DÉCIDE — `recommendation.projeter_lhorizon`.
 *
 * Il a longtemps été demandé sans rien changer : validé, stocké, haché…
 * et absent de tout calcul. Ce bloc est sa raison d'être — le nombre de
 * rebalancements à venir et le coût de friction cumulé qu'ils impliquent.
 * `ne_change_pas_lallocation` est une DONNÉE, pas un commentaire : c'est à
 * l'écran de le dire, sinon l'utilisateur cherche une différence qui
 * n'existe pas — et conclut, à raison, que le curseur est décoratif.
 */
export interface ProjectionHorizon {
  jours: number;
  rebalancements_prevus: number;
  ne_change_pas_lallocation: boolean;
  friction_estimee: {
    /** Une PERTE, exprimée positive — le signe est posé à l'affichage. */
    cout_cumule_pct: number;
    turnover_par_rebalancement_suppose: number;
    bareme_tout_compris_pct: number;
    hypothese: string;
  } | null;
}

/** GET /api/profiles — les bornes chiffrées de `risk_guard.PROFILS`. */
export interface BornesProfil {
  poids_max_par_actif_risque: number;
  nombre_effectif_actifs_min: number;
  part_stablecoin_min: number;
  part_stablecoin_max: number;
  volatilite_annualisee_max: number;
  cvar_95_horizon_max: number | null;
  perte_max_scenario: number | null;
}

export interface ProfilsData {
  profils: Record<string, BornesProfil>;
  avertissement: string;
}

/**
 * Le rapport de risque quand il n'a PAS pu être calculé.
 *
 * Forme voulue, pas accidentelle : `recommendation.construire` la produit
 * quand `risk.risk_report` lève `DonneesInsuffisantes` (moins de 60
 * rendements — un quantile de queue sur 39 jours ne veut rien dire). La
 * recommandation le DIT au lieu de le taire, et la répartition en euros reste
 * parfaitement valide.
 *
 * **Ce type doit exister, et son absence a coûté un écran blanc.** La
 * déclaration précédente promettait `risque: RiskReport` non-nullable :
 * TypeScript ne pouvait donc pas signaler l'accès à `pertes_de_queue`, le
 * rendu levait `TypeError`, et sans limite d'erreur React, Next remplaçait
 * la PAGE ENTIÈRE — tout le récit — par son écran « This page couldn't load ».
 */
export interface RisqueIndisponible {
  indisponible: string;
}

export function risqueEstDisponible(
  risque: RiskReport | RisqueIndisponible | null,
): risque is RiskReport {
  return risque !== null && "pertes_de_queue" in risque;
}

export interface Recommandation {
  identifiant: string;
  creee_le: string;
  etat: string;
  profil: ProfilUtilisateur;
  /** Les poids APRÈS garde-fou — ceux que les montants suivent. */
  poids: Record<string, number>;
  /** En devise du profil. La somme tombe juste : méthode des plus forts
   *  restes, la même que partout ailleurs (`repartir_capital`). */
  montants: Record<string, number>;
  garde_fou: RiskGuardReport;
  /** Peut être dégradé, ou absent : `recommendation.Recommendation` le
   *  déclare `Optional[Dict]`. Le narrower `risqueEstDisponible` est le seul
   *  chemin autorisé vers les champs de `RiskReport`. */
  risque: RiskReport | RisqueIndisponible | null;
  hypotheses: HypothesesRecommandation;
  explication: string[];
  historique: unknown[];
}

/* ───────────────────── La puissance du plan ─────────────────────
 *
 * Le bootstrap mesure l'incertitude de ce qu'on a OBSERVÉ ; la puissance
 * mesure ce qu'on aurait PU observer. Les deux se lisent ensemble — publier
 * l'un pour l'autre est une faute.
 */

export interface DuelPuissance {
  n_periodes: number;
  ecart_type_difference_log: number;
  ecart_observe_log_par_periode: number;
  effet_minimal_detectable_par_periode: number;
  /** Corrigé de l'autocorrélation. C'est celui qu'on cite. */
  effet_minimal_detectable_corrige: number;
  effet_minimal_detectable_annualise: number;
  autocorrelation_rang_1: number;
  n_periodes_efficace: number;
  inflation_due_a_lautocorrelation: number;
  /** « Il aurait fallu un effet N fois plus grand pour qu'on puisse le voir. » */
  rapport_mde_sur_observe: number;
  observe_depasse_le_seuil: boolean;
  periodes_requises: Record<string, { naif: number | null; corrige: number | null }>;
}

export interface PowerReport {
  campagne: string;
  n_periodes: number;
  /** Toujours NETS : `period_details` ne stocke pas les bruts par période. */
  echelle: string;
  alpha: number;
  puissance_visee: number;
  effets_de_reference: number[];
  strategy_labels: Record<string, string>;
  duel_publie: DuelPuissance & { cle: string };
  duel_proxy_ablation: DuelPuissance & { cle: string; avertissement: string };
  verdict_ablation: {
    mde_attendu_par_periode: number;
    seuil_engage: number;
    peut_trancher: boolean;
    lecture: string;
  } | null;
  duels_decidables: {
    n_duels_examines: number;
    n_decidables: number;
    liste: string[];
    ecart_le_plus_large: {
      cle: string;
      ecart_observe_par_periode: number;
      effet_minimal_detectable_corrige: number;
      decidable: boolean;
    };
  };
  duels: Record<string, DuelPuissance>;
  lecture: string[];
}

/* ───────────────────── L'historique de prix ─────────────────────
 *
 * GET /api/history — la fenêtre d'ESTIMATION, prix par prix. C'est la seule
 * série que le backend calcule réellement : les graphiques du produit n'ont
 * pas le droit de tracer autre chose. Pas de 24 h, pas d'intraday — le
 * backend ne les calcule pas, et les afficher serait une donnée inventée.
 */

export interface HistoryData {
  fenetre: { debut: string; fin: string; jours: number };
  horizon_jours: number;
  tickers: string[];
  dates: string[];
  /** Un trou de cotation vaut `null`, jamais 0 : un zéro tracerait un krach
   *  qui n'a pas eu lieu. */
  prix: Record<string, (number | null)[]>;
}

/* ───────────────────── Trois états, pas deux ─────────────────────
 *
 * Un chargement peut échouer de deux façons qui appellent deux réponses
 * différentes de l'interface, et les confondre dans un même `null` envoyait
 * l'utilisateur chercher au mauvais endroit : « lance d'abord telle
 * commande » alors que le serveur était simplement arrêté.
 */
export type Ressource<T> =
  | { etat: "presente"; valeur: T }
  /** Le serveur répond, l'analyse n'a pas été produite. État NORMAL du
   *  projet — `raison` porte la commande exacte à lancer. */
  | { etat: "absente"; raison: string }
  /** Serveur injoignable, ou réponse inattendue. Là, il faut le dire. */
  | { etat: "en_erreur"; message: string; detail?: string };

/** Ce que la page reçoit en une fois. */
export interface DashboardData {
  agents: Ressource<AgentsReport>;
  backtest: Ressource<BacktestResults>;
  /** `null` = le recalcul est EN COURS (la route interroge les marchés,
   *  plusieurs secondes). Distinct d'`en_erreur` : pendant ce temps l'accueil
   *  dit « recalcul en cours », pas « l'API n'a pas répondu ». */
  today: Ressource<TodayState> | null;
  robustesse: Ressource<RobustnessReport>;
}

/** Les analyses, chargées séparément du récit : aucune n'est nécessaire
 *  pour que la page s'affiche. */
export interface AnalysesData {
  calibration: Ressource<CalibrationReport>;
  frais: Ressource<FeesReport>;
  risque: Ressource<RiskResponse>;
  puissance: Ressource<PowerReport>;
}
