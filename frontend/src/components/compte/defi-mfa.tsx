"use client";

/**
 * Le défi TOTP à la connexion — la moitié du MFA qui PROTÈGE.
 *
 * Enrôler un facteur ne sert à rien si le mot de passe seul continue
 * d'ouvrir le compte : GoTrue rend une session AAL1 dès `signInWithPassword`,
 * et c'est l'écran qui doit exiger l'élévation avant de montrer quoi que ce
 * soit de personnel. `useNiveauMfa` pose la question ; tant que la réponse
 * est « aal2 exigé, session en aal1 », le compte affiche CE défi à la place
 * de son contenu.
 *
 * ⚠️ Le code ne part QUE vers GoTrue (`mfa.verify`) — aucune route ORBIT ne
 * le transporte, notre backend n'en voit jamais un. Et le refus reste
 * possible : « sign out » est offert à côté du champ, parce qu'un écran
 * verrouillé sans sortie est un piège.
 */

import { useCallback, useEffect, useState } from "react";

import { OrbitLoader } from "@/components/ui/orbit-loader";
import { supabase } from "@/lib/supabase";
import { MessageFormulaire } from "./champs";
import { useSession } from "./session";

/** `null` tant qu'on ne sait pas — démarrer à « pas requis » ferait
 *  clignoter les données du compte AVANT le défi, ce qui est précisément ce
 *  que le défi existe pour empêcher. */
export function useNiveauMfa(): { requis: boolean | null; reverifier: () => void } {
  const { session } = useSession();
  const [requis, setRequis] = useState<boolean | null>(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    if (session.etat !== "connecte") {
      setRequis(null);
      return;
    }
    let vivant = true;
    void supabase()
      .auth.mfa.getAuthenticatorAssuranceLevel()
      .then(({ data, error }) => {
        if (!vivant) return;
        if (error) {
          // Ne pas savoir n'ouvre PAS la porte : on retient l'utilisateur
          // sur le défi plutôt que de montrer le compte dans le doute.
          setRequis(true);
          return;
        }
        setRequis(data.nextLevel === "aal2" && data.currentLevel === "aal1");
      });
    return () => {
      vivant = false;
    };
  }, [session, version]);

  const reverifier = useCallback(() => setVersion((v) => v + 1), []);
  return { requis, reverifier };
}

export function DefiMfa({ onEleve }: { onEleve: () => void }) {
  const { seDeconnecter } = useSession();
  const [code, setCode] = useState("");
  const [enCours, setEnCours] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);

  async function verifier(e: React.FormEvent) {
    e.preventDefault();
    if (enCours || code.trim().length !== 6) return;
    setEnCours(true);
    setErreur(null);
    try {
      const client = supabase();
      const { data: facteurs, error: erreurListe } =
        await client.auth.mfa.listFactors();
      if (erreurListe) throw erreurListe;
      const facteur = (facteurs.totp ?? []).find(
        (f) => f.status === "verified",
      );
      if (!facteur) throw new Error("aucun facteur");
      // Le défi est demandé PAR tentative : un challenge expiré rendrait un
      // refus indistinguable d'un mauvais code.
      const { data: defi, error: erreurDefi } = await client.auth.mfa.challenge(
        { factorId: facteur.id },
      );
      if (erreurDefi) throw erreurDefi;
      const { error } = await client.auth.mfa.verify({
        factorId: facteur.id,
        challengeId: defi.id,
        code: code.trim(),
      });
      if (error) {
        setErreur(
          "That code didn't match. Codes rotate every 30 seconds — try the current one.",
        );
        return;
      }
      onEleve();
    } catch {
      setErreur("The verification couldn't run. Try again in a moment.");
    } finally {
      setEnCours(false);
    }
  }

  return (
    <div className="mx-auto w-full max-w-[420px]">
      <p className="surtitre text-neutral-600">Two-factor authentication</p>
      <h1 className="display-s mt-3 text-white">One more step</h1>
      <p className="mt-3 text-[13.5px] leading-relaxed text-neutral-500">
        This account asks for a code from its authenticator app at sign-in.
      </p>
      <form onSubmit={verifier} className="mt-8 space-y-5">
        <label className="block">
          <span className="font-mono text-[10.5px] uppercase tracking-[0.16em] text-neutral-600">
            6-digit code
          </span>
          <input
            type="text"
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={6}
            autoFocus
            value={code}
            onChange={(e) => setCode(e.target.value)}
            placeholder="000000"
            className="mt-1.5 w-40 border-b border-white/15 bg-transparent pb-2 font-mono text-[18px] tracking-[0.3em] text-white outline-none transition-colors placeholder:text-neutral-700 focus:border-quant-cyan"
          />
        </label>
        {enCours ? (
          <OrbitLoader size="sm" texte="checking the code…" />
        ) : (
          <div className="flex items-center gap-6">
            <button
              type="submit"
              disabled={code.trim().length !== 6}
              className="min-h-11 font-mono text-[11px] uppercase tracking-[0.16em] text-quant-cyan transition-opacity hover:opacity-70 disabled:opacity-40"
            >
              Verify →
            </button>
            <button
              type="button"
              onClick={() => void seDeconnecter()}
              className="min-h-11 font-mono text-[10.5px] uppercase tracking-[0.14em] text-neutral-500 transition-colors hover:text-white"
            >
              sign out instead
            </button>
          </div>
        )}
        <span aria-live="polite" className="sr-only">
          {enCours ? "Checking the code" : (erreur ?? "")}
        </span>
      </form>
      {erreur && <MessageFormulaire genre="erreur">{erreur}</MessageFormulaire>}
    </div>
  );
}
