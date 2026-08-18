#!/usr/bin/env bash
# Applique les migrations à un Postgres jetable et PROUVE l'isolation.
#
# Pourquoi un conteneur local plutôt que le projet Supabase : les politiques
# RLS sont du PostgreSQL pur, et `auth.uid()` lit `request.jwt.claims` —
# exactement le mécanisme de Supabase. On peut donc prouver l'isolation sans
# projet cloud, sans clé, et sans toucher à des données réelles. Les mêmes
# fichiers s'appliquent ensuite au projet Supabase sans une ligne de
# différence (`supabase db push`).
#
#   ./supabase/verifier.sh            # migrations + 13 contrôles d'isolation
#   ./supabase/verifier.sh --mutations # …et casse chaque défense pour vérifier
#                                      #  que la preuve rougit
set -euo pipefail

CONTENEUR="orbit-pg-verif"
ICI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
pg() { docker exec -i "$CONTENEUR" psql -U postgres -d orbit "$@"; }

nettoyer() { docker rm -f "$CONTENEUR" >/dev/null 2>&1 || true; }
# ⚠️ En `trap` : un script interrompu laisserait un conteneur et un port
# occupés — le piège de la restauration, déjà payé côté mutations Python.
trap nettoyer EXIT

nettoyer
docker run -d --name "$CONTENEUR" -e POSTGRES_PASSWORD=orbit -e POSTGRES_DB=orbit \
  postgres:16-alpine >/dev/null
for _ in $(seq 1 30); do
  docker exec "$CONTENEUR" pg_isready -U postgres >/dev/null 2>&1 && break
  sleep 1
done

echo "── migrations ──"
for f in "$ICI"/migrations/*.sql; do
  pg -v ON_ERROR_STOP=1 -q -f /dev/stdin < "$f" >/dev/null
  echo "  ✓ $(basename "$f")"
done

# Rejouées une seconde fois : une migration non idempotente casse tout
# redéploiement, et c'est le genre de défaut qu'on découvre en production.
for f in "$ICI"/migrations/*.sql; do
  pg -v ON_ERROR_STOP=1 -q -f /dev/stdin < "$f" >/dev/null 2>&1
done
echo "  ✓ rejouées sans erreur (idempotentes)"

echo "── isolation ──"
sortie=$(pg -f /dev/stdin < "$ICI/tests/isolation.sql" 2>&1)
echo "$sortie" | grep -E "OK|ÉCHEC" | sed 's/^ */  /'
if echo "$sortie" | grep -q "ÉCHEC"; then
  echo "L'ISOLATION EST ROMPUE."
  exit 1
fi
verts=$(echo "$sortie" | grep -c "OK")

if [[ "${1:-}" == "--mutations" ]]; then
  echo "── mutations : chaque défense cassée doit faire ROUGIR la preuve ──"
  restaurer() {
    for f in "$ICI"/migrations/*.sql; do
      pg -v ON_ERROR_STOP=1 -q -f /dev/stdin < "$f" >/dev/null 2>&1
    done
  }
  essayer() {  # $1 = libellé, $2 = SQL de mutation
    # ⚠️ La mutation est appliquée avec son code de sortie VÉRIFIÉ : une
    # première version masquait stderr, et six mutations jamais appliquées
    # ont été rapportées comme « survivantes » — un verdict rassurant tiré
    # d'une mesure qui n'avait pas eu lieu. On échoue bruyamment plutôt.
    if ! pg -q -c "$2" >/dev/null 2>&1; then
      echo "  ✗ $1 → LA MUTATION N'A PAS PU ÊTRE APPLIQUÉE"
      restaurer
      return
    fi
    # La sortie est capturée PUIS jugée : un tube vers `grep` masque le code
    # de sortie de psql et rend le verdict dépendant de la plomberie.
    local sortie
    sortie=$(pg -f /dev/stdin < "$ICI/tests/isolation.sql" 2>&1 || true)
    if printf '%s' "$sortie" | grep -q 'ÉCHEC'; then
      echo "  ✓ $1 → ROUGE (attrapée)"
    else
      echo "  ⚠ $1 → SURVIT"
    fi
    restaurer
  }

  essayer "lecture ouverte à tous" \
    "DROP POLICY portfolios_lecture ON public.portfolios;
     CREATE POLICY portfolios_lecture ON public.portfolios FOR SELECT USING (true);"
  essayer "RLS coupée sur les versions" \
    "ALTER TABLE public.portfolio_versions DISABLE ROW LEVEL SECURITY;"
  essayer "le déclencheur fait confiance au client" \
    "CREATE OR REPLACE FUNCTION public.version_herite_du_proprietaire()
     RETURNS trigger LANGUAGE plpgsql AS \$B\$ BEGIN RETURN NEW; END \$B\$;"
  essayer "FORCE ROW LEVEL SECURITY retiré" \
    "ALTER TABLE public.portfolios NO FORCE ROW LEVEL SECURITY;"
  essayer "append-only supprimé" \
    "DROP TRIGGER versions_jamais_reecrites ON public.portfolio_versions;"
  # ⚠️ Les DEUX couches à la fois : retirer l'EXISTS seul ne produit aucune
  # brèche (le déclencheur corrige `user_id`), ce qui ferait croire à une
  # défense inutile. Cassées ensemble, la brèche est réelle — c'est ce qui
  # justifie de garder les deux.
  essayer "EXISTS retiré ET déclencheur neutralisé" \
    "DROP POLICY versions_creation ON public.portfolio_versions;
     CREATE POLICY versions_creation ON public.portfolio_versions
       FOR INSERT WITH CHECK (user_id = auth.uid());
     CREATE OR REPLACE FUNCTION public.version_herite_du_proprietaire()
     RETURNS trigger LANGUAGE plpgsql AS \$B\$ BEGIN RETURN NEW; END \$B\$;"

  echo -n "  après restauration : "
  pg -f /dev/stdin < "$ICI/tests/isolation.sql" 2>&1 | grep -q "ÉCHEC" \
    && { echo "ROUGE !!"; exit 1; } || echo "vert"
fi

echo
echo "$verts contrôles d'isolation verts."
