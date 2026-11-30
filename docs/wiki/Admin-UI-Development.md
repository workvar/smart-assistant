# Admin UI Development

The admin console (`server/admin-ui/`) is a React 18 + TypeScript app built with Vite 5. It has no router library, no state library and no CSS framework: four pages, a small GraphQL client and plain CSS. The production build is served by the server at `/admin/`.

## Run it

```bash
cd server/admin-ui
npm install
npm run dev                  # http://localhost:5173/admin/
```

The dev server proxies `/graphql` (including the subscription WebSocket) and `/media` to `http://localhost:8000`. Point it elsewhere with `SMART_ASSISTANT_SERVER=http://192.168.1.20:8000 npm run dev`.

| Script | Does |
|--------|------|
| `npm run dev` | Vite dev server with hot reload |
| `npm run build` | `tsc -b` then `vite build` into `dist/` (base path `/admin/`) |
| `npm test` | Vitest in jsdom with Testing Library |
| `npm run typecheck` | `tsc -b` only |

After building, reload the console in the browser; the server serves `dist/` directly and needs no restart.

## How it is put together

```
src/
  main.tsx, App.tsx      entry, hash routing (#live #knowledge #wake #settings), status poll every 15 s
  api/
    client.ts            gql(query, vars) and gqlUpload(query, vars, fileVar, files)
    subscriptions.ts     one shared graphql-ws client, retries forever
    operations.ts        every operation string (Q_*, M_*, S_*)
    types.ts             TypeScript shapes of the GraphQL types
  hooks/
    useQuery.ts          load + reload + error for a query
    useAction.ts         wrap a mutation: busy flag and readable error
    useLive.ts           useTelemetry() and useEvents() over subscriptions
  pages/                 LivePage, KnowledgePage, WakePage, SettingsPage
  components/            Rail, StateOrb, Timeline, Pipeline, SettingField, knowledge/*, wake/*
  lib/
    describe.ts          turns an event into a human sentence for the timeline
    recorder.ts          browser microphone capture
    wav.ts               16-bit WAV encoding for browser recordings
  styles/                tokens.css (colours, spacing), app.css, live.css, wake.css
  __tests__/             client, components, describe, wav
```

### Data flow

- Queries and mutations: `gql()` posts JSON to `/graphql` and throws `GraphQLError` with the server's message, which `useAction` shows next to the control.
- Uploads: `gqlUpload()` builds the multipart body (`operations`, `map`, files).
- Live data: `useTelemetry()` subscribes to `telemetry(intervalMs)` for the state orb and meters; `useEvents()` loads `events(limit)` then appends from the `events` subscription.
- Settings: the page renders whatever `settings { values schema }` returns, so new server settings appear with no UI change.

## Common changes

**Show a new event in the timeline.** Add a case to `src/lib/describe.ts` and a test in `__tests__/describe.test.ts`.

**Use a new GraphQL field.** Add it on the server first (see [Development Guide](Development-Guide#adding-a-graphql-operation)), then to the selection set in `operations.ts` and the type in `types.ts`. Run `npm run typecheck`.

**Add a page.** Add the id to `PAGES` in `App.tsx` and the `Page` type in `components/Rail.tsx`, create `pages/NewPage.tsx`, and add a rail entry.

**Change colours or spacing.** Edit `styles/tokens.css`; the other stylesheets use its variables.

## Gotchas

- Browser microphone recording works only on `https://` or `localhost`. Use the server machine, record on the device, or use HTTPS (see [Deployment and Operations](Deployment-and-Operations#https)).
- `dist/` and `node_modules/` are gitignored. A fresh clone shows "Admin UI not built" until `npm run build` (the server setup scripts do it).
- `tsconfig.tsbuildinfo` is a build cache; it is safe to delete.
