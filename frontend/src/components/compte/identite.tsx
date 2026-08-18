"use client";

/**
 * Qui vous êtes, et ce que l'atelier doit supposer de vous.
 *
 * ## Pourquoi cet écran existe
 *
 * `profiles` porte quatre colonnes depuis la migration `0001`. Trois d'entre
 * elles — `display_name`, `default_risk_profile`, `default_horizon_days` —
 * n'étaient **lues par aucune ligne du produit** : l'écran des préférences ne
 * sélectionnait que `default_constraints`, et l'atelier repartait de
 * « Balanced / 180 jours » pour tout le monde.
 *
 * Une préférence stockée sans jamais être appliquée est pire qu'une préférence
 * absente : c'est une promesse que le produit ne tient pas. C'est déjà le
 * reproche reçu sur les contraintes — « il continue à donner le même
 * portefeuille » — et il portait cette fois sur un écran qui, lui, marchait.
 *
 * ## Ce qu'on n'a PAS mis, et pourquoi
 *
 * ⚠️ **Pas de devise préférée.** ORBIT sort des euros parce que le capital est
 * saisi en euros ; afficher « $ » exigerait un taux de change, donc une source
 * de plus, datée et faillible. Multiplier par un taux écrit en dur serait
 * exactement la donnée inventée que le principe n°1 interdit — et sur le seul
 * écran du produit qui montre un montant.
 *
 * ⚠️ **Pas de téléversement d'avatar.** Deux lettres sur une pastille disent la
 * même chose et ne peuvent pas devenir un vecteur de contenu hostile, ni une
 * facture de stockage.
 *
 * ⚠️ **Pas de préférences de notification.** Le produit n'envoie aucun courriel
 * en dehors de l'authentification. Un interrupteur qui ne commande rien est un
 * mensonge d'interface.
 */

import { OrbitLoader } from "@/components/ui/orbit-loader";
import { SegmentedControl } from "@/components/ui";
import { HORIZONS, PROFILS } from "@/lib/profils";
import { NOM_MAX, initiales, type Profil } from "@/lib/supabase";

export function Identite({
  courriel,
  valeur,
  onChange,
  onEnregistrer,
  enregistrement,
}: {
  courriel: string;
  valeur: Profil;
  onChange: (p: Profil) => void;
  onEnregistrer: () => void;
  enregistrement: "repos" | "en_cours" | "enregistre";
}) {
  return (
    <section>
      <h2 className="surtitre text-neutral-600">You</h2>

      <div className="mt-6 flex items-center gap-5">
        {/* La pastille d'initiales. `aria-hidden` : le nom est juste à côté en
            toutes lettres, et le lecteur d'écran n'a rien à gagner à épeler
            deux lettres qui le répètent. */}
        <div
          aria-hidden="true"
          className="flex h-14 w-14 shrink-0 items-center justify-center rounded-full border border-white/15 bg-white/[0.04] font-mono text-[15px] tracking-[0.08em] text-white"
        >
          {initiales(valeur.nom, courriel)}
        </div>
        <div className="min-w-0">
          <p className="truncate text-[15px] text-white">
            {valeur.nom ?? courriel}
          </p>
          {/* Le courriel reste visible même quand un nom est posé : c'est
              l'identifiant avec lequel on se connecte, et le cacher forcerait
              à s'en souvenir pour rien. */}
          {valeur.nom && (
            <p className="mt-1 truncate font-mono text-[11.5px] text-neutral-600">
              {courriel}
            </p>
          )}
        </div>
      </div>

      <label className="mt-8 block">
        <span className="surtitre text-neutral-600">Display name</span>
        <input
          type="text"
          value={valeur.nom ?? ""}
          maxLength={NOM_MAX}
          placeholder="optional"
          onChange={(e) => onChange({ ...valeur, nom: e.target.value })}
          className="mt-3 min-h-11 w-full max-w-[380px] border-b border-white/15 bg-transparent pb-2 text-[15px] text-white outline-none transition-colors placeholder:text-neutral-700 focus:border-white/40"
        />
      </label>

      <h3 className="surtitre mt-14 text-neutral-600">Your defaults</h3>
      <p className="mt-3 max-w-[560px] text-[13.5px] leading-relaxed text-neutral-400">
        Where the portfolio builder starts when you open it. You can still
        change either one for a single run — that choice is not saved back here.
      </p>

      <div className="mt-6 space-y-6">
        <SegmentedControl
          value={valeur.profil_de_risque}
          onChange={(v) => onChange({ ...valeur, profil_de_risque: v })}
          options={PROFILS}
          libelle="Default risk tolerance"
        />
        <SegmentedControl
          value={valeur.horizon_jours}
          onChange={(v) => onChange({ ...valeur, horizon_jours: v })}
          options={HORIZONS}
          libelle="Default holding horizon"
        />
      </div>

      <div className="mt-8 flex items-center gap-4">
        <button
          type="button"
          onClick={onEnregistrer}
          disabled={enregistrement === "en_cours"}
          className="min-h-11 border border-white/20 px-5 font-mono text-[10.5px] uppercase tracking-[0.14em] text-white transition-colors hover:border-white/50 disabled:opacity-40"
        >
          {enregistrement === "en_cours" ? "saving…" : "save"}
        </button>
        {enregistrement === "en_cours" && <OrbitLoader size="sm" />}
        {/* `aria-live` : sans lui, la confirmation n'existe que pour les
            voyants — et c'est la seule preuve que le clic a fait quelque
            chose. */}
        <span
          aria-live="polite"
          className="font-mono text-[11px] text-quant-up"
        >
          {enregistrement === "enregistre" ? "saved ✓" : ""}
        </span>
      </div>
    </section>
  );
}
