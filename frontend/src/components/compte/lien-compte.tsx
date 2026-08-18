"use client";

/**
 * L'entrée vers l'espace personnel, dans la barre.
 *
 * ⚠️ **Rien ne s'affiche pendant que la session se restaure.** Montrer
 * « Sign in » puis basculer sur « Account » un instant plus tard fait
 * clignoter la barre à chaque rechargement, et laisse croire une seconde
 * qu'on a été déconnecté. Un espace vide est moins bavard qu'une erreur.
 *
 * Et si les comptes ne sont pas configurés sur ce déploiement, ce lien
 * n'existe pas du tout : une porte qui ne mène nulle part est pire que pas
 * de porte.
 */

import Link from "next/link";

import { comptesDisponibles } from "@/lib/supabase";
import { useSession } from "./session";

export function LienCompte() {
  const { session } = useSession();

  if (!comptesDisponibles || session.etat === "chargement") return null;

  const connecte = session.etat === "connecte";
  return (
    <Link
      href="/account"
      className="hidden font-mono text-[11px] uppercase tracking-[0.18em] text-neutral-500 transition-colors hover:text-white focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60 sm:block"
    >
      {connecte ? "Account" : "Sign in"}
    </Link>
  );
}
