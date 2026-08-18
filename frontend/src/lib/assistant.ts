/**
 * L'accès à l'assistant — et les seuls appels du front qui portent un jeton.
 *
 * ⚠️ **Pourquoi le jeton part ici alors que le reste du SaaS écrit
 * directement dans Supabase.** Les données de l'utilisateur transitent par
 * PostgREST avec son jeton, RLS arbitre, et le backend n'est pas dans la
 * boucle — c'est la décision d'architecture du projet. L'assistant est
 * l'exception, pour une raison qui n'a rien à voir avec les données : il
 * dépense le quota de MODÈLE du propriétaire. Une clé de fournisseur ne peut
 * pas vivre dans un navigateur, et un budget appliqué côté client serait un
 * compteur qu'on jette en rechargeant la page.
 *
 * Le jeton sert donc au backend à savoir À QUI imputer le message — jamais à
 * lire des données : le contexte est celui que l'écran affiche déjà.
 */

import { messageApiMuette } from "./api";
import type { Preferences } from "./supabase";

/** Ce que le serveur sait du quota de CET utilisateur.
 *
 * ⚠️ `prochaine_liberation_s` est en SECONDES et n'est renseigné que lorsqu'il
 * ne reste rien. La fenêtre est GLISSANTE sur 24 h : annoncer le lendemain
 * serait faux pour qui a posé sa cinquième question à 23 h. On n'annonce pas
 * une échéance que le serveur ne calcule pas. */
export type QuotaAssistant = {
  questions_restantes: number | null;
  questions_par_jour: number;
  prochaine_liberation_s: number | null;
};

/** Ce que le serveur annonce de l'assistant. Les nombres viennent de LUI :
 *  « 5 questions par jour » écrit en dur dans un composant divergerait au
 *  premier réglage de la variable d'environnement. */
export type ContratAssistant = {
  actif: boolean;
  configure: boolean;
  messages_par_utilisateur: number;
  messages_globaux_par_fenetre: number;
  fenetre_secondes: number;
  attente_entre_messages_secondes: number;
  longueur_max_question: number;
  avertissement: string;
};

/** Le portefeuille tel qu'il est AFFICHÉ, joint à la question.
 *
 * ⚠️ C'est bien l'écran qui fait foi, pas la dernière version sauvegardée :
 * la question « pourquoi cette allocation ? » porte le plus souvent sur une
 * recommandation qu'on vient de calculer et que personne n'a encore
 * enregistrée. Un serveur qui relirait la base répondrait à propos d'un AUTRE
 * portefeuille, sans que rien ne le signale. */
export type PortefeuilleAffiche = {
  allocation: Record<string, number>;
  market_date?: string | null;
  engine_version?: string | null;
};

export type ReponseAssistant = {
  reponse: string;
  avertissement: string;
  /**
   * Ce qu'il reste à CET utilisateur dans la fenêtre — compté par le SERVEUR.
   *
   * ⚠️ Jamais décrémenté côté client : un compteur tenu par le navigateur se
   * remet à zéro au rechargement, à la déconnexion, dans un second onglet ou
   * d'un `localStorage.clear()`. Ce nombre est une INFORMATION ; la règle est
   * appliquée avant l'appel de modèle, côté serveur.
   *
   * `null` quand le serveur ne peut pas l'établir — l'écran montre alors le
   * plafond sans prétendre connaître le restant. Mieux vaut ne rien dire que
   * dire faux.
   */
  questions_restantes: number | null;
};

/** Une panne d'assistant PORTE sa cause : l'écran ne doit jamais afficher une
 *  réponse vide, qui se lit « il n'a rien à dire ». */
export class ErreurAssistant extends Error {
  readonly statut: number;
  /** Secondes à attendre, quand le serveur les donne (429). */
  readonly reessayerDans: number | null;
  constructor(message: string, statut: number, reessayerDans: number | null) {
    super(message);
    this.name = "ErreurAssistant";
    this.statut = statut;
    this.reessayerDans = reessayerDans;
  }
}

export async function chargerContratAssistant(): Promise<ContratAssistant | null> {
  try {
    const reponse = await fetch("/backend/assistant", { cache: "no-store" });
    if (!reponse.ok) return null;
    return (await reponse.json()) as ContratAssistant;
  } catch {
    // Le contrat sert à DÉCIDER si l'on montre l'assistant. Ne pas l'obtenir
    // n'est pas une panne à afficher : on ne montre simplement rien, comme
    // pour les comptes non configurés.
    return null;
  }
}

/** Ce qu'il reste à l'utilisateur — **sans rien dépenser**.
 *
 * ⚠️ Le restant n'était rendu qu'AVEC une réponse : après un rechargement,
 * l'écran retombait sur le plafond (« 5 questions / day ») alors que trois
 * étaient déjà consommées. La règle serveur n'a jamais été contournable ; c'est
 * l'AFFICHAGE qui trompait, et précisément qui cherchait à savoir où il en
 * était.
 *
 * `null` en cas d'échec : l'écran retombe sur « on ne sait pas » et le serveur
 * reste seul juge. Un compteur illisible ne doit pas fermer le champ.
 */
export async function lireQuotaAssistant(
  jeton: string,
): Promise<QuotaAssistant | null> {
  try {
    const reponse = await fetch("/backend/assistant/quota", {
      cache: "no-store",
      headers: { Authorization: `Bearer ${jeton}` },
    });
    if (!reponse.ok) return null;
    return (await reponse.json()) as QuotaAssistant;
  } catch {
    return null;
  }
}

export async function demanderAssistant(
  question: string,
  jeton: string,
  contexte: { portefeuille?: PortefeuilleAffiche; preferences?: Preferences },
): Promise<ReponseAssistant> {
  let reponse: Response;
  try {
    reponse = await fetch("/backend/assistant", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${jeton}`,
      },
      body: JSON.stringify({
        question,
        portefeuille: contexte.portefeuille ?? null,
        preferences: contexte.preferences ?? null,
      }),
    });
  } catch {
    // `fetch` ne rejette que sur une panne de TRANSPORT — DNS, connexion
    // coupée, requête bloquée par la politique de sécurité du navigateur.
    // Un serveur qui répond 500 passe par la lecture d'enveloppe plus bas.
    throw new ErreurAssistant(
      "The assistant is unreachable. Check your connection and try again.",
      0,
      null,
    );
  }

  let corps: unknown;
  try {
    corps = await reponse.json();
  } catch {
    // Un corps non-JSON ne vient jamais de l'API — toutes ses réponses portent
    // l'enveloppe `{"error": ...}`, 500 compris. C'est la page d'erreur de
    // Next, rendue quand la réécriture `/backend/*` n'a trouvé personne.
    throw new ErreurAssistant(messageApiMuette(), reponse.status, null);
  }

  if (!reponse.ok) {
    const message =
      (corps as { error?: string } | null)?.error ??
      `The server answered ${reponse.status}.`;
    const entete = reponse.headers.get("Retry-After");
    throw new ErreurAssistant(
      message,
      reponse.status,
      entete ? Number(entete) : null,
    );
  }
  return corps as ReponseAssistant;
}
