"use client";

/**
 * Les portefeuilles sauvegardés.
 *
 * ⚠️ **Chaque version affiche SES propres contraintes**, celles figées avec
 * elle — jamais les préférences courantes du profil. Un utilisateur qui change
 * d'avis verrait sinon ses anciens portefeuilles réécrits sous ses yeux, et la
 * phrase « ce portefeuille a été généré avec ces préférences » deviendrait
 * fausse rétroactivement. C'est tout l'argument de la reproductibilité.
 */

import { formatPercentPlain, TICKER_COLORS } from "@/lib/utils";
import {
  preferencesDepuis,
  supabase,
  type PortefeuilleSauvegarde,
} from "@/lib/supabase";
import { enPhrases } from "./preferences";

export async function chargerPortefeuilles(): Promise<
  PortefeuilleSauvegarde[]
> {
  // Aucun filtre sur `user_id` : RLS ne rend QUE les lignes de l'appelant.
  // En ajouter un donnerait l'illusion que c'est lui qui protège — et le jour
  // où quelqu'un l'oublierait, on croirait la sécurité perdue alors qu'elle
  // n'a jamais été là.
  const { data, error } = await supabase()
    .from("portfolios")
    .select(
      "id, name, updated_at, portfolio_versions(id, portfolio_id, version, " +
        "risk_profile, horizon_days, capital_cents, currency, market_date, " +
        "engine_version, allocation, constraints, created_at)",
    )
    .is("archived_at", null)
    .order("updated_at", { ascending: false });
  if (error) throw error;
  return (data ?? []) as unknown as PortefeuilleSauvegarde[];
}

export async function supprimerPortefeuille(id: string) {
  const { error } = await supabase().from("portfolios").delete().eq("id", id);
  if (error) throw error;
}

function Barre({ poids }: { poids: Record<string, number> }) {
  const lignes = Object.entries(poids)
    .filter(([, v]) => v > 0.0005)
    .sort((a, b) => b[1] - a[1]);
  return (
    <div className="mt-3">
      <div className="flex h-2 w-full overflow-hidden">
        {lignes.map(([t, v]) => (
          <div
            key={t}
            style={{
              width: `${v * 100}%`,
              backgroundColor: TICKER_COLORS[t] ?? "#94a3b8",
            }}
          />
        ))}
      </div>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 font-mono text-[11px] tabular-nums text-neutral-400">
        {lignes.map(([t, v]) => (
          <span key={t}>
            <span style={{ color: TICKER_COLORS[t] ?? "#94a3b8" }}>
              {t.replace("-USD", "")}
            </span>{" "}
            {formatPercentPlain(v, 1)}
          </span>
        ))}
      </div>
    </div>
  );
}

export function Historique({
  portefeuilles,
  onSupprimer,
}: {
  portefeuilles: PortefeuilleSauvegarde[];
  onSupprimer: (id: string) => void;
}) {
  if (portefeuilles.length === 0) {
    return (
      <section>
        <h2 className="surtitre text-neutral-600">My portfolios</h2>
        <p className="mt-3 max-w-[540px] text-[13.5px] leading-relaxed text-neutral-500">
          Nothing saved yet. Build a portfolio and press{" "}
          <span className="text-neutral-300">Save this portfolio</span> — it
          will keep the allocation, the date, and the preferences that produced
          it.
        </p>
      </section>
    );
  }

  return (
    <section>
      <h2 className="surtitre text-neutral-600">My portfolios</h2>
      <div className="mt-6 space-y-10">
        {portefeuilles.map((p) => {
          // Le plus récent d'abord : c'est celui qu'on vient de créer.
          const versions = [...(p.portfolio_versions ?? [])].sort(
            (a, b) => b.version - a.version,
          );
          return (
            <article key={p.id} className="filet pt-5">
              <div className="flex flex-wrap items-baseline justify-between gap-3">
                <h3 className="text-[16px] text-white">{p.name}</h3>
                <button
                  type="button"
                  onClick={() => onSupprimer(p.id)}
                  className="min-h-11 font-mono text-[10.5px] uppercase tracking-[0.14em] text-neutral-600 transition-colors hover:text-quant-down"
                >
                  delete
                </button>
              </div>

              <div className="mt-4 space-y-6">
                {versions.map((v, i) => {
                  const contraintes = enPhrases(preferencesDepuis(v.constraints));
                  return (
                    <div key={v.id}>
                      <p className="flex flex-wrap items-baseline gap-x-3 font-mono text-[11px] uppercase tracking-[0.14em] text-neutral-500">
                        <span className={i === 0 ? "text-quant-cyan" : ""}>
                          version {v.version}
                          {i === 0 ? " · latest" : ""}
                        </span>
                        <span>{v.created_at.slice(0, 10)}</span>
                        <span className="text-neutral-600">
                          {v.risk_profile}
                        </span>
                        {v.capital_cents != null && (
                          <span className="text-neutral-600">
                            {(v.capital_cents / 100).toLocaleString("en-GB")}{" "}
                            {v.currency}
                          </span>
                        )}
                      </p>
                      <Barre poids={v.allocation} />
                      <p className="mt-2 text-[12px] leading-relaxed text-neutral-500">
                        {contraintes.length > 0 ? (
                          <>
                            <span className="text-neutral-400">
                              Your rules that day:
                            </span>{" "}
                            {contraintes.join(" · ")}
                          </>
                        ) : (
                          "No personal rules — the model decided everything."
                        )}
                      </p>
                      {/* La provenance : le marché ET le moteur. Sans eux, on
                          saurait CE qui a été montré, jamais avec quoi il a
                          été calculé. */}
                      <p className="mt-1 font-mono text-[10.5px] text-neutral-700">
                        market {v.market_date} · engine {v.engine_version}
                      </p>
                    </div>
                  );
                })}
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}
