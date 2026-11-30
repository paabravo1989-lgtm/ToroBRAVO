# Dashboard

Static HTML/CSS/JavaScript interface for the first public demo.

## Local preview

1. Start the backend using the instructions in the root README.
2. From this directory, run:

```bash
python -m http.server 3000
```

3. Open http://127.0.0.1:3000.

The source config points to the local backend at http://127.0.0.1:8000. The Render build script writes a generated config.js using the API URL provided by the Render Blueprint.

## Scope

This first dashboard displays the API's quantitative response. It does not contain AI explanations, persistence, backtesting, or paper trading yet.
