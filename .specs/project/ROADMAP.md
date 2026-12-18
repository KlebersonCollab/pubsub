# Project Roadmap

## Milestones

### M1: Core Pub/Sub Broker, Control Plane & Security (`pubsub-core`) — Completed
- [x] Backend project setup with `uv`, FastAPI, Pydantic v2, dual SQLite/PostgreSQL (`DATABASE_URL`), and `pytest` (19 tests)
- [x] Topic management (CRUD, publish JSON/text/binary with attributes & `ordering_key`, fan-out)
- [x] Subscription management (CRUD, Pull & Push modes, `ack_deadline_seconds`, `max_delivery_attempts`, `retry_backoff_seconds`, `filter_attributes`, `dead_letter_topic`, `signing_secret`)
- [x] Pull, ACK, NACK, ack-deadline expiration reaper, exponential backoff with jitter, and DLQ routing + Replay/Discard + Audit Events
- [x] Push delivery worker with HTTP POST, anti-SSRF validation, HMAC-SHA256 signing, and built-in idempotent demo subscribers
- [x] SSE real-time stream (`GET /api/events/stream`)
- [x] Security & RBAC: default admin bootstrap, API Key (`PUBSUB_API_KEY`), OAuth2 Client Credentials (`client_id`/`client_secret`), Users (`username`/`password`), and per-topic/per-subscription scopes
- [x] Frontend Vue 3 + TypeScript + Vite SPA following `DESIGN.md` (Atvos Energy Light & Dark), full-screen Login gate, visual RBAC builder, live code snippets, and compact modal inspection

### M2: Production Scale & Testing — Planned
- [ ] Live PostgreSQL integration test suite (CI service container) and `SELECT ... FOR UPDATE SKIP LOCKED` lease contention optimization
- [ ] Frontend component & E2E tests (Vitest + Playwright)
- [ ] Persistent `PUBSUB_TOKEN_SECRET` validation warning in production & refresh token rotation
- [ ] Dead-letter batch export (JSON/CSV) and metrics endpoint (`/metrics` Prometheus)
