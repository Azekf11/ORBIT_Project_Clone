/**
 * Le client Supabase du NAVIGATEUR — et il n'en existe pas d'autre côté web.
 *
 * **La décision d'architecture** : le navigateur lit et écrit les données de
 * l'utilisateur DIRECTEMENT, avec son propre jeton. RLS arbitre chaque ligne,
 * et elle est prouvée (14 contrôles d'isolation + 17 de persistance contre le
 * vrai projet). Faire transiter ces écritures par FastAPI aurait imposé la
 * clé de SERVICE — qui contourne RLS — et obligé à réimplémenter à la main,
 * sur chaque route, ce que la base fait déjà.
 *
 * ⚠️ **La clé publiable n'est pas un secret, et ce n'est pas une négligence.**
 * Elle part dans le paquet JavaScript par conception : elle identifie le
 * projet, elle n'autorise rien. Ce qui protège les données est la politique
 * RLS, jamais l'obscurité de cette chaîne. La clé de SERVICE, elle, ne quitte
 * jamais Render — si elle apparaît un jour dans un `NEXT_PUBLIC_*`, c'est une
 * fuite, pas une configuration.
 */

import { createClient, type SupabaseClient } from "@supabase/supabase-js";

const URL_SUPABASE = process.env.NEXT_PUBLIC_SUPABASE_URL ?? "";
const CLE_PUBLIABLE = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ?? "";

/** Les comptes sont-ils configurés sur ce déploiement ?
 *
 * ORBIT reste ENTIÈREMENT explorable sans compte : le récit, les marchés, le
 * backtest et l'atelier anonyme sont la vitrine du produit. Sans ces deux
 * variables, l'application ne casse pas — elle masque simplement ce qui
 * demande une identité. Un site qui afficherait un formulaire de connexion
 * inopérant serait pire qu'un site sans comptes. */
export const comptesDisponibles = Boolean(URL_SUPABASE && CLE_PUBLIABLE);

let client: SupabaseClient | null = null;

/** Le client, construit à la DEMANDE et une seule fois.
 *
 * ⚠️ Deux instances ouvriraient deux canaux de rafraîchissement de session et
 * se disputeraient le même stockage local — symptôme classique : l'utilisateur
 * est déconnecté au hasard d'un onglet. */
export function supabase(): SupabaseClient {
  if (!comptesDisponibles) {
    throw new Error(
      "Accounts are not configured on this deployment " +
        "(NEXT_PUBLIC_SUPABASE_URL / NEXT_PUBLIC_SUPABASE_ANON_KEY).",
    );
  }
  if (!client) {
    client = createClient(URL_SUPABASE, CLE_PUBLIABLE, {
      auth: {
        // La session survit au rechargement et se rafraîchit seule : c'est ce
        // que « rester connecté » veut dire pour un utilisateur.
        persistSession: true,
        autoRefreshToken: true,
        // ⚠️ Depuis le mot de passe oublié, QUELQUE CHOSE arrive par l'URL :
        // le lien de réinitialisation revient avec un `?code=`. On garde
        // pourtant `detectSessionInUrl: false` — c'est /account/reset qui
        // échange ce code, EXPLICITEMENT et à un seul endroit, plutôt qu'un
        // traitement global qui consommerait des fragments sur n'importe
        // quelle page sans qu'on sache où chercher quand ça casse.
        detectSessionInUrl: false,
        // PKCE : le lien de réinitialisation porte un code à usage unique,
        // échangeable seulement par le navigateur qui a DEMANDÉ le lien (le
        // vérifieur vit dans son stockage local). Un lien volé en transit ne
        // suffit donc pas — c'est la propriété qu'on veut pour un email.
        flowType: "pkce",
      },
    });
  }
  return client;
}

/** Les préférences par défaut, telles que la base les stocke.
 *
 * Le vocabulaire est celui du BACKEND (`exclus`, `poids_min`, `poids_max`) —
 * c'est le même objet qui part dans `/api/recommend` et qui est figé dans la
 * version sauvegardée. Le traduire en chemin donnerait deux vocabulaires pour
 * une seule chose, et c'est ainsi qu'on finit par les désynchroniser. */
export type Preferences = {
  exclus: string[];
  poids_min: Record<string, number>;
  poids_max: Record<string, number>;
};

export const PREFERENCES_VIDES: Preferences = {
  exclus: [],
  poids_min: {},
  poids_max: {},
};

/** Le profil, tel que la table le porte — les QUATRE colonnes, pas une.
 *
 * ⚠️ Trois d'entre elles existaient depuis la migration `0001` et **aucune
 * ligne du produit ne les lisait** : `display_name`, `default_risk_profile` et
 * `default_horizon_days`. L'écran des préférences ne sélectionnait que
 * `default_constraints`, et l'atelier repartait donc de « modéré / 180 j » pour
 * tout le monde, y compris pour quelqu'un qui avait enregistré autre chose.
 *
 * Une préférence qu'on stocke sans jamais l'appliquer est pire qu'une
 * préférence absente : c'est une promesse que le produit ne tient pas, et
 * c'est exactement le reproche déjà reçu sur les contraintes.
 *
 * Le vocabulaire reste celui de la BASE côté requête, et français côté
 * interface — comme partout ailleurs dans ce fichier. */
export type Profil = {
  /** Ce que l'utilisateur veut qu'on l'appelle. `null` = pas encore choisi ;
   *  l'écran retombe alors sur l'adresse, jamais sur un nom inventé. */
  nom: string | null;
  profil_de_risque: string;
  horizon_jours: number;
  contraintes: Preferences;
};

/** Les mêmes défauts que la table (`0001`), pour qu'un profil jamais
 *  enregistré et un profil enregistré aux valeurs par défaut donnent
 *  rigoureusement le même écran. */
export const PROFIL_VIDE: Profil = {
  nom: null,
  profil_de_risque: "modere",
  horizon_jours: 180,
  contraintes: PREFERENCES_VIDES,
};

/** Longueur maximale du nom affiché.
 *
 * ⚠️ Bornée ICI **et** en base : la colonne est libre, donc sans borne un
 * compte authentifié écrirait des mégaoctets dans son propre profil — ce que
 * RLS autorise tout à fait légitimement. Même raisonnement que les 4 Ko de
 * `default_constraints`. */
export const NOM_MAX = 60;

export function profilDepuis(brut: unknown): Profil {
  const o = (brut ?? {}) as Record<string, unknown>;
  const nom = typeof o.display_name === "string" ? o.display_name.trim() : "";
  const horizon = Number(o.default_horizon_days);
  return {
    nom: nom.length > 0 ? nom.slice(0, NOM_MAX) : null,
    profil_de_risque:
      typeof o.default_risk_profile === "string" && o.default_risk_profile
        ? o.default_risk_profile
        : PROFIL_VIDE.profil_de_risque,
    // ⚠️ La colonne porte un CHECK 1..365. On borne aussi ici, sinon une
    // valeur hors bornes venue d'une écriture antérieure ferait refuser
    // l'enregistrement SUIVANT sans que l'écran sache pourquoi.
    horizon_jours:
      Number.isFinite(horizon) && horizon >= 1 && horizon <= 365
        ? Math.round(horizon)
        : PROFIL_VIDE.horizon_jours,
    contraintes: preferencesDepuis(o.default_constraints),
  };
}

/** Les initiales, pour l'avatar. Jamais une image : le produit ne demande
 *  aucun téléversement, et une pastille de deux lettres ne peut pas devenir
 *  un vecteur de contenu hostile. */
export function initiales(nom: string | null, courriel: string): string {
  const source = (nom ?? courriel.split("@")[0] ?? "").trim();
  const mots = source.split(/[\s._-]+/).filter(Boolean);
  if (mots.length === 0) return "?";
  if (mots.length === 1) return mots[0].slice(0, 2).toUpperCase();
  return (mots[0][0] + mots[mots.length - 1][0]).toUpperCase();
}

/** Une version sauvegardée, telle qu'on la relit.
 *
 * ⚠️ `constraints` est ce qui a RÉELLEMENT produit cette allocation, figé avec
 * elle. Il ne faut jamais l'afficher depuis les préférences COURANTES du
 * profil : l'utilisateur qui a changé d'avis verrait ses anciens portefeuilles
 * réécrits sous ses yeux, et « ce portefeuille a été généré avec ces
 * préférences » deviendrait faux. */
export type VersionSauvegardee = {
  id: string;
  portfolio_id: string;
  version: number;
  risk_profile: string;
  horizon_days: number;
  capital_cents: number | null;
  currency: string;
  market_date: string;
  engine_version: string;
  allocation: Record<string, number>;
  constraints: Preferences | Record<string, never>;
  created_at: string;
};

export type PortefeuilleSauvegarde = {
  id: string;
  name: string;
  updated_at: string;
  portfolio_versions: VersionSauvegardee[];
};

/** Normalise ce qui sort de la base — elle peut contenir `{}` (le défaut de
 * la colonne) là où l'interface attend trois champs. Un `?? []` oublié sur
 * `exclus` produirait un `.map` sur `undefined` au premier affichage. */
export function preferencesDepuis(brut: unknown): Preferences {
  const o = (brut ?? {}) as Partial<Preferences>;
  return {
    exclus: Array.isArray(o.exclus) ? o.exclus : [],
    poids_min: o.poids_min && typeof o.poids_min === "object" ? o.poids_min : {},
    poids_max: o.poids_max && typeof o.poids_max === "object" ? o.poids_max : {},
  };
}

/** Y a-t-il quoi que ce soit à envoyer au moteur ?
 *
 * Utilisé pour n'ajouter `contraintes` à la requête que si elles existent —
 * l'absence et l'objet vide donnent le même résultat côté backend (prouvé),
 * mais envoyer un objet vide brouillerait la lecture des requêtes. */
export function preferencesVides(p: Preferences): boolean {
  return (
    p.exclus.length === 0 &&
    Object.keys(p.poids_min).length === 0 &&
    Object.keys(p.poids_max).length === 0
  );
}
