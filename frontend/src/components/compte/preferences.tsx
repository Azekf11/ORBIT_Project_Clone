"use client";

/**
 * Les préférences, en langage d'humain.
 *
 * **La règle de cet écran** : personne n'écrit de JSON, personne ne lit le mot
 * « contrainte ». On choisit par actif entre trois postures — laisser faire,
 * ne pas en vouloir, ou fixer une borne — et l'interface traduit en
 * `{exclus, poids_min, poids_max}`, le vocabulaire exact que le backend
 * attend et que la version sauvegardée fige.
 *
 * ⚠️ **L'écran ne juge JAMAIS de la faisabilité.** « BTC au moins 60 % ET ETH
 * au moins 60 % » est refusé par le moteur, avec ses conflits nommés ; le
 * front qui trancherait lui-même deviendrait une seconde autorité, et les deux
 * finiraient par diverger. Il se contente d'AFFICHER le refus quand il vient.
 */

import { useEffect, useState } from "react";

import {
  NOM_MAX,
  profilDepuis,
  supabase,
  type Preferences,
  type Profil,
} from "@/lib/supabase";
import { TICKER_COLORS } from "@/lib/utils";

/** Les cinq actifs du projet. Le libellé court est celui que le produit
 *  affiche partout ailleurs — deux vocabulaires pour un même actif est le
 *  genre de détail qui fait douter d'un écran qui parle d'argent. */
const ACTIFS = [
  { ticker: "BTC-USD", nom: "Bitcoin", court: "BTC" },
  { ticker: "ETH-USD", nom: "Ethereum", court: "ETH" },
  { ticker: "SOL-USD", nom: "Solana", court: "SOL" },
  { ticker: "XRP-USD", nom: "XRP", court: "XRP" },
  { ticker: "USDT-USD", nom: "Tether", court: "USDT" },
] as const;

type Posture = "libre" | "exclu" | "borne";

function postureDe(t: string, p: Preferences): Posture {
  if (p.exclus.includes(t)) return "exclu";
  if (t in p.poids_min || t in p.poids_max) return "borne";
  return "libre";
}

export function Preferences({
  valeur,
  onChange,
  onEnregistrer,
  enregistrement,
  erreur,
}: {
  valeur: Preferences;
  onChange: (p: Preferences) => void;
  onEnregistrer: () => void;
  enregistrement: "repos" | "en_cours" | "enregistre";
  erreur: string | null;
}) {
  /**
   * Les plafonds RÉELS du garde-fou, servis par `/backend/profiles`.
   *
   * Jamais écrits en dur : ils vivent dans `risk_guard.PROFILS`, et une copie
   * ici mentirait au premier ajustement. C'est la règle du dépôt — une seule
   * déclaration par vérité — appliquée à un texte d'interface.
   */
  const [plafonds, setPlafonds] = useState<
    Record<string, { plafond: number; minimum: number }>
  >({});
  useEffect(() => {
    let vivant = true;
    fetch("/backend/profiles", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (!vivant || !d?.profils) return;
        const table: Record<string, { plafond: number; minimum: number }> = {};
        for (const [nom, p] of Object.entries(d.profils as Record<string, {
          poids_max_par_actif_risque?: number;
          actifs_minimum?: number;
        }>)) {
          if (typeof p.poids_max_par_actif_risque === "number"
              && typeof p.actifs_minimum === "number") {
            table[nom] = {
              plafond: p.poids_max_par_actif_risque,
              minimum: p.actifs_minimum,
            };
          }
        }
        setPlafonds(table);
      })
      // Un bandeau d'aide qui ne se charge pas ne doit rien casser : sans
      // plafonds, on n'avertit simplement pas.
      .catch(() => {});
    return () => { vivant = false; };
  }, []);

  const autorises = ACTIFS.filter((a) => !valeur.exclus.includes(a.ticker)).length;
  /**
   * Les profils qu'un univers réduit rend MÉCANIQUEMENT insatisfiables.
   *
   * Sous « modéré » (45 %), deux actifs plafonnent à 90 % et ne peuvent pas
   * remplir le portefeuille. Le serveur le refuse — à juste titre — mais
   * l'utilisateur ne devrait pas avoir à faire l'aller-retour pour
   * l'apprendre.
   *
   * ⚠️ **Le minimum est LU, plus jamais recalculé ici.** Cet écran le
   * dérivait de `ceil(1 / plafond_max)` — la formule que `contraintes.py`
   * documente explicitement comme FAUSSE, parce que les plafonds ne sont pas
   * homogènes : le refuge a le sien, plus haut que celui des actifs risqués
   * sur le profil prudent. Le front n'avait d'ailleurs pas le choix, la route
   * ne servant pas le plafond du refuge.
   *
   * Mesuré avant correction : sur les trois profils du jour les deux formules
   * COÏNCIDENT (3, 3, 2). L'écran ne mentait donc pas — il aurait menti au
   * premier ajustement de borne, sans que rien ne le signale. C'est le
   * scénario que le dépôt appelle « deux valeurs qui coïncident aujourd'hui »
   * et qu'il refuse de laisser vivre.
   */
  const bloques = Object.entries(plafonds)
    .map(([nom, p]) => ({
      nom,
      plafondPct: Math.round(p.plafond * 100),
      minimum: p.minimum,
    }))
    .filter((b) => autorises < b.minimum)
    .sort((x, y) => x.minimum - y.minimum);

  function changerPosture(ticker: string, posture: Posture) {
    const exclus = valeur.exclus.filter((t) => t !== ticker);
    const min = { ...valeur.poids_min };
    const max = { ...valeur.poids_max };
    delete min[ticker];
    delete max[ticker];
    if (posture === "exclu") exclus.push(ticker);
    // « Borne » démarre à un maximum de 30 % : une valeur de départ neutre
    // vaut mieux qu'un champ vide, qui obligerait à deviner l'unité.
    if (posture === "borne") max[ticker] = 0.3;
    onChange({ exclus, poids_min: min, poids_max: max });
  }

  function changerBorne(ticker: string, cle: "min" | "max", pct: string) {
    const n = Number(pct);
    const champ = cle === "min" ? "poids_min" : "poids_max";
    const copie = { ...valeur[champ] };
    if (pct === "" || Number.isNaN(n)) delete copie[ticker];
    // On borne À LA SAISIE entre 0 et 100 : laisser taper 400 puis se faire
    // refuser par le serveur ferait payer un aller-retour pour rien.
    else copie[ticker] = Math.min(100, Math.max(0, n)) / 100;
    onChange({ ...valeur, [champ]: copie });
  }

  return (
    <section>
      <h2 className="surtitre text-neutral-600">What should your portfolio do?</h2>
      <p className="mt-3 max-w-[560px] text-[13.5px] leading-relaxed text-neutral-400">
        ORBIT decides the split from market data and its model. These are your
        own rules on top of it — they are applied as hard limits, never as a
        suggestion, and never edited afterwards.
      </p>

      {/* ⚠️ L'avertissement AVANT la soumission, et il vient d'un vrai
          retour : en excluant tout sauf deux actifs, l'auteur a reçu « ces
          préférences ne peuvent pas être satisfaites » et en a conclu que le
          produit IGNORAIT ses préférences — alors que le moteur les
          respectait au point de refuser.

          La cause est arithmétique et se dit sans appeler le serveur : un
          plafond par actif de p impose au moins ceil(1/p) actifs autorisés.
          On le dit ici, au moment où la case se coche, plutôt qu'après un
          aller-retour et un refus.

          Le plafond vient de `/backend/profiles` — jamais écrit en dur, sinon
          il mentirait au premier ajustement du garde-fou. */}
      {bloques.length > 0 && (
        <p
          role="status"
          className="mt-6 rounded-lg border border-amber-400/25 bg-amber-950/30 px-4 py-3 text-[12.5px] leading-relaxed text-amber-200"
        >
          {`You have allowed ${autorises} asset${autorises === 1 ? "" : "s"}. ` +
            `${bloques.map((b) => `“${b.nom}” caps each asset at ${b.plafondPct}%, so it needs at least ${b.minimum}`).join("; ")}. ` +
            `With this selection those profiles cannot build a portfolio at all — allow more assets, or use a profile with a higher cap.`}
        </p>
      )}

      <div className="mt-8 space-y-5">
        {ACTIFS.map((a) => {
          const posture = postureDe(a.ticker, valeur);
          return (
            <div key={a.ticker} className="filet pt-4">
              <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <span
                  className="font-mono text-[12px] tracking-[0.1em]"
                  style={{ color: TICKER_COLORS[a.ticker] ?? "#fff" }}
                >
                  {a.court}
                </span>
                <span className="text-[14px] text-white">{a.nom}</span>
              </div>

              <div className="mt-3 flex flex-wrap gap-2">
                {(
                  [
                    ["libre", "Let ORBIT decide"],
                    ["exclu", "I don't want it"],
                    ["borne", "Set my own limit"],
                  ] as const
                ).map(([cle, libelle]) => (
                  <button
                    key={cle}
                    type="button"
                    onClick={() => changerPosture(a.ticker, cle)}
                    aria-pressed={posture === cle}
                    className={
                      "min-h-11 border px-3 py-1.5 text-[12.5px] transition-colors " +
                      (posture === cle
                        ? "border-quant-cyan text-quant-cyan"
                        : "border-white/15 text-neutral-400 hover:text-white")
                    }
                  >
                    {libelle}
                  </button>
                ))}
              </div>

              {posture === "borne" && (
                <div className="mt-3 flex flex-wrap items-center gap-4 text-[13px] text-neutral-400">
                  <label className="flex items-center gap-2">
                    at least
                    <input
                      type="number"
                      min={0}
                      max={100}
                      inputMode="numeric"
                      value={
                        a.ticker in valeur.poids_min
                          ? Math.round(valeur.poids_min[a.ticker] * 100)
                          : ""
                      }
                      onChange={(e) =>
                        changerBorne(a.ticker, "min", e.target.value)
                      }
                      className="w-16 border-b border-white/15 bg-transparent pb-1 text-center tabular-nums text-white outline-none focus:border-quant-cyan"
                      placeholder="—"
                    />
                    %
                  </label>
                  <label className="flex items-center gap-2">
                    at most
                    <input
                      type="number"
                      min={0}
                      max={100}
                      inputMode="numeric"
                      value={
                        a.ticker in valeur.poids_max
                          ? Math.round(valeur.poids_max[a.ticker] * 100)
                          : ""
                      }
                      onChange={(e) =>
                        changerBorne(a.ticker, "max", e.target.value)
                      }
                      className="w-16 border-b border-white/15 bg-transparent pb-1 text-center tabular-nums text-white outline-none focus:border-quant-cyan"
                      placeholder="—"
                    />
                    %
                  </label>
                </div>
              )}
            </div>
          );
        })}
      </div>

      <button
        type="button"
        onClick={onEnregistrer}
        disabled={enregistrement === "en_cours"}
        className="filet mt-8 w-full pt-5 text-left font-mono text-[11px] uppercase tracking-[0.16em] text-quant-cyan transition-opacity hover:opacity-70 disabled:opacity-40"
      >
        {enregistrement === "en_cours"
          ? "saving…"
          : enregistrement === "enregistre"
            ? "Saved ✓"
            : "Save my preferences →"}
      </button>
      <span aria-live="polite" className="sr-only">
        {enregistrement === "en_cours"
          ? "Saving"
          : enregistrement === "enregistre"
            ? "Preferences saved"
            : ""}
      </span>

      {erreur && (
        <p className="mt-3 whitespace-pre-line font-mono text-[12px] leading-relaxed text-quant-down/90">
          {erreur}
        </p>
      )}
    </section>
  );
}

/** Traduit les préférences en une phrase lisible — utilisée sur les
 *  portefeuilles sauvegardés, où l'utilisateur doit RECONNAÎTRE ce qu'il
 *  avait demandé ce jour-là sans relire un formulaire. */
export function enPhrases(p: Preferences): string[] {
  const court = (t: string) =>
    ACTIFS.find((a) => a.ticker === t)?.court ?? t.replace("-USD", "");
  const phrases: string[] = [];
  for (const t of p.exclus) phrases.push(`no ${court(t)}`);
  for (const [t, v] of Object.entries(p.poids_min))
    phrases.push(`at least ${Math.round(v * 100)}% ${court(t)}`);
  for (const [t, v] of Object.entries(p.poids_max))
    phrases.push(`at most ${Math.round(v * 100)}% ${court(t)}`);
  return phrases;
}

/** LE lecteur du profil — les quatre colonnes, un seul endroit.
 *
 * ⚠️ Il n'en sélectionnait qu'UNE (`default_constraints`), et les trois autres
 * dormaient dans la table depuis la migration `0001`. Deux lecteurs de profil
 * finiraient par diverger sur ce qu'ils rapportent ; il n'y en a donc qu'un, et
 * tout appelant prend le champ dont il a besoin. */
export async function chargerProfil(idUtilisateur: string): Promise<Profil> {
  const { data, error } = await supabase()
    .from("profiles")
    .select("display_name, default_risk_profile, default_horizon_days, default_constraints")
    .eq("id", idUtilisateur)
    .maybeSingle();
  if (error) throw error;
  // Aucune ligne encore : les défauts de la TABLE, pas des valeurs inventées
  // ici — sinon le premier enregistrement déplacerait l'écran sans raison.
  return profilDepuis(data);
}

export async function enregistrerProfil(idUtilisateur: string, p: Profil) {
  // `upsert` : la ligne de profil n'existe pas encore à la première
  // connexion. ⚠️ `id` vient de la SESSION, pas d'un champ de formulaire —
  // et de toute façon RLS refuserait un autre identifiant.
  const { error } = await supabase().from("profiles").upsert(
    {
      id: idUtilisateur,
      // Un nom vide s'écrit NULL et jamais "" : deux façons de dire « pas de
      // nom » obligeraient chaque lecteur à connaître les deux.
      display_name: p.nom && p.nom.trim() ? p.nom.trim().slice(0, NOM_MAX) : null,
      default_risk_profile: p.profil_de_risque,
      default_horizon_days: p.horizon_jours,
      default_constraints: p.contraintes,
    },
    { onConflict: "id" },
  );
  if (error) throw error;
}
