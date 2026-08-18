"use client";

/**
 * « Sauvegarder ce portefeuille » — le geste qui fait de la démo un SaaS.
 *
 * L'écriture part du NAVIGATEUR avec le jeton de l'utilisateur : RLS décide
 * ligne par ligne, et le déclencheur impose le propriétaire de la version
 * depuis le portefeuille — ce que le client envoie dans `user_id` n'a aucune
 * autorité (prouvé contre le vrai projet).
 *
 * ⚠️ **On enregistre ce que le SERVEUR a calculé, jamais ce que l'écran
 * affiche.** Les poids, la date de marché, les contraintes retenues et la
 * version du moteur viennent tous de la réponse de `/api/recommend`. Recomposer
 * l'un d'eux ici — arrondir un poids, redater « aujourd'hui » — sauvegarderait
 * un portefeuille que le moteur n'a jamais produit, sous une étiquette
 * prétendant le contraire.
 */

import { useEffect, useRef, useState } from "react";

import { supabase, type Preferences } from "@/lib/supabase";
import { useSession } from "./session";

/** Ce que la réponse de `/api/recommend` porte et dont la version a besoin. */
export type SourceSauvegarde = {
  creee_le: string;
  poids: Record<string, number>;
  profil: { capital?: number; devise?: string; profil_risque: string; horizon_jours: number };
  hypotheses: {
    engine_version?: string;
    marche_arrete_le?: string;
    contraintes_utilisateur?: Preferences;
    /** ⚠️ **Les ENTRÉES du modèle, et la leçon la plus chère du projet.**
     *  `portfolio_versions.ai_views` existe depuis la migration 0001 et son
     *  commentaire dit lui-même que sans elles une allocation ne se rejoue
     *  pas. Elle n'était écrite par AUCUNE ligne du dépôt : la couche SaaS
     *  reproduisait donc, à l'échelle du produit, la faute qui avait coûté
     *  une recollecte complète en v1 (poids gardés, confiances perdues). */
    vues_utilisees?: Record<string, { vue: number; confiance: number }>;
    /** La SECONDE horloge. Sans elle, « calculé le 12 sur des vues du 4 »
     *  redevient indistinguable d'une recommandation fraîche — le défaut
     *  n°1 du projet, corrigé à l'écran mais pas dans l'archive. */
    vues_datees_du?: string | null;
  };
  /** Le journal du garde-fou : ce qu'il a corrigé, et pourquoi. Sans lui,
   *  « pourquoi 45 % ? » est irrépondable sur une version relue, et les poids
   *  d'AVANT correction sont perdus. */
  garde_fou?: { journal: { raison: string; [k: string]: unknown }[] };
};

/** Le prochain numéro de version pour ce portefeuille.
 *
 * ⚠️ Lu depuis la BASE, jamais compté dans l'écran : deux onglets ouverts
 * calculeraient tous les deux « version 2 », et la contrainte d'unicité
 * ferait échouer le second sans que l'utilisateur comprenne pourquoi. En le
 * lisant, le second obtient 3.
 */
async function prochaineVersion(portefeuilleId: string): Promise<number> {
  const { data, error } = await supabase()
    .from("portfolio_versions")
    .select("version")
    .eq("portfolio_id", portefeuilleId)
    .order("version", { ascending: false })
    .limit(1);
  if (error) throw error;
  return (data?.[0]?.version ?? 0) + 1;
}

export function BoutonSauvegarder({ source }: { source: SourceSauvegarde }) {
  const { session } = useSession();
  const [nom, setNom] = useState("");
  const [etat, setEtat] = useState<"repos" | "en_cours" | "fait">("repos");
  const [erreur, setErreur] = useState<string | null>(null);

  /**
   * ⚠️ **« Saved as X » survivait au recalcul.**
   *
   * L'état retombait à « fait » et n'en repartait jamais. On enregistrait un
   * portefeuille, on changeait de capital ou de profil, l'atelier calculait
   * une allocation DIFFÉRENTE — et l'écran continuait d'affirmer, juste en
   * dessous, qu'elle était enregistrée. Elle ne l'était pas : c'est la
   * précédente qui l'était, et le lien « See my portfolios » menait à un
   * portefeuille qui ne ressemblait pas à celui qu'on avait sous les yeux.
   *
   * C'est la faute que le dépôt refuse partout ailleurs — un écran qui
   * affirme au lieu d'attendre — appliquée à la seule action qui écrit
   * quelque chose de durable.
   *
   * L'identité de la source suffit à le voir : elle porte la date de calcul
   * et l'empreinte du moteur, donc deux allocations distinctes ne peuvent pas
   * la partager. On repart de « repos » dès qu'elle bouge — le nom saisi, lui,
   * est CONSERVÉ : le perdre obligerait à le retaper pour enregistrer la
   * variante qu'on vient de produire, ce qui est justement le geste attendu.
   */
  const identite = `${source.creee_le ?? ""}|${source.hypotheses?.engine_version ?? ""}|${JSON.stringify(source.poids ?? {})}`;
  const identitePrecedente = useRef(identite);
  useEffect(() => {
    if (identitePrecedente.current === identite) return;
    identitePrecedente.current = identite;
    setEtat("repos");
    setErreur(null);
  }, [identite]);

  if (session.etat === "chargement") return null;

  if (session.etat === "anonyme") {
    return (
      <p className="filet mt-10 pt-5 text-[13px] leading-relaxed text-neutral-500">
        <a
          href="/account"
          className="text-quant-cyan underline decoration-quant-cyan/40 underline-offset-4"
        >
          Sign in
        </a>{" "}
        to save this portfolio and find it later, with the rules that produced
        it.
      </p>
    );
  }

  const utilisateur = session.session.user.id;
  const nomFinal = nom.trim() || "My portfolio";

  async function sauvegarder() {
    if (etat === "en_cours") return;
    setEtat("en_cours");
    setErreur(null);
    try {
      const client = supabase();
      // Un portefeuille par NOM : réutilisé s'il existe, pour que
      // « regénérer » ajoute une version au lieu de créer un doublon.
      const { data: existant } = await client
        .from("portfolios")
        .select("id")
        .eq("name", nomFinal)
        .is("archived_at", null)
        .maybeSingle();

      let portefeuilleId = existant?.id as string | undefined;
      if (!portefeuilleId) {
        const { data, error } = await client
          .from("portfolios")
          .insert({ user_id: utilisateur, name: nomFinal })
          .select("id")
          .single();
        if (error) throw error;
        portefeuilleId = data.id as string;
      }

      const capital = source.profil.capital;
      const { error } = await client.from("portfolio_versions").insert({
        portfolio_id: portefeuilleId,
        user_id: utilisateur, // imposé par le déclencheur de toute façon
        version: await prochaineVersion(portefeuilleId),
        risk_profile: source.profil.profil_risque,
        horizon_days: source.profil.horizon_jours,
        // En CENTIMES et en entier : un montant en flottant finit par
        // afficher 4999.999999 dans un total.
        capital_cents:
          typeof capital === "number" ? Math.round(capital * 100) : null,
        currency: source.profil.devise ?? "EUR",
        market_date:
          source.hypotheses.marche_arrete_le ?? source.creee_le.slice(0, 10),
        engine_version: source.hypotheses.engine_version ?? "unknown",
        allocation: source.poids,
        constraints: source.hypotheses.contraintes_utilisateur ?? {},
        // ⚠️ Les trois colonnes que le schéma réclame et que RIEN n'écrivait.
        // Le coût est dérisoire — les vues d'un rapport réel font ~870 octets
        // pour cinq actifs, le journal du garde-fou au plus trois entrées —
        // et sans elles une version sauvegardée n'est plus qu'un résultat sans
        // ses entrées : exactement ce que ce dépôt s'interdit depuis v1.
        views_dated: source.hypotheses.vues_datees_du ?? null,
        ai_views: source.hypotheses.vues_utilisees ?? null,
        guard_log: source.garde_fou?.journal ?? [],
      });
      if (error) throw error;
      setEtat("fait");
    } catch {
      setEtat("repos");
      setErreur("We couldn't save it. Check your connection and try again.");
    }
  }

  return (
    <div className="filet mt-10 pt-5">
      {etat === "fait" ? (
        <p className="text-[13.5px] leading-relaxed text-neutral-300">
          Saved as <span className="text-white">{nomFinal}</span>.{" "}
          <a
            href="/account"
            className="text-quant-cyan underline decoration-quant-cyan/40 underline-offset-4"
          >
            See my portfolios →
          </a>
        </p>
      ) : (
        <div className="flex flex-wrap items-end gap-4">
          <label className="min-w-[220px] flex-1">
            <span className="font-mono text-[10.5px] uppercase tracking-[0.16em] text-neutral-600">
              Name this portfolio
            </span>
            <input
              value={nom}
              onChange={(e) => setNom(e.target.value)}
              maxLength={120}
              placeholder="My balanced crypto portfolio"
              className="mt-1.5 w-full border-b border-white/15 bg-transparent pb-2 text-[14px] text-white outline-none transition-colors focus:border-quant-cyan"
            />
          </label>
          <button
            type="button"
            onClick={() => void sauvegarder()}
            disabled={etat === "en_cours"}
            className="min-h-11 font-mono text-[11px] uppercase tracking-[0.16em] text-quant-cyan transition-opacity hover:opacity-70 disabled:opacity-40"
          >
            {etat === "en_cours" ? "saving…" : "Save this portfolio →"}
          </button>
          <span aria-live="polite" className="sr-only">
            {etat === "en_cours" ? "Saving your portfolio" : ""}
          </span>
        </div>
      )}
      {erreur && (
        <p className="mt-3 font-mono text-[12px] text-quant-down/90">{erreur}</p>
      )}
    </div>
  );
}
