# ORBIT — frontend

The Next.js application: the product UI, and the scroll-driven walkthrough of
the research.

```bash
npm ci
npm run dev        # http://localhost:3000
```

⚠️ Open `http://localhost:3000`, **not** `127.0.0.1`. Next blocks dev assets
cross-origin, the JS chunks never load, and the page sits on its loading
screen with no console error — the warning appears only in the dev server's
log.

The site never talks to the Python API directly. It calls `/backend/*` on its
own origin, and `next.config.ts` rewrites that to `${BACKEND_URL}/api/*`. Two
benefits: same origin in the browser, so no CORS preflight; and the backend
address is declared in exactly one place.

⚠️ `BACKEND_URL` and the two `NEXT_PUBLIC_SUPABASE_*` variables are **build**
variables. Next serialises the resolved config in standalone output and
substitutes `process.env.NEXT_PUBLIC_*` literally at compile time — setting
them at runtime changes nothing, and the failure is silent: the site renders
and only the data, or the whole account layer, is missing.

## Layout

```
src/
├── app/            App Router — 11 routes, plus robots.ts and sitemap.ts
├── components/
│   ├── produit/      the product screens (dashboard, markets, backtest, ai)
│   ├── recommandation/  the recommendation workshop — the one screen that
│   │                    outputs an amount in euros
│   ├── compte/       account: auth, MFA, preferences, history, deletion
│   ├── agents/       the live agent room, driven by the real progress journal
│   ├── assistant/    the assistant dock
│   ├── scroll/       the research walkthrough scenes
│   └── ui/           shared primitives
├── lib/            API client, types, formatting, identity, Supabase client
└── fonts/          the four woff2 files, versioned and pinned by a test
```

## Conventions

- **Comments are in French, everything a user reads is in English.** A Python
  test sweeps the sources and fails if a French string can reach a screen.
- **Numbers and dates go through `lib/utils.ts`.** It is the single place that
  decides the decimal separator and the date locale. `analyserMontant` refuses
  an ambiguous comma rather than guessing — on an English page, `5,000` means
  five thousand, and guessing wrong would compute an allocation for €5.
- **Nothing invents a value.** A missing measurement renders an em dash, never
  a zero: `0.0%` under "extreme loss" reads as "no risk".
- **Types are pinned against the Python that produces them.**
  `tests/test_contrat_web.py` confronts each TypeScript interface with its
  source. The failure mode it targets is silent: a key renamed on the Python
  side breaks no compilation — the field is `undefined` and the screen looks
  like it works.

## Checks

```bash
npx tsc --noEmit
npm run build
npm run lint
```

The production build must succeed **without the API running**: the pages
render their loading state on the server and fetch from the browser. If the
build ever starts requiring the backend, a piece of data has leaked into
server rendering — better to learn that here than at deploy time.
