"use client";

/**
 * Ce que l'utilisateur a SOUS LES YEUX — déclaré par la page, lu par le chat.
 *
 * ⚠️ **Pourquoi ce détour plutôt qu'une lecture en base.** L'assistant vit
 * dans un panneau flottant monté par le layout ; il ne sait rien de la page
 * qu'il recouvre. Sans ce canal, il n'aurait que deux options, toutes deux
 * fausses : ne rien savoir du portefeuille, ou aller relire la dernière
 * version SAUVEGARDÉE. La seconde est la plus trompeuse — la question
 * « pourquoi cette allocation ? » porte presque toujours sur une
 * recommandation qu'on vient de calculer et que personne n'a enregistrée, et
 * l'assistant répondrait sur un autre portefeuille sans que rien ne le dise.
 *
 * Une page qui n'affiche aucun portefeuille ne déclare rien : l'assistant
 * répond alors sur le produit, ce qui est un usage légitime à part entière.
 */

import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import type { PortefeuilleAffiche } from "@/lib/assistant";

type Contexte = {
  portefeuille: PortefeuilleAffiche | null;
  declarer: (valeur: PortefeuilleAffiche | null) => void;
};

const ContextePortefeuille = createContext<Contexte>({
  portefeuille: null,
  declarer: () => {},
});

export function FournisseurPortefeuilleAffiche({ children }: { children: ReactNode }) {
  const [portefeuille, declarer] = useState<PortefeuilleAffiche | null>(null);
  const valeur = useMemo<Contexte>(
    () => ({ portefeuille, declarer }),
    [portefeuille],
  );
  return (
    <ContextePortefeuille.Provider value={valeur}>
      {children}
    </ContextePortefeuille.Provider>
  );
}

export function usePortefeuilleAffiche(): PortefeuilleAffiche | null {
  return useContext(ContextePortefeuille).portefeuille;
}

/**
 * À appeler depuis la page qui AFFICHE un portefeuille.
 *
 * ⚠️ La dépendance est la SÉRIALISATION, pas l'objet. Un appelant qui
 * construit son objet à chaque rendu — le cas normal — relancerait l'effet
 * en boucle si la dépendance était la référence : `setState` dans un effet
 * qui se redéclenche à chaque rendu est une boucle de rendu, pas une
 * synchronisation. Cinq actifs se sérialisent en quelques dizaines d'octets.
 *
 * Le démontage remet à `null` : sans ça, quitter `/portfolio` laisserait
 * l'assistant parler d'un portefeuille qui n'est plus à l'écran.
 */
export function useDeclarerPortefeuilleAffiche(
  valeur: PortefeuilleAffiche | null,
): void {
  const { declarer } = useContext(ContextePortefeuille);
  const empreinte = valeur ? JSON.stringify(valeur) : null;
  useEffect(() => {
    declarer(empreinte ? (JSON.parse(empreinte) as PortefeuilleAffiche) : null);
    return () => declarer(null);
  }, [empreinte, declarer]);
}
