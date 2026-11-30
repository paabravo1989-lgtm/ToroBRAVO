# Frontend — Next.js dashboard

The original TORO BRAVO 1.0.0 dashboard is built with Next.js 16, React 19 and TypeScript.

## Local development

Requirements: Node.js 20.9 or newer.

From this directory:

```bash
npm install
```

Create `.env.local`:

```dotenv
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000
```

Start the development server:

```bash
npm run dev
```

Open http://localhost:3000.

## Production static export

The project uses `output: "export"` in `next.config.ts`. The build command produces the static site in `out/`, which is published by Render Static Site.

Render supplies `NEXT_PUBLIC_API_URL` at build time, referencing the deployed FastAPI service. This variable is public and must contain only the API base URL, never credentials.

## Dashboard modules

- Opportunity Scanner: market filter and horizon selector.
- Ranking table: score, coverage, classification and decision.
- Paper Trading: local simulated orders.
- Position summary: quantities, average costs and order count.

The paper-trading write controls are disabled in the public deployment until authenticated per-user accounts and durable storage are connected. They remain available for local development.
