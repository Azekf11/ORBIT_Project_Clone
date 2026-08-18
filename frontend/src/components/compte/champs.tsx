"use client";

/**
 * Les primitives des formulaires de compte — écrites UNE fois.
 *
 * Connexion, inscription, oubli et réinitialisation composent les mêmes
 * champs : un champ dupliqué par écran, c'est quatre copies du même CSS qui
 * divergent au premier ajustement. La grammaire reste celle du site — pas de
 * boîte, un trait sous le champ, le focus en accent — pour qu'un formulaire
 * de compte ne ressemble pas à un gabarit rapporté.
 *
 * ⚠️ **Aucun mot de passe ne transite ni ne se stocke ici.** Ces composants
 * tiennent un état de SAISIE ; le hachage, le stockage et la session sont à
 * GoTrue, et à personne d'autre. Notre base applicative n'a pas de colonne
 * mot de passe, et ce fichier n'est pas l'endroit où ça changerait.
 */

import { useId, useState, type ReactNode } from "react";

import { cn } from "@/lib/utils";

export function ChampTexte({
  libelle,
  ...props
}: { libelle: string } & React.InputHTMLAttributes<HTMLInputElement>) {
  const id = useId();
  return (
    <div>
      <label
        htmlFor={id}
        className="font-mono text-[10.5px] uppercase tracking-[0.16em] text-neutral-600"
      >
        {libelle}
      </label>
      <input
        id={id}
        {...props}
        className="mt-1.5 w-full border-b border-white/15 bg-transparent pb-2 text-[15px] text-white outline-none transition-colors placeholder:text-neutral-700 focus:border-quant-cyan"
      />
    </div>
  );
}

/**
 * Le champ mot de passe, avec l'œil.
 *
 * ⚠️ La bascule est un bouton NOMMÉ (`aria-pressed` + libellé), jamais une
 * icône muette : au lecteur d'écran, une icône sans nom est un bouton dont on
 * ignore ce qu'il révèle — précisément ce qu'on ne veut pas d'un champ de
 * mot de passe. `type="button"` pour ne jamais soumettre le formulaire.
 */
export function ChampMotDePasse({
  libelle,
  ...props
}: { libelle: string } & React.InputHTMLAttributes<HTMLInputElement>) {
  const id = useId();
  const [visible, setVisible] = useState(false);
  return (
    <div>
      <div className="flex items-baseline justify-between">
        <label
          htmlFor={id}
          className="font-mono text-[10.5px] uppercase tracking-[0.16em] text-neutral-600"
        >
          {libelle}
        </label>
        {/* La ZONE cliquable fait 44 px (plancher tactile), le libellé garde
            sa taille : remplissage + marges négatives, le même geste que la
            cible du sommaire du récit. Mesuré à 15 px avant correction. */}
        <button
          type="button"
          onClick={() => setVisible((v) => !v)}
          aria-pressed={visible}
          className="-my-3 -mr-2 min-h-11 px-2 py-3 font-mono text-[10px] uppercase tracking-[0.14em] text-neutral-600 transition-colors hover:text-neutral-300 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
        >
          {visible ? "hide" : "show"}
        </button>
      </div>
      <input
        id={id}
        {...props}
        type={visible ? "text" : "password"}
        className="mt-1.5 w-full border-b border-white/15 bg-transparent pb-2 text-[15px] text-white outline-none transition-colors placeholder:text-neutral-700 focus:border-quant-cyan"
      />
    </div>
  );
}

/**
 * La force d'un mot de passe — INFORMATIVE, jamais bloquante.
 *
 * ⚠️ La règle qui compte (longueur minimale) appartient à GoTrue : cette
 * jauge n'invente pas une politique locale qui divergerait de celle du
 * serveur. Elle mesure ce qui rend un mot de passe coûteux à deviner —
 * la longueur d'abord, la variété ensuite — et le DIT au lieu de noter.
 */
export function forceDuMotDePasse(mdp: string): {
  niveau: 0 | 1 | 2 | 3 | 4;
  libelle: string;
} {
  if (!mdp) return { niveau: 0, libelle: "" };
  let score = 0;
  if (mdp.length >= 6) score += 1;
  if (mdp.length >= 10) score += 1;
  const classes = [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((r) =>
    r.test(mdp),
  ).length;
  if (classes >= 2) score += 1;
  if (classes >= 3 && mdp.length >= 12) score += 1;
  const libelles = ["too short", "weak", "okay", "good", "strong"] as const;
  return { niveau: score as 0 | 1 | 2 | 3 | 4, libelle: libelles[score] };
}

export function ForceMotDePasse({ mdp }: { mdp: string }) {
  const { niveau, libelle } = forceDuMotDePasse(mdp);
  if (!mdp) return null;
  return (
    <div className="mt-2 flex items-center gap-3">
      <div className="flex h-[3px] flex-1 gap-1" aria-hidden="true">
        {[1, 2, 3, 4].map((seuil) => (
          <span
            key={seuil}
            className={cn(
              "flex-1 rounded-full transition-colors",
              niveau >= seuil
                ? niveau <= 1
                  ? "bg-quant-down/70"
                  : niveau === 2
                    ? "bg-white/40"
                    : "bg-quant-up/70"
                : "bg-white/10",
            )}
          />
        ))}
      </div>
      <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-neutral-500">
        {libelle}
      </span>
    </div>
  );
}

/** L'erreur et l'information partagent une grammaire, pas une couleur :
 *  le rouge reste réservé à ce qui a échoué. */
export function MessageFormulaire({
  genre,
  children,
}: {
  genre: "erreur" | "info";
  children: ReactNode;
}) {
  return (
    <p
      className={cn(
        "mt-4 text-[13px] leading-relaxed",
        genre === "erreur"
          ? "font-mono text-[12px] text-quant-down/90"
          : "text-neutral-300",
      )}
    >
      {children}
    </p>
  );
}

export function BoutonPrincipal({
  enCours,
  libelleEnCours,
  disabled,
  children,
}: {
  enCours: boolean;
  libelleEnCours: string;
  disabled: boolean;
  children: ReactNode;
}) {
  return (
    <button
      type="submit"
      disabled={disabled || enCours}
      className="filet min-h-11 w-full pt-5 text-left font-mono text-[11px] uppercase tracking-[0.16em] text-quant-cyan transition-opacity hover:opacity-70 disabled:opacity-40"
    >
      {enCours ? libelleEnCours : children}
    </button>
  );
}

/** Distingue « le service est injoignable » de « la demande est refusée ».
 *
 * GoTrue rend un `AuthRetryableFetchError` (statut 0) quand la requête n'a pas
 * abouti — CSP, réseau coupé, service en panne. Un refus, lui, arrive avec un
 * vrai statut HTTP.
 *
 * ⚠️ Vit ICI parce que DEUX écrans en dépendent. `authentification.tsx`
 * l'avait et s'en servait ; `reinitialisation.tsx` ne l'avait pas, et rendait
 * donc toute panne réseau comme « ce lien a expiré » — sur un lien
 * parfaitement valide, ce qui envoie en redemander un autre qui échouera
 * pareil. La distinction ne vaut que si elle est faite partout où elle
 * s'applique.
 */
export function estPanneReseau(e: { status?: number; name?: string }): boolean {
  return !e.status || e.status === 0 || e.name === "AuthRetryableFetchError";
}
