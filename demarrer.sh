#!/usr/bin/env bash
#
# Lance la démo complète — API Python + site Next.js — en une commande.
#
# ## Pourquoi ce script existe
#
# Faire tourner la démo demandait de connaître six choses : quel interpréteur
# Python, quel dossier, que `frontend/node_modules` n'est pas versionné, que Next 16
# exige Node 20, que le site parle à l'API par un port fixe, et qu'il faut
# ouvrir `localhost` et jamais `127.0.0.1`. Chacune de ces six choses a déjà
# coûté une session de débogage, et aucune ne se devine depuis le message
# d'erreur qu'elle produit :
#
#   « next: not found »       → les dépendances du site ne sont pas installées
#   « dateutil manquant »     → mauvais interpréteur, pas dépendance oubliée
#   « Address already in use » → un vieux serveur tient le port avec du code périmé
#   page bloquée sur « chargement » → ouvert sur 127.0.0.1 au lieu de localhost
#
# Le script vérifie tout ça DANS L'ORDRE et s'arrête au premier point bloquant
# avec la commande exacte qui le répare. Il ne devine rien : chaque contrôle
# lit l'état réel de la machine.
#
# ## Usage
#
#   ./demarrer.sh              lance tout, et rend la main sur Ctrl-C
#   ./demarrer.sh --verifier   contrôle l'environnement et s'arrête là
#
set -uo pipefail

# Ancré au FICHIER, jamais au terminal. Un script lancé par chemin absolu
# depuis un autre dossier cherchait ses fichiers à côté du terminal et
# annonçait qu'ils n'existaient pas — c'est un piège déjà payé dans ce projet.
RACINE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$RACINE" || exit 1

PORT_API=8787
NODE_MINIMUM=20

rouge()  { printf '\033[31m%s\033[0m\n' "$*"; }
vert()   { printf '\033[32m%s\033[0m\n' "$*"; }
gris()   { printf '\033[90m%s\033[0m\n' "$*"; }
titre()  { printf '\n\033[1m%s\033[0m\n' "$*"; }

echec() {
  rouge ""
  rouge "✗ $1"
  shift
  for ligne in "$@"; do printf '  %s\n' "$ligne"; done
  rouge ""
  exit 1
}

VERIFIER_SEULEMENT=0
[ "${1:-}" = "--verifier" ] && VERIFIER_SEULEMENT=1

# ───────────────────────────── 1. Python ─────────────────────────────
titre "1 · Python"

# Le venv du projet, activé s'il existe et n'est pas déjà actif. C'est LE cas
# observé : les dépendances vivent dans .venv, la commande part avec le Python
# système, et pandas se plaint de `dateutil` — un message qui envoie chercher
# au mauvais endroit.
if [ -d "$RACINE/.venv" ] && [ -z "${VIRTUAL_ENV:-}" ]; then
  # shellcheck disable=SC1091
  source "$RACINE/.venv/bin/activate"
  gris "  environnement virtuel activé : $RACINE/.venv"
fi

command -v python3 >/dev/null 2>&1 || echec "python3 introuvable" \
  "sudo apt install python3 python3-venv"

# `preflight` porte déjà le diagnostic complet, y compris la traduction des
# noms pip qui diffèrent du nom de module. Le réécrire ici produirait deux
# vérités sur le même sujet.
DIAG="$(cd "$RACINE" && python3 -c '
import sys
from backend import preflight
message = preflight.diagnostic(preflight.MODULES_API)
if message:
    print(message)
    sys.exit(1)
' 2>&1)"
if [ -n "$DIAG" ]; then
  printf '%s\n' "$DIAG"
  exit 1
fi
vert "  ✓ $(python3 --version) — dépendances de l'API présentes"
gris "    (dont fastapi et uvicorn : sans eux, python3 -m backend.api échoue"
gris "     à l'import, donc AVANT son propre diagnostic)"

# ────────────────────────────── 2. Node ──────────────────────────────
titre "2 · Node"

command -v node >/dev/null 2>&1 || echec "node introuvable" \
  "Next 16 exige Node $NODE_MINIMUM ou plus :" \
  "" \
  "    curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -" \
  "    sudo apt install -y nodejs"

NODE_MAJEUR="$(node -p 'process.versions.node.split(".")[0]')"
if [ "$NODE_MAJEUR" -lt "$NODE_MINIMUM" ]; then
  echec "Node $(node -v) est trop ancien — Next 16 exige Node $NODE_MINIMUM+" \
    "Le symptôme est trompeur : le build échoue sur une syntaxe, pas sur" \
    "un message de version. Mettre à jour :" \
    "" \
    "    curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -" \
    "    sudo apt install -y nodejs"
fi
vert "  ✓ node $(node -v)"

# ──────────────────── 3. Dépendances du site ────────────────────
titre "3 · Dépendances du site"

# `frontend/node_modules` n'est pas versionné : il est TOUJOURS absent d'un clone
# frais, et l'erreur qu'on obtient alors — « next: not found » — ne le dit pas.
if [ ! -x "$RACINE/frontend/node_modules/.bin/next" ]; then
  gris "  frontend/node_modules absent — installation (2 à 3 minutes, ~400 paquets)"
  gris "  Aucun appel de modèle : ça n'entame pas le quota Groq."
  npm ci --prefix "$RACINE/frontend" || echec "npm ci a échoué" \
    "Vérifier la connexion, puis relancer ./demarrer.sh"
fi
vert "  ✓ next installé"

# ──────────────────── 4. L'habillage, optionnel ────────────────────
titre "4 · Les trois plans de l'ouverture"

PLANS_DIR="$RACINE/frontend/public/assets/3d"
TROUVES=0
for n in 1 2 3; do
  CHEMIN=""
  for ext in webp avif jpg jpeg png; do
    [ -f "$PLANS_DIR/plan-$n.$ext" ] && { CHEMIN="plan-$n.$ext"; break; }
  done
  if [ -n "$CHEMIN" ]; then
    TROUVES=$((TROUVES + 1))
    gris "  ✓ $CHEMIN"
  else
    gris "  · plan-$n manquant"
  fi
done

if [ "$TROUVES" -eq 3 ]; then
  vert "  ✓ la scène « Ouverture » sera affichée"
else
  # Volontairement NON bloquant : le récit est complet sans ces images, et
  # refuser de démarrer pour de l'habillage serait absurde.
  gris "  $TROUVES/3 — la scène « Ouverture » ne s'affichera pas, le reste du"
  gris "  récit est inchangé. Mode d'emploi : frontend/public/assets/3d/README.md"
fi

if [ "$VERIFIER_SEULEMENT" -eq 1 ]; then
  titre "Environnement prêt."
  gris "Lancer sans --verifier pour démarrer les deux serveurs."
  exit 0
fi

# ────────────────────────── 5. Les serveurs ──────────────────────────
titre "5 · Démarrage"

JOURNAUX="$RACINE/.demarrage"
mkdir -p "$JOURNAUX"

nettoyer() {
  printf '\n'
  gris "Arrêt…"
  [ -n "${PID_API:-}" ] && kill "$PID_API" 2>/dev/null
  [ -n "${PID_WEB:-}" ] && kill "$PID_WEB" 2>/dev/null
  wait 2>/dev/null
  exit 0
}
trap nettoyer INT TERM

# Lancé en MODULE : `python3 backend/api.py` mettrait backend/ sur
  # le chemin d'import au lieu de la racine, et `import backend.x`
  # échouerait sur un « No module named 'backend' » incompréhensible.
  (cd "$RACINE" && python3 -m backend.api) > "$JOURNAUX/api.log" 2>&1 &
PID_API=$!

# On attend une RÉPONSE, pas un délai fixe. `/api/power` est servie depuis un
# fichier, donc instantanée — surtout ne pas sonder `/api/today`, qui appelle
# Binance et Kraken : un serveur parfaitement sain y dépasserait le délai et
# serait déclaré mort.
for _ in $(seq 1 40); do
  if curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$PORT_API/api/power"; then
    break
  fi
  kill -0 "$PID_API" 2>/dev/null || {
    rouge ""
    rouge "✗ L'API s'est arrêtée. Son diagnostic :"
    rouge ""
    cat "$JOURNAUX/api.log"
    exit 1
  }
  sleep 0.5
done
vert "  ✓ API sur http://127.0.0.1:$PORT_API"

npm run dev --prefix "$RACINE/frontend" > "$JOURNAUX/frontend.log" 2>&1 &
PID_WEB=$!

URL=""
for _ in $(seq 1 80); do
  # Next choisit un autre port si 3000 est pris. Lire l'URL qu'il ANNONCE
  # évite d'envoyer l'utilisateur sur une page qui n'existe pas.
  URL="$(grep -oE 'http://localhost:[0-9]+' "$JOURNAUX/frontend.log" 2>/dev/null | head -1)"
  [ -n "$URL" ] && break
  kill -0 "$PID_WEB" 2>/dev/null || {
    rouge ""
    rouge "✗ Le site s'est arrêté. Son diagnostic :"
    rouge ""
    tail -30 "$JOURNAUX/frontend.log"
    exit 1
  }
  sleep 0.5
done
[ -n "$URL" ] || URL="http://localhost:3000"

titre "C'est prêt."
printf '  Site      \033[1m%s\033[0m\n' "$URL"
printf '  API       http://127.0.0.1:%s\n' "$PORT_API"
printf '  Doc API   http://127.0.0.1:%s/docs\n' "$PORT_API"
gris "  Journaux  .demarrage/api.log  .demarrage/frontend.log"
gris ""
gris "  Ouvrir l'adresse ci-dessus TELLE QUELLE. Sur 127.0.0.1, Next bloque"
gris "  ses ressources de développement en cross-origin : la page rend son"
gris "  HTML puis reste sur son écran de chargement, sans aucune erreur."
gris ""
gris "  Ctrl-C pour tout arrêter."

wait
