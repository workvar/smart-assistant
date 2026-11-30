# Smart Assistant admin console

A React 18 + TypeScript single-page app, built with Vite and served by the server at `/admin/`. It talks to the server only through GraphQL at `/graphql` (HTTP for queries and mutations, `graphql-ws` WebSocket for subscriptions) and fetches sample audio from `/media/samples/{id}.wav`.

User guide: [Admin Console](https://github.com/workvar/smart-assistant/wiki/Admin-Console). Developer guide: [Admin UI Development](https://github.com/workvar/smart-assistant/wiki/Admin-UI-Development).

## Requirements

- Node.js 18 or newer and npm
- A running Smart Assistant server (for `npm run dev`)

## Scripts

```bash
npm install
npm run dev          # http://localhost:5173/admin/, proxies /graphql (incl. WebSocket) and /media to :8000
npm run build        # type-check, then build into dist/ (served by the server at /admin/)
npm test             # Vitest + Testing Library (jsdom)
npm run typecheck    # tsc -b only
```

Proxy to a server on another machine:

```bash
SMART_ASSISTANT_SERVER=http://192.168.1.20:8000 npm run dev
```

After `npm run build`, reload `http://<server>:8000/admin/`; no server restart is needed. If `dist/index.html` is missing the server answers `/admin` with "Admin UI not built" (HTTP 503).

## Pages

| Page (hash) | What it does |
|-------------|--------------|
| Live (`#live`) | State orb, mic level, pipeline stages and the event timeline per device; speaker test and conversation reset |
| Knowledge (`#knowledge`) | Upload documents, write and pin notes, enable or disable documents, inspect chunks, "Try a question" |
| Wake word (`#wake`) | Record samples on the device or in the browser, upload files, review grading, train, activate models |
| Settings (`#settings`) | Form generated from the server's settings schema, validated server side |

## Source layout

| Path | Contents |
|------|----------|
| `src/main.tsx`, `src/App.tsx` | Entry point, hash routing, status polling every 15 s |
| `src/api/client.ts` | `gql()` for JSON requests, `gqlUpload()` for the GraphQL multipart request spec |
| `src/api/subscriptions.ts` | One shared `graphql-ws` client with infinite retry |
| `src/api/operations.ts` | Every query, mutation and subscription string |
| `src/api/types.ts` | TypeScript types matching `docs/schema.graphql` |
| `src/hooks/` | `useQuery`, `useAction` (mutations with busy/error state), `useLive` (subscriptions) |
| `src/pages/` | One component per page |
| `src/components/` | Shared UI (`Rail`, `StateOrb`, `Timeline`, `Pipeline`, `SettingField`) plus `knowledge/` and `wake/` widgets |
| `src/lib/` | `describe.ts` (event to sentence), `recorder.ts` (browser mic), `wav.ts` (WAV encoding) |
| `src/styles/` | Design tokens and page styles (plain CSS) |
| `src/__tests__/` | Unit and component tests |

## Notes

- Browsers allow microphone recording only on `https://` or `localhost`. From another machine, record on the device, upload files, or put the server behind HTTPS.
- When you add or change a GraphQL field on the server, update `src/api/types.ts` and `src/api/operations.ts`, and regenerate `docs/schema.graphql` (see the [GraphQL API](https://github.com/workvar/smart-assistant/wiki/GraphQL-API) page).
