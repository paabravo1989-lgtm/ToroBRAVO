# TORO BRAVO — Architecture reference

The canonical system architecture and functional boundaries are documented in the repository-root [ARCHITECTURE.md](../ARCHITECTURE.md).

This folder is retained for supporting technical documents. The active 1.0.0 structure is:
- Next.js dashboard.
- FastAPI backend.
- Yahoo Finance/yfinance market adapter.
- Multi-market universe: US equities, ETFs, Mexican equities and crypto.
- Transparent multi-factor scoring with coverage and blockers.
- Local SQLite paper ledger.
- PostgreSQL/Supabase schema migration for the future authenticated version.

No real broker execution exists.
