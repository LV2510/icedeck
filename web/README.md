# IceDeck web app

The iPad side of IceDeck: React + TypeScript, built with Vite into static files that the agent serves.
It talks to the agent as described in [docs/PROTOCOL.md](../docs/PROTOCOL.md). The look comes from
[docs/design/monolith-v2.html](../docs/design/monolith-v2.html).

## Scripts

| Command | What it does |
|---|---|
| `npm run dev` | Dev server. `/api` and `/ws` are proxied to the agent at `http://127.0.0.1:8765`; set `ICEDECK_AGENT` for another address. |
| `npm run build` | Type-checks and writes `dist/`. |
| `npm run preview` | Serves `dist/` with the same proxy. |
| `npm run typecheck` / `npm test` | TypeScript / vitest. |
| `npm run icons` | Redraws `public/icons/*.png`. |

TypeScript stays on 6.x: the native 7.x compiler does not start from very long Windows paths.

## Structure

- `src/protocol/`: message types, parsing of everything that arrives, launcher validation, pairing errors.
- `src/client/`: the `Client` interface with two implementations, `agent.ts` (network) and `demo.ts` (simulator).
- `src/state/`: `deck.ts` holds the pure dashboard state, `controller.ts` connects client, stores and user actions.
- `src/ui/`: the screens. `src/styles.css` holds all styles.

Components select single values from the stores, so a stats message only updates a few text nodes and SVG paths.

Volume, mute and play/pause show the new value at once (a "guess" in `deck.ts`). It is kept until the agent confirms
it; if the action fails or no confirmation comes within 700 ms of its result, the agent's value is shown again.

## Demo mode

Open the page with `?demo`: no pairing, no network, simulated data. It starts with the mockup's values. To see the
pairing screen, use Settings > Forget this PC. There any code pairs, except `000000`, which is wrong; five wrong codes lock it.

## Stage scaling

The UI is laid out on a fixed 1080 x 810 px stage, the viewport of an iPad 7th generation in landscape. `Stage` in
`App.tsx` scales it with one CSS transform and centres it, so every other screen shows the same layout. Height changes
while a text field has focus are ignored, because they come from the on-screen keyboard.

## Notes for iOS

- A home-screen app has its own storage. Pair from the home-screen icon, not from the Safari tab.
- The page is served over plain HTTP, so there is no service worker and `crypto.randomUUID` is missing.
