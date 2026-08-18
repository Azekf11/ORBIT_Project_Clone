import type { Metadata } from "next";

import { Reinitialisation } from "@/components/compte/reinitialisation";
import { PRODUIT } from "@/lib/identite";

export const metadata: Metadata = {
  title: `Reset password · ${PRODUIT.nom}`,
  description: "Choose a new password from the link we emailed you.",
  // Une page qui ne se visite que depuis un courriel n'a rien à faire dans
  // un index de recherche.
  robots: { index: false },
};

export default function PageReinitialisation() {
  return (
    <main className="mx-auto w-full max-w-[900px] px-6 pb-32 pt-28">
      <Reinitialisation />
    </main>
  );
}
