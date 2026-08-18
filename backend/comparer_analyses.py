"""Compare un JSON d'analyse à sa version versionnée, et CHIFFRE l'écart.

## Pourquoi `cmp` ne suffit pas

Le projet vérifie ses analyses hors ligne en les relançant et en comparant
octet à octet (`cmp`). C'est le bon contrôle **sur une même machine** : il
répond oui ou non, sans ambiguïté.

Sur un AUTRE environnement, il ne dit plus rien d'utile. Deux versions de
numpy peuvent différer au dernier bit d'un flottant, et `cmp` répond alors
« différent » exactement comme si le rendement publié avait bougé de trois
points. La question qui compte — *de combien ?* — reste sans réponse, et
c'est celle qui décide si un chiffre du rapport tient.

Ce module y répond : il compare feuille par feuille et rapporte l'écart
absolu et relatif maximal, en NOMMANT le champ fautif.

## Deux pièges qu'il évite

**L'horodatage.** Chaque rapport porte `genere_le`. Il change à chaque
exécution, donc `git status` annonce toujours le fichier comme modifié —
même sur un rejeu parfaitement identique. Le contrôle « le fichier n'apparaît
pas dans git status » est donc FAUX, et il a été proposé une fois dans ce
projet avant d'être corrigé ici. `genere_le` est ignoré.

**Les booléens.** En Python, `isinstance(True, int)` vaut `True`. Traiter un
booléen comme un nombre ferait passer un `depasse_le_seuil` inversé — de
`false` à `true` — pour un écart de 1,0 noyé dans les décimales, alors que
c'est un renversement de verdict. Ils sont comparés à l'identique.

Usage :
    python3 -m backend.comparer_analyses ablation_agents.json
    python3 -m backend.comparer_analyses robustness_analysis.json HEAD~3

Aucun réseau, aucun appel de modèle : deux fichiers JSON et `git show`.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from typing import Any, Dict, Iterator, Tuple

#: Champs dont la différence ne signifie RIEN sur l'exactitude d'un calcul.
#: Volontairement court : chaque ajout ici est un champ qu'on cesse de
#: surveiller, donc une porte ouverte à une divergence silencieuse.
CHAMPS_IGNORES = frozenset({"genere_le"})


def feuilles(objet: Any, chemin: str = "") -> Iterator[Tuple[str, Any]]:
    """Aplatit un JSON en couples (chemin, valeur terminale)."""
    if isinstance(objet, dict):
        for cle, valeur in objet.items():
            if cle in CHAMPS_IGNORES:
                continue
            yield from feuilles(valeur, f"{chemin}.{cle}")
    elif isinstance(objet, list):
        for i, valeur in enumerate(objet):
            yield from feuilles(valeur, f"{chemin}[{i}]")
    else:
        yield chemin, objet


def _est_nombre(valeur: Any) -> bool:
    """Un booléen n'est PAS un nombre ici — voir le docstring du module."""
    return isinstance(valeur, (int, float)) and not isinstance(valeur, bool)


def comparer(ancien: Any, nouveau: Any) -> Dict[str, Any]:
    """L'écart entre deux rapports, chiffré et localisé."""
    a, b = dict(feuilles(ancien)), dict(feuilles(nouveau))
    manquants = sorted(set(a) ^ set(b))
    if manquants:
        return {"structure_differente": manquants[:10],
                "n_valeurs": len(a), "identique": False}

    pire_absolu, pire_relatif, ou = 0.0, 0.0, None
    divergences_non_numeriques = []
    for cle, avant in a.items():
        apres = b[cle]
        if not _est_nombre(avant) or not _est_nombre(apres):
            if avant != apres:
                divergences_non_numeriques.append(
                    {"champ": cle, "avant": avant, "apres": apres})
            continue
        ecart = abs(float(avant) - float(apres))
        if ecart > pire_absolu:
            pire_absolu, ou = ecart, cle
        denominateur = max(abs(float(avant)), abs(float(apres)), 1e-12)
        pire_relatif = max(pire_relatif, ecart / denominateur)

    return {
        "n_valeurs": len(a),
        "ecart_absolu_max": pire_absolu,
        "ecart_relatif_max": pire_relatif,
        "champ_le_plus_ecarte": ou,
        "divergences_non_numeriques": divergences_non_numeriques,
        "identique": pire_absolu == 0.0 and not divergences_non_numeriques,
    }


def version_versionnee(fichier: str, reference: str = "HEAD") -> Any:
    """Le contenu du fichier tel que git le connaît à `reference`."""
    resultat = subprocess.run(
        ["git", "show", f"{reference}:{fichier}"],
        capture_output=True, text=True, check=False,
    )
    if resultat.returncode != 0:
        raise FileNotFoundError(
            f"`git show {reference}:{fichier}` a échoué — le fichier est-il "
            f"versionné à cette référence ?\n{resultat.stderr.strip()}")
    return json.loads(resultat.stdout)


def afficher(fichier: str, reference: str, rapport: Dict[str, Any]) -> None:
    print("=" * 78)
    print(f"COMPARAISON — {fichier}  contre  {reference}")
    print("=" * 78)
    if "structure_differente" in rapport:
        print("  STRUCTURE DIFFÉRENTE — des champs apparaissent ou disparaissent :")
        for champ in rapport["structure_differente"]:
            print(f"    {champ}")
        print("=" * 78)
        return

    print(f"  Valeurs comparées : {rapport['n_valeurs']} "
          f"(hors {', '.join(sorted(CHAMPS_IGNORES))})")
    print(f"  Écart absolu max  : {rapport['ecart_absolu_max']:.3e}"
          f"   sur {rapport['champ_le_plus_ecarte']}")
    print(f"  Écart relatif max : {rapport['ecart_relatif_max']:.3e}")
    for divergence in rapport["divergences_non_numeriques"]:
        print(f"  ⚠ champ non numérique changé : {divergence['champ']} : "
              f"{divergence['avant']!r} -> {divergence['apres']!r}")

    print("-" * 78)
    if rapport["identique"]:
        print("  IDENTIQUE hors horodatage — le rejeu reproduit la version versionnée.")
    elif rapport["divergences_non_numeriques"]:
        print("  ⚠ UN VERDICT A CHANGÉ (champ non numérique) : ce n'est pas du "
              "bruit numérique.")
    elif rapport["ecart_relatif_max"] < 1e-9:
        print("  Écart au niveau du BRUIT FLOTTANT (< 1e-9 en relatif).")
        print("  Aucun chiffre publié n'est affecté à la précision où il est cité.")
    else:
        print("  ⚠ ÉCART SUPÉRIEUR AU BRUIT FLOTTANT. Lire le champ nommé "
              "ci-dessus avant de citer quoi que ce soit.")
    print("=" * 78)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Compare un JSON d'analyse à sa version versionnée.")
    parser.add_argument("fichier", help="Chemin relatif à la racine du dépôt.")
    parser.add_argument("reference", nargs="?", default="HEAD",
                        help="Référence git à comparer (défaut : HEAD).")
    args = parser.parse_args()

    try:
        ancien = version_versionnee(args.fichier, args.reference)
    except FileNotFoundError as exc:
        print(f"\nERREUR : {exc}\n", file=sys.stderr)
        raise SystemExit(1) from None
    with open(args.fichier, encoding="utf-8") as f:
        nouveau = json.load(f)

    rapport = comparer(ancien, nouveau)
    afficher(args.fichier, args.reference, rapport)
    raise SystemExit(0 if rapport["identique"]
                     or rapport["ecart_relatif_max"] < 1e-9 else 2)


if __name__ == "__main__":
    main()
