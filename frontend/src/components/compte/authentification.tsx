"use client";

/**
 * Connexion, création de compte, mot de passe oublié — un écran, trois modes.
 *
 * ⚠️ **Les messages sont RÉÉCRITS, jamais transportés bruts.** GoTrue rend
 * « Invalid login credentials », « User already registered » — de la langue
 * de développeur. On traduit en une phrase qui dit QUOI FAIRE, et on ne
 * distingue jamais « ce courriel n'existe pas » de « mot de passe faux » :
 * cette distinction est un oracle qui permet d'énumérer les comptes. La même
 * règle vaut pour l'oubli : « si un compte existe, le courriel part » — un
 * écran qui répondrait « adresse inconnue » énumérerait aussi.
 *
 * ⚠️ **Aucun mot de passe n'est stocké par l'application.** GoTrue hache,
 * stocke, gère la session et le lien de réinitialisation ; notre base n'a
 * pas de colonne mot de passe. Ce fichier tient une SAISIE, rien d'autre.
 */

import { useState } from "react";

import { OrbitLoader } from "@/components/ui/orbit-loader";
import { supabase } from "@/lib/supabase";
import {
  BoutonPrincipal,
  ChampMotDePasse,
  ChampTexte,
  ForceMotDePasse,
  MessageFormulaire,
  estPanneReseau,
} from "./champs";

type Mode = "connexion" | "inscription" | "oubli";

/** Le minimum imposé par GoTrue. Le rappeler AVANT l'envoi évite un
 *  aller-retour réseau pour apprendre une règle qu'on connaît. La jauge de
 *  force, elle, reste INFORMATIVE : la seule règle bloquante est celle que
 *  le serveur applique aussi — deux politiques divergeraient. */
const LONGUEUR_MINIMALE = 6;

const TITRES: Record<Mode, { titre: string; intro: string }> = {
  connexion: {
    titre: "Welcome back",
    intro: "Sign in to find your preferences and every portfolio you saved.",
  },
  inscription: {
    titre: "Create your account",
    intro:
      "An account keeps your preferences and your portfolio history. " +
      "Nothing else — ORBIT never asks for money or exchange access.",
  },
  oubli: {
    titre: "Reset your password",
    intro:
      "Tell us the account's email. If it exists, we'll send a link that " +
      "lets you choose a new password.",
  },
};

export function Authentification() {
  const [mode, setMode] = useState<Mode>("connexion");
  const [courriel, setCourriel] = useState("");
  const [motDePasse, setMotDePasse] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [enCours, setEnCours] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const courrielValide = courriel.includes("@");
  const confirmationUtile = mode === "inscription" && confirmation.length > 0;
  const confirmationOk = motDePasse === confirmation;
  const valide =
    mode === "oubli"
      ? courrielValide
      : mode === "connexion"
        ? courrielValide && motDePasse.length >= LONGUEUR_MINIMALE
        : courrielValide &&
          motDePasse.length >= LONGUEUR_MINIMALE &&
          confirmationOk;

  function changerDeMode(prochain: Mode) {
    setMode(prochain);
    setErreur(null);
    setMessage(null);
    setConfirmation("");
  }

  async function envoyer(e: React.FormEvent) {
    e.preventDefault();
    if (!valide || enCours) return;
    setEnCours(true);
    setErreur(null);
    setMessage(null);
    try {
      const client = supabase();
      if (mode === "connexion") {
        const { error } = await client.auth.signInWithPassword({
          email: courriel,
          password: motDePasse,
        });
        if (error) {
          // ⚠️ Un échec RÉSEAU n'est pas un refus d'identifiants, et les
          // confondre envoie l'utilisateur retaper un mot de passe correct
          // pendant que la vraie cause est ailleurs. Mesuré : une CSP qui
          // n'autorisait pas l'origine Supabase produisait exactement ce
          // message sur des identifiants valides.
          setErreur(
            estPanneReseau(error)
              ? "We can't reach the accounts service right now. This is on our side — try again in a moment."
              : "That email and password don't match an account.",
          );
        }
        // Le succès ne fait RIEN ici : `onAuthStateChange` rendra l'écran
        // connecté. Poser l'état des deux côtés créerait deux vérités.
      } else if (mode === "inscription") {
        const { data, error } = await client.auth.signUp({
          email: courriel,
          password: motDePasse,
        });
        if (error) {
          setErreur(
            estPanneReseau(error)
              ? "We can't reach the accounts service right now. This is on our side — try again in a moment."
              : error.message.toLowerCase().includes("already")
                ? "An account already uses this email — sign in instead."
                : "We couldn't create the account. Check the email and try again.",
          );
        } else if (data.session) {
          // Confirmation désactivée : la session arrive tout de suite.
          setMessage(null);
        } else {
          // ⚠️ Confirmation par courriel ACTIVE : `signUp` réussit sans
          // ouvrir de session. Sans cette branche, l'écran resterait sur le
          // formulaire sans un mot, et l'utilisateur croirait à une panne.
          setMessage(
            "Check your inbox — we sent a link to confirm this address.",
          );
        }
      } else {
        // ⚠️ Le lien atterrit sur /account/reset, qui échange le code contre
        // une session PUIS demande le nouveau mot de passe. Le message de
        // succès est le MÊME que l'adresse existe ou non — répondre
        // « adresse inconnue » énumérerait les comptes par l'écran d'oubli.
        const { error } = await client.auth.resetPasswordForEmail(courriel, {
          redirectTo: `${window.location.origin}/account/reset`,
        });
        if (error && estPanneReseau(error)) {
          setErreur(
            "We can't reach the accounts service right now. This is on our side — try again in a moment.",
          );
        } else {
          setMessage(
            "If an account uses this address, a reset link is on its way. " +
              "Open it in this same browser.",
          );
        }
      }
    } catch {
      setErreur("Accounts are unavailable right now. Try again in a moment.");
    } finally {
      setEnCours(false);
    }
  }

  const { titre, intro } = TITRES[mode];

  return (
    <div className="mx-auto w-full max-w-[420px]">
      <p className="surtitre text-neutral-600">Your account</p>
      <h1 className="display-s mt-3 text-white">{titre}</h1>
      <p className="mt-3 text-[13.5px] leading-relaxed text-neutral-500">
        {intro}
      </p>

      <form onSubmit={envoyer} className="mt-8 space-y-5">
        <ChampTexte
          libelle="Email"
          type="email"
          autoComplete="email"
          value={courriel}
          onChange={(e) => setCourriel(e.target.value)}
          placeholder="you@example.com"
        />

        {mode !== "oubli" && (
          <div>
            <ChampMotDePasse
              libelle="Password"
              autoComplete={
                mode === "connexion" ? "current-password" : "new-password"
              }
              value={motDePasse}
              onChange={(e) => setMotDePasse(e.target.value)}
              placeholder={`At least ${LONGUEUR_MINIMALE} characters`}
            />
            {mode === "inscription" && <ForceMotDePasse mdp={motDePasse} />}
          </div>
        )}

        {mode === "inscription" && (
          <div>
            <ChampMotDePasse
              libelle="Confirm password"
              autoComplete="new-password"
              value={confirmation}
              onChange={(e) => setConfirmation(e.target.value)}
              placeholder="The same password, again"
            />
            {/* La divergence se dit PENDANT la saisie, pas au submit — mais
                seulement quand le second champ a commencé : rougir un champ
                vide accuserait quelqu'un qui n'a encore rien fait. */}
            {confirmationUtile && !confirmationOk && (
              <p className="mt-2 font-mono text-[11px] text-quant-down/90">
                The two passwords don't match yet.
              </p>
            )}
          </div>
        )}

        {enCours ? (
          <div className="filet pt-5">
            <OrbitLoader
              size="sm"
              texte={
                mode === "connexion"
                  ? "signing you in…"
                  : mode === "inscription"
                    ? "creating your account…"
                    : "sending the link…"
              }
            />
          </div>
        ) : (
          <BoutonPrincipal enCours={false} libelleEnCours="" disabled={!valide}>
            {mode === "connexion"
              ? "Sign in →"
              : mode === "inscription"
                ? "Create my account →"
                : "Send the reset link →"}
          </BoutonPrincipal>
        )}
        <span aria-live="polite" className="sr-only">
          {enCours ? "Working" : (erreur ?? message ?? "")}
        </span>
      </form>

      {erreur && <MessageFormulaire genre="erreur">{erreur}</MessageFormulaire>}
      {message && <MessageFormulaire genre="info">{message}</MessageFormulaire>}

      <div className="mt-8 space-y-2.5">
        <button
          type="button"
          onClick={() =>
            changerDeMode(mode === "connexion" ? "inscription" : "connexion")
          }
          className="block min-h-11 text-left text-[13px] text-neutral-500 underline decoration-white/25 underline-offset-4 transition-colors hover:text-white"
        >
          {mode === "connexion"
            ? "No account yet? Create one"
            : "Already have an account? Sign in"}
        </button>
        {mode === "connexion" && (
          <button
            type="button"
            onClick={() => changerDeMode("oubli")}
            className="block min-h-11 text-left text-[13px] text-neutral-500 underline decoration-white/25 underline-offset-4 transition-colors hover:text-white"
          >
            Forgot your password?
          </button>
        )}
      </div>

      <p className="mt-10 text-[12px] leading-relaxed text-neutral-600">
        You can explore all of ORBIT — the research, the markets, the backtest
        and a portfolio — without an account. Signing in only adds saving.
      </p>
    </div>
  );
}
