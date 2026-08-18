import type {
  AgentsReport,
  AnalysesData,
  BacktestResults,
  CalibrationReport,
  DashboardData,
  FeesReport,
  HistoryData,
  PowerReport,
  Recommandation,
  Ressource,
  RiskResponse,
  RobustnessReport,
  TodayState,
} from "./types";

/**
 * Accès aux données. Tout passe par `/backend/*`, réécrit vers l'API Python
 * par `next.config.ts` — le front n'a donc aucune adresse en dur.
 *
 * ## Trois états, pas deux
 *
 * La version précédente renvoyait `T | null` : toute défaillance — fichier
 * absent, serveur éteint, réseau coupé, JSON illisible — devenait le même
 * `null`. L'interface ne pouvait donc afficher qu'un seul message, et elle
 * choisissait le plus fréquent : « lance d'abord telle commande ». Quand le
 * serveur était simplement arrêté, ce message envoyait chercher au mauvais
 * endroit.
 *
 * Une ressource a maintenant **trois** états, et ils appellent trois réponses
 * différentes de l'interface :
 *
 *   - `presente`   — la donnée est là ;
 *   - `absente`    — le serveur répond, mais l'analyse n'a pas encore été
 *                    produite. C'est un état NORMAL du projet : le backtest
 *                    peut exister sans rapport d'agents, et réciproquement.
 *                    L'API renvoie alors la commande exacte à lancer, et on
 *                    la transporte jusqu'à l'écran ;
 *   - `en_erreur`  — le serveur est injoignable ou a répondu quelque chose
 *                    d'inattendu. Là, il faut le dire.
 *
 * Ce que ça ne change pas : **une ressource manquante ne bloque jamais le
 * reste de la page.** Un dashboard qui refuse de s'afficher parce qu'une
 * moitié manque est inutilisable pendant tout le développement.
 */

/** Réponse d'erreur de l'API. Toutes les routes la produisent sous cette forme. */
type ErreurApi = { error?: string };

/**
 * Le lecteur UNIQUE de l'enveloppe de l'API — les trois états, une fois.
 *
 * `charger` et `demanderRecommandation` portaient chacun leur copie de cette
 * lecture, et les copies avaient déjà commencé à diverger (messages,
 * raison du 404). Deux lecteurs d'un même contrat finissent par accepter
 * des choses différentes — le défaut que ce projet pourchasse partout.
 */
/**
 * Le diagnostic « corps non-JSON = personne sur le port 8787 », en UNE
 * expression littérale (jamais une concaténation : la découpe ferait
 * disparaître la phrase de la source, et le test qui la cherche compterait un
 * commentaire à sa place). Exportée parce que la salle des agents fait son
 * POST hors de `charger` et doit nommer LA MÊME cause — deux copies de cette
 * phrase divergeraient au premier ajustement.
 */
export const MESSAGE_API_MUETTE =
  "The local API is not answering: the `/backend/*` rewrite found nobody on port 8787. Run `./demarrer.sh` (or `python3 -m backend.api`), then try again.";

/**
 * La MÊME panne, vue depuis le site déployé — et elle n'a rien à voir.
 *
 * ⚠️ Défaut trouvé en production le 2026-08-13, et c'est celui qui faisait
 * lire « le market snapshot ne marche plus » : le backend de démonstration
 * tourne sur un palier gratuit qui **endort l'instance après ~15 minutes
 * sans trafic**. Le premier appel réveille la machine ; mesuré, il n'avait
 * pas répondu au bout de 40 s, quand l'appel SUIVANT rendait 200 en 0,55 s.
 *
 * L'écran affichait alors une commande à lancer dans un dossier de projet —
 * à quelqu'un qui visite un site. Le message envoyait chercher une panne qui
 * n'existait pas, exactement comme la formulation qui accusait la réponse
 * l'avait fait avant lui (celle que `test_contrat_web` interdit désormais).
 * Un diagnostic doit nommer LA cause de l'endroit où on se trouve.
 *
 * ⚠️ Ce commentaire DÉCRIT ces deux formulations au lieu de les recopier :
 * un test balaie ce fichier, et un texte qui cite l'interdit qu'il explique
 * le fait échouer. Le piège a été payé cinq fois dans ce dépôt.
 */
export const MESSAGE_BACKEND_ENDORMI =
  "The demo backend is waking up. It runs on a free tier that suspends the instance after ~15 minutes without traffic, so the first request of the session can take up to a minute. Nothing is broken — retry in a few seconds.";

/**
 * Le SEUL endroit qui choisit entre les deux.
 *
 * Le critère est l'hôte, pas le mode de compilation : un `next build` local
 * est « production » tout en parlant à une API locale, et l'inverse — un
 * poste de développement pointé sur le backend déployé — existe aussi.
 * Faute de `window` (rendu serveur), on retient le message DÉPLOYÉ : le rendu
 * serveur n'a lieu que là où le site est servi, et se tromper dans ce sens
 * affiche une phrase inutile plutôt qu'une commande trompeuse.
 */
export function messageApiMuette(): string {
  if (typeof window === "undefined") return MESSAGE_BACKEND_ENDORMI;
  const hote = window.location.hostname;
  return hote === "localhost" || hote === "127.0.0.1" || hote === "[::1]"
    ? MESSAGE_API_MUETTE
    : MESSAGE_BACKEND_ENDORMI;
}

async function lireEnveloppe<T>(
  reponse: Response,
  chemin: string,
  raisonAbsente = "Resource missing.",
): Promise<Ressource<T>> {
  let corps: unknown;
  try {
    corps = await reponse.json();
  } catch {
    // Un corps non-JSON ne vient JAMAIS de l'API : toutes ses réponses — les
    // 500 compris — sont du JSON à enveloppe `{"error": ...}`. Ce qu'on tient
    // ici, c'est la page d'erreur de Next lui-même, rendue quand la
    // réécriture `/backend/*` n'a trouvé personne sur le port 8787.
    //
    // L'ancienne formulation — « Réponse illisible (HTTP 500) » — accusait la
    // réponse et suggérait de relancer la chaîne d'agents : constaté sur un
    // poste réel, l'utilisateur a suivi ce conseil et cherché la panne dans
    // les données, alors que le serveur Python n'était simplement pas lancé.
    // Le message doit nommer la cause, pas le symptôme.
    return {
      etat: "en_erreur",
      message: messageApiMuette(),
      detail: `HTTP ${reponse.status} with a non-JSON body on ${chemin}.`,
    };
  }

  const erreur = (corps as ErreurApi | null)?.error;

  // 404 + message : l'analyse n'a pas été produite. Le message porte la
  // commande à lancer — c'est `_COMMANDE_POUR` côté Python — et la perdre
  // ici obligerait l'utilisateur à aller la chercher dans le dépôt.
  if (reponse.status === 404) {
    return { etat: "absente", raison: erreur ?? raisonAbsente };
  }
  if (!reponse.ok || erreur) {
    return {
      etat: "en_erreur",
      message: erreur ?? `The server answered ${reponse.status}.`,
    };
  }
  return { etat: "presente", valeur: corps as T };
}

/**
 * Un réessai, un seul, et il est FONDÉ SUR UNE MESURE.
 *
 * En production le premier appel après une mise en veille meurt, et l'appel
 * suivant aboutit — mesuré : 40 s sans réponse, puis 0,55 s. Le serveur avait
 * terminé pendant que le client renonçait, et son cache était chaud. Un
 * réessai transforme donc une panne apparente en un chargement un peu long.
 *
 * ⚠️ UN seul, et jamais sur une réponse valide. Ce dépôt a déjà payé une
 * fuite de requêtes (2 760/h par onglet) : un réessai en boucle sur une API
 * réellement éteinte la transformerait en marteau. Deux tentatives suffisent
 * à couvrir le réveil, qui est un événement unique.
 */
const ATTENTE_AVANT_REESSAI_MS = 2500;

async function charger<T>(chemin: string, reessai = true): Promise<Ressource<T>> {
  let reponse: Response;
  try {
    reponse = await fetch(chemin, { cache: "no-store" });
  } catch (cause) {
    if (reessai) {
      await new Promise((r) => setTimeout(r, ATTENTE_AVANT_REESSAI_MS));
      return charger<T>(chemin, false);
    }
    return {
      etat: "en_erreur",
      message: messageApiMuette(),
      detail: cause instanceof Error ? cause.message : String(cause),
    };
  }
  const lu = await lireEnveloppe<T>(reponse, chemin);
  // On ne réessaie QUE le silence de la passerelle — jamais un 404 « analyse
  // absente » (état normal du projet) ni un 500 qui nomme sa cause : ceux-là
  // ne changeront pas d'avis, et les rejouer doublerait la charge sur un
  // serveur déjà en difficulté.
  if (reessai && lu.etat === "en_erreur" && lu.message === messageApiMuette()) {
    await new Promise((r) => setTimeout(r, ATTENTE_AVANT_REESSAI_MS));
    return charger<T>(chemin, false);
  }
  return lu;
}

/** La valeur si elle est là, `null` sinon. Pour les appelants qui n'ont pas
 *  besoin de distinguer « absente » de « en erreur ». */
export function valeurOuNull<T>(r: Ressource<T>): T | null {
  return r.etat === "presente" ? r.valeur : null;
}

/** Le message à afficher, ou `null` quand tout va bien. */
export function messageDe<T>(r: Ressource<T>): string | null {
  if (r.etat === "absente") return r.raison;
  if (r.etat === "en_erreur") return r.message;
  return null;
}

/**
 * Les ressources dont le récit a besoin pour s'afficher — les RAPIDES.
 */
export async function fetchRecitData(): Promise<Omit<DashboardData, "today">> {
  // SANS `/backend/today`, et c'est tout le point (revue P2-1) : ces trois
  // ressources sont des fichiers servis en millisecondes, quand `today`
  // interroge Binance, Kraken et CoinGecko — plusieurs secondes. Les joindre
  // dans un même Promise.all faisait attendre TOUTE la page pour la seule
  // ressource lente, alors que le récit complet est servable sans elle.
  const [agents, backtest, robustesse] = await Promise.all([
    charger<AgentsReport>("/backend/agents"),
    charger<BacktestResults>("/backend/results"),
    charger<RobustnessReport>("/backend/robustness"),
  ]);
  return { agents, backtest, robustesse };
}

/** Le marché du jour, chargé à part — sa scène apparaît quand il arrive. */
export function fetchToday(): Promise<Ressource<TodayState>> {
  return charger<TodayState>("/backend/today");
}

/**
 * La série de prix de la fenêtre d'estimation — les graphiques du produit.
 *
 * Même cache serveur que `/backend/today` : après le premier appel du jour,
 * la route lit l'instantané en mémoire et répond en millisecondes. C'est la
 * SEULE série de prix que le backend calcule — un graphique tracé depuis
 * autre chose afficherait une donnée que rien ne confronte à une source.
 */
export function fetchHistory(): Promise<Ressource<HistoryData>> {
  return charger<HistoryData>("/backend/history");
}

/**
 * Les analyses qui mettent le projet à l'épreuve.
 *
 * Elles sont chargées **séparément** du récit, et c'est délibéré : ce sont
 * les plus lourdes, elles ne servent qu'à un écran, et surtout aucune n'est
 * nécessaire pour que la page s'affiche. Les joindre au chargement initial
 * ferait attendre l'accueil pour des données qu'on ne regarde qu'ensuite.
 *
 * Ce sont aussi les résultats NÉGATIFS du projet — la calibration réfutée, le
 * classement qui bascule à 0,008 % de frais. Ils font la moitié de la
 * démonstration, et un seul client les
 * exposer.
 */
export async function fetchAnalyses(): Promise<AnalysesData> {
  const [calibration, frais, risque, puissance] = await Promise.all([
    charger<CalibrationReport>("/backend/calibration"),
    charger<FeesReport>("/backend/fees"),
    charger<RiskResponse>("/backend/risk"),
    charger<PowerReport>("/backend/power"),
  ]);
  return { calibration, frais, risque, puissance };
}

/**
 * Demande une recommandation pour un profil. POST, et à la demande seulement :
 * la route recalcule le risque sur le marché courant (réseau côté serveur),
 * la déclencher au chargement de page ferait payer ce calcul à tous les
 * visiteurs qui ne rempliront jamais le formulaire.
 *
 * Aucune exécution d'ordre — ni ici, ni côté serveur, par conception.
 */
/** Une demande abandonnée volontairement — jamais une panne à afficher. */
export const ABANDONNEE = "abandonnee" as const;

export async function demanderRecommandation(
  corps: {
    capital: number;
    profil_risque: string;
    horizon_jours: number;
    /**
     * Les BORNES de l'utilisateur. Absentes pour un visiteur anonyme — et le
     * backend prouve que leur absence rend exactement le résultat historique,
     * au flottant près. On ne les envoie donc que si elles existent.
     */
    contraintes?: {
      exclus: string[];
      poids_min: Record<string, number>;
      poids_max: Record<string, number>;
    };
  },
  /**
   * Signal d'abandon. Sans lui, une demande dépassée continue d'occuper le
   * serveur : l'API tourne avec UN seul worker en déploiement
   * (`WEB_CONCURRENCY=1`, plan gratuit), donc deux requêtes en vol se
   * SÉRIALISENT — mesuré, la seconde met 749 ms là où la première en met 452,
   * simplement parce qu'elle attend son tour. Trois clics de préréglage
   * faisaient donc attendre le troisième résultat derrière deux calculs dont
   * plus personne ne voulait.
   */
  signal?: AbortSignal,
): Promise<Ressource<Recommandation> | typeof ABANDONNEE> {
  let reponse: Response;
  try {
    reponse = await fetch("/backend/recommend", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(corps),
      cache: "no-store",
      signal,
    });
  } catch (cause) {
    // Un abandon n'est PAS une erreur réseau : afficher « API injoignable »
    // parce qu'on a cliqué deux fois serait un mensonge, et le pire moment
    // pour en faire un.
    if (signal?.aborted || (cause instanceof Error && cause.name === "AbortError")) {
      return ABANDONNEE;
    }
    // ⚠️ QUATRIÈME copie du diagnostic, trouvée le 2026-08-13 en corrigeant
    // les trois autres — et c'était la pire, parce qu'elle vit sur le chemin
    // du bouton principal du produit. Un visiteur qui cliquait « Build my
    // portfolio » pendant que l'instance se réveillait lisait « Run
    // `python3 -m backend.api` in the project folder ».
    return {
      etat: "en_erreur",
      message: messageApiMuette(),
      detail: cause instanceof Error ? cause.message : String(cause),
    };
  }

  // Le MÊME lecteur d'enveloppe que `charger` : un troisième chemin de
  // lecture était le signal convenu pour factoriser, et il est arrivé.
  return lireEnveloppe<Recommandation>(
    reponse, "/backend/recommend", "No agents report.");
}
