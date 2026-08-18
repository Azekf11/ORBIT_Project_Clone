# Le site Next.js en scrollytelling.
#
# ============================================================================
# Le piège de ce fichier, et il ne se voit pas
# ============================================================================
#
# `next.config.ts` lit `process.env.BACKEND_URL` au chargement du module. En
# sortie `standalone`, Next **sérialise la configuration résolue au moment du
# build** (`.next/required-server-files.json`) : la destination de la
# réécriture `/backend/*` est donc FIGÉE dans l'image, et poser `BACKEND_URL`
# à l'exécution n'y change plus rien.
#
# Le symptôme serait particulièrement pénible : le site s'affiche, le récit
# défile, et seules les données manquent — chaque appel `/backend/*` partant
# vers `127.0.0.1:8787`, c'est-à-dire vers le conteneur du site lui-même, où
# personne n'écoute. On chercherait la panne du côté de l'API, qui va bien.
#
# D'où `ARG BACKEND_URL`, posé AVANT `npm run build`. `docker-compose.yml`
# passe `http://api:8787`, le nom du service sur le réseau interne.
#
# Construire seul :
#     docker build -t portefeuille-web --build-arg BACKEND_URL=http://api:8787 frontend/

# ── 1. Dépendances ───────────────────────────────────────────────────────────
FROM node:22-alpine AS deps
WORKDIR /app
# `npm ci` et non `npm install` : il installe EXACTEMENT le lockfile et échoue
# si `package.json` et `package-lock.json` divergent. C'est la seule façon de
# savoir que l'image obtient les mêmes versions que la CI.
COPY package.json package-lock.json ./
RUN npm ci

# ── 2. Build ─────────────────────────────────────────────────────────────────
FROM node:22-alpine AS builder
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY . .

ARG BACKEND_URL=http://api:8787
ENV BACKEND_URL=$BACKEND_URL

# ⚠️ Les deux variables du compte suivent la MÊME règle, et pour une raison
# différente de celle de `BACKEND_URL` : Next remplace littéralement tout
# `process.env.NEXT_PUBLIC_*` par sa valeur au moment de la compilation. Les
# poser à l'exécution ne change donc rien — le paquet JavaScript porte déjà la
# chaîne vide, et le site masque connexion, portefeuilles enregistrés,
# préférences et assistant SANS un mot d'erreur. C'est le mode de panne le
# plus coûteux de ce projet : tout marche, sauf la moitié qu'on cherchait.
#
# Elles sont PUBLIQUES par conception — elles partent dans le navigateur, et
# c'est RLS qui protège les données. La clé de SERVICE, elle, n'entre jamais
# ici : elle contourne RLS et n'a rien à faire dans une image du site.
ARG NEXT_PUBLIC_SUPABASE_URL=
ARG NEXT_PUBLIC_SUPABASE_ANON_KEY=
ENV NEXT_PUBLIC_SUPABASE_URL=$NEXT_PUBLIC_SUPABASE_URL
ENV NEXT_PUBLIC_SUPABASE_ANON_KEY=$NEXT_PUBLIC_SUPABASE_ANON_KEY

ENV NEXT_TELEMETRY_DISABLED=1

RUN npm run build

# ── 3. Exécution ─────────────────────────────────────────────────────────────
# La sortie `standalone` embarque le serveur et les seuls modules réellement
# atteints : ~150 Mo au lieu des 567 Mo de `node_modules`. Sans elle, l'image
# transporterait tout l'outillage de build pour servir des pages statiques.
FROM node:22-alpine AS runner
WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    HOSTNAME=0.0.0.0

RUN addgroup -g 1001 -S nodejs && adduser -S nextjs -u 1001

COPY --from=builder /app/public ./public
COPY --from=builder --chown=nextjs:nodejs /app/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /app/.next/static ./.next/static

USER nextjs
EXPOSE 3000

# `HOSTNAME=0.0.0.0` : le serveur autonome de Next écoute sur `localhost` par
# défaut, donc sur la boucle du conteneur, et le port publié ne répondrait
# jamais. Même piège que `API_HOST` côté Python, même correction.
CMD ["node", "server.js"]
