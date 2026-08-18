import type { Metadata } from "next";
import { AmbientBackground } from "@/components/ambient-background";
import { AtelierRecommandation } from "@/components/recommandation/atelier-recommandation";
import { PRODUIT } from "@/lib/identite";

/**
 * La page du builder — l'action primaire du produit, en pleine page.
 *
 * L'atelier existait déjà, complet (validation, anti-rebond, abandon des
 * requêtes croisées, euros exacts, garde-fou visible, limites chiffrées) —
 * mais il vivait à vingt écrans de molette au fond du récit. Cette page ne
 * fait QUE le sortir de là : le composant est le même que sur `/research`,
 * au caractère près, parce que deux ateliers divergeraient à la première
 * retouche.
 */
export const metadata: Metadata = {
  title: `Build a portfolio · ${PRODUIT.nom}`,
  description:
    "Enter a capital amount and a risk profile; get a dated euro allocation with its risk report and guard-rail log. No order is ever executed.",
};

export default function PagePortfolio() {
  return (
    <>
      <AmbientBackground />
      <main className="relative pt-10">
        <AtelierRecommandation />
      </main>
    </>
  );
}
