"use client";

/**
 * Sécurité du compte — la double authentification (TOTP).
 *
 * **Qui fait quoi, et c'est tout le sujet.** GoTrue génère le secret, rend le
 * QR, vérifie les codes et élève la session : NOTRE application ne voit ni ne
 * stocke jamais un secret TOTP — elle affiche ce que GoTrue lui rend, à
 * l'utilisateur qui vient de prouver sa session, et rien d'autre. Le code à
 * six chiffres ne part QUE vers GoTrue ; il n'existe aucune route ORBIT qui
 * le transporte.
 *
 * ⚠️ **Un facteur abandonné en cours d'enrôlement est RETIRÉ, pas laissé.**
 * `enroll` crée un facteur « unverified » ; si l'utilisateur ferme l'écran
 * sans confirmer, ce fantôme resterait attaché au compte et le décompte des
 * facteurs mentirait. L'annulation appelle `unenroll` sur ce qui vient
 * d'être créé.
 *
 * ⚠️ **Le secret s'affiche AUSSI en texte.** Un QR seul suppose un second
 * appareil avec caméra ; la saisie manuelle est le chemin de secours et
 * d'accessibilité.
 */

import { useCallback, useEffect, useState } from "react";

import { OrbitLoader } from "@/components/ui/orbit-loader";
import { supabase } from "@/lib/supabase";
import { MessageFormulaire } from "./champs";
import { ChangerLeMotDePasse } from "./mot-de-passe";

type Facteur = { id: string; friendly_name?: string | null; status: string };

type Enrolement = {
  id: string;
  qr: string; // data URI SVG rendu par GoTrue
  secret: string;
  code: string;
};

export function Securite() {
  const [facteurs, setFacteurs] = useState<Facteur[] | null>(null);
  const [enrolement, setEnrolement] = useState<Enrolement | null>(null);
  const [enCours, setEnCours] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  /** « pas encore lu » et « pas pu lire » : sans la distinction,
   *  une panne définitive laisse un chargeur éternel. */
  const [echecLecture, setEchecLecture] = useState(false);

  const recharger = useCallback(async () => {
    try {
      const { data, error } = await supabase().auth.mfa.listFactors();
      if (error) throw error;
      setFacteurs((data.totp ?? []).filter((f) => f.status === "verified"));
      setEchecLecture(false);
    } catch {
      setErreur("We couldn't read your security settings. Reload to retry.");
      /**
       * ⚠️ **`setFacteurs([])` PROPOSAIT d'activer une double
       * authentification déjà active.**
       *
       * Une liste vide se lit « aucun second facteur », donc l'écran offrait
       * de l'enrôler — à quelqu'un qui en a peut-être déjà un. Deux dégâts,
       * et le second est le pire : on cache à l'utilisateur que son compte
       * EST protégé, et on l'invite à un enrôlement qui n'a pas lieu d'être,
       * sur le seul écran où l'on parle de la sécurité de son compte.
       *
       * « On n'a pas pu lire » n'est pas « il n'y en a pas ». Dans le doute,
       * cet écran ne propose rien — la même règle que le défi MFA, qui
       * retient l'écran tant qu'il ne sait pas, parce qu'une erreur de
       * lecture doit FERMER et jamais ouvrir.
       */
      setFacteurs(null);
      setEchecLecture(true);
    }
  }, []);

  useEffect(() => {
    void recharger();
  }, [recharger]);

  async function commencer() {
    setEnCours(true);
    setErreur(null);
    try {
      const { data, error } = await supabase().auth.mfa.enroll({
        factorType: "totp",
        friendlyName: "Authenticator app",
      });
      if (error) throw error;
      setEnrolement({
        id: data.id,
        qr: data.totp.qr_code,
        secret: data.totp.secret,
        code: "",
      });
    } catch {
      setErreur("Two-factor setup couldn't start. Try again in a moment.");
    } finally {
      setEnCours(false);
    }
  }

  async function confirmer(e: React.FormEvent) {
    e.preventDefault();
    if (!enrolement || enCours) return;
    setEnCours(true);
    setErreur(null);
    try {
      const client = supabase();
      const { data: defi, error: erreurDefi } = await client.auth.mfa.challenge(
        { factorId: enrolement.id },
      );
      if (erreurDefi) throw erreurDefi;
      const { error } = await client.auth.mfa.verify({
        factorId: enrolement.id,
        challengeId: defi.id,
        code: enrolement.code.trim(),
      });
      if (error) {
        setErreur(
          "That code didn't match. Codes rotate every 30 seconds — check the app and try the current one.",
        );
        return;
      }
      setEnrolement(null);
      await recharger();
    } catch {
      setErreur("The verification couldn't run. Try again in a moment.");
    } finally {
      setEnCours(false);
    }
  }

  async function annuler() {
    // ⚠️ Le facteur « unverified » créé par enroll est retiré — voir l'en-tête.
    if (enrolement) {
      await supabase()
        .auth.mfa.unenroll({ factorId: enrolement.id })
        .catch(() => {});
    }
    setEnrolement(null);
    setErreur(null);
  }

  async function retirer(id: string) {
    setEnCours(true);
    setErreur(null);
    try {
      const { error } = await supabase().auth.mfa.unenroll({ factorId: id });
      if (error) throw error;
      await recharger();
    } catch {
      setErreur("The factor couldn't be removed. Try again in a moment.");
    } finally {
      setEnCours(false);
    }
  }

  return (
    <section>
      <p className="surtitre text-neutral-600">Security</p>
      <h2 className="mt-3 text-[17px] font-medium text-white">
        Two-factor authentication
      </h2>
      <p className="mesure mt-2 text-[13px] leading-relaxed text-neutral-500">
        A code from an authenticator app, asked at sign-in on top of your
        password. The secret lives in the authentication service and in your
        app — ORBIT never sees or stores it.
      </p>

      {facteurs === null ? (
        echecLecture ? (
          // On ne PROPOSE rien tant qu'on ne sait pas : offrir d'activer une
          // protection déjà active est pire que de ne rien offrir.
          <p className="mesure mt-6 text-[13px] leading-relaxed text-neutral-400">
            We could not read whether two-factor authentication is on for this
            account, so nothing is offered here — your settings are unchanged.
            Reload the page to check.
          </p>
        ) : (
          <div className="mt-6">
            <OrbitLoader size="sm" texte="reading your security settings…" />
          </div>
        )
      ) : enrolement ? (
        <form onSubmit={confirmer} className="mt-6 space-y-5">
          <div className="flex flex-wrap items-start gap-6">
            {/* Le QR vient de GoTrue tel quel (data URI SVG). */}
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={enrolement.qr}
              alt="QR code to scan with your authenticator app"
              width={148}
              height={148}
              className="rounded bg-white p-2"
            />
            <div className="min-w-0 flex-1 space-y-3">
              <p className="text-[13px] leading-relaxed text-neutral-400">
                Scan this with your authenticator app, or type the secret
                by hand:
              </p>
              <code
                data-secret-manuel
                className="block break-all font-mono text-[12px] tracking-wide text-neutral-300"
              >
                {enrolement.secret}
              </code>
              <label className="block">
                <span className="font-mono text-[10.5px] uppercase tracking-[0.16em] text-neutral-600">
                  6-digit code from the app
                </span>
                <input
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  value={enrolement.code}
                  onChange={(e) =>
                    setEnrolement({ ...enrolement, code: e.target.value })
                  }
                  placeholder="000000"
                  className="mt-1.5 w-40 border-b border-white/15 bg-transparent pb-2 font-mono text-[18px] tracking-[0.3em] text-white outline-none transition-colors placeholder:text-neutral-700 focus:border-quant-cyan"
                />
              </label>
            </div>
          </div>
          <div className="flex items-center gap-6">
            <button
              type="submit"
              disabled={enCours || enrolement.code.trim().length !== 6}
              className="min-h-11 font-mono text-[11px] uppercase tracking-[0.16em] text-quant-cyan transition-opacity hover:opacity-70 disabled:opacity-40"
            >
              {enCours ? "verifying…" : "Turn it on →"}
            </button>
            <button
              type="button"
              onClick={() => void annuler()}
              className="min-h-11 font-mono text-[10.5px] uppercase tracking-[0.14em] text-neutral-500 transition-colors hover:text-white"
            >
              cancel
            </button>
          </div>
        </form>
      ) : facteurs.length > 0 ? (
        <div className="mt-6 space-y-3">
          {facteurs.map((f) => (
            <div
              key={f.id}
              className="filet flex items-center justify-between gap-4 pt-4"
            >
              <div>
                <p className="text-[13.5px] text-white">
                  {f.friendly_name || "Authenticator app"}
                </p>
                <p className="font-mono text-[10.5px] uppercase tracking-[0.14em] text-quant-up/80">
                  active — codes asked at sign-in
                </p>
              </div>
              <button
                type="button"
                onClick={() => void retirer(f.id)}
                disabled={enCours}
                className="min-h-11 font-mono text-[10.5px] uppercase tracking-[0.14em] text-neutral-500 transition-colors hover:text-quant-down disabled:opacity-40"
              >
                remove
              </button>
            </div>
          ))}
        </div>
      ) : (
        <button
          type="button"
          onClick={() => void commencer()}
          disabled={enCours}
          className="filet mt-6 min-h-11 pt-4 font-mono text-[11px] uppercase tracking-[0.16em] text-quant-cyan transition-opacity hover:opacity-70 disabled:opacity-40"
        >
          {enCours ? "starting…" : "Set up two-factor authentication →"}
        </button>
      )}

      {erreur && <MessageFormulaire genre="erreur">{erreur}</MessageFormulaire>}

      {/* ⚠️ La section ne couvrait que le TOTP : un utilisateur CONNECTÉ ne
          pouvait pas changer son mot de passe autrement qu'en se déconnectant
          et en passant par un courriel — le parcours de quelqu'un qui l'a
          PERDU, imposé à quelqu'un qui l'a en tête. */}
      <ChangerLeMotDePasse />
    </section>
  );
}
