# Ask the Store — frontend

Next.js 15 (App Router) UI for the NL-to-Query backend. It streams `POST /api/query`
(see `../docs/API.md`) and shows the route decision, generated queries, failed attempts
and their fixes, raw rows and the streamed answer.

```bash
npm install
npm run dev        # http://localhost:3000, expects the backend on http://localhost:8000
npm test           # SSE parser + reducer unit tests (node:test via tsx)
npm run lint
npm run build      # standalone output for Docker
```

`NEXT_PUBLIC_API_URL` sets the backend base URL (default `http://localhost:8000`). It is
inlined at build time; in Docker pass it as a build arg. The browser calls the backend
directly (no Next.js proxy, which could buffer the event stream).

Layout: `src/lib/` holds the typed API client and SSE parser (`api.ts`, `sse.ts`), the
pure event reducer (`queryReducer.ts`) and its hook (`useQueryStream.ts`);
`src/components/` holds the panels.
