# Project State & Context

## 🏁 Session Status
- **Current Task**: Completed full-stack Pub/Sub broker, RBAC auth (Users + M2M Clients + API Key), SSE, dual-DB support, and Atvos Energy Light/Dark UI.
- **Progress**: 100% (M1 complete; 19/19 backend tests passing, `ruff check` clean, `vue-tsc` + `vite build` clean, `verify-sdd-integrity.js` passing)
- **Next Steps**:
  1. Start backend: `cd backend && uv run uvicorn app.main:app --reload`
  2. Start frontend: `cd frontend && npm run dev`
  3. Login at `http://localhost:5173` with default credentials (`admin` / `admin123`)

## 💡 Decisions Log
- **2026-12-18 - Architecture**: Monorepo with `backend/` (Python + uv + FastAPI + SQLite/PostgreSQL) and `frontend/` (Vue 3 + TypeScript + Vite) — see `ADRs/0001-pubsub-architecture.md`.
- **2026-12-18 - Design System**: Adopted Atvos Energy Light & Dark tokens in `DESIGN.md`.
- **2026-12-18 - Auth & RBAC**: Enabled default `admin` user bootstrap (`PUBSUB_ADMIN_USER`/`PUBSUB_ADMIN_PASSWORD`), PBKDF2-HMAC-SHA256 credential hashing, HMAC-SHA256 Bearer tokens, and granular per-topic/per-subscription scopes.

## 🚧 Active Blockers
- None

## ❄️ Deferred Ideas / Icebox
- Distributed multi-node Raft consensus (out of scope for single-broker local implementation).

## ⚠️ Known Technical Debts
- PostgreSQL SQL dialect translation (`translate_sql_for_postgres`) is unit-tested, while live PostgreSQL container integration tests are not yet executed in CI.
- Frontend has `vue-tsc` typechecking and production build verification, but no automated Vitest/Playwright suite yet.
- `run-sdd-review.js` requires an initial git commit (`HEAD`) and root `package.json` to run `check-spec-drift.js` and `npm test` from repo root.
