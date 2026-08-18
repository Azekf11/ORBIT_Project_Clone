import type { Metadata } from "next";
import { VueBacktest } from "@/components/produit/vue-backtest";
import { PRODUIT } from "@/lib/identite";

export const metadata: Metadata = {
  title: `Backtest · ${PRODUIT.nom}`,
  description:
    "The frozen 31-period campaign: nine strategies on the same historical path, net and gross of fees, with the measured limits of what that sample can show.",
};

export default function PageBacktest() {
  return <VueBacktest />;
}
