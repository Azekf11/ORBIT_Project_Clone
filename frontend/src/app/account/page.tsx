import type { Metadata } from "next";

import { VueCompte } from "@/components/compte/vue-compte";
import { PRODUIT } from "@/lib/identite";

export const metadata: Metadata = {
  title: `My account · ${PRODUIT.nom}`,
  description:
    "Your investment preferences and every portfolio you saved, with the rules that produced each one.",
};

export default function PageCompte() {
  return (
    <main className="mx-auto w-full max-w-[900px] px-6 pb-32 pt-28">
      <VueCompte />
    </main>
  );
}
