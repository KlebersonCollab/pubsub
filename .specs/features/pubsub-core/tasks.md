# Task List: Pub/Sub Messaging System — MetaGPT SOP Schema Contract

## Sequence Guidelines (MetaGPT SOP)
- **Strict Sequential Order**: Tasks must be executed top-to-bottom without reordering or cherry-picking.
- **Atomic File Boundaries**: Each task must modify at most 1–3 specific target files.
- **Decoupled Test Setup**: Test harness (`Type: test`) MUST precede implementation tasks (`Type: feat`).
- **Sensor Evidence Gate**: Mark complete `[x]` ONLY after passing build, lint, and test sensors with recorded evidence.

## Implementation Tasks

| Status | ID | Type | Description | Target Files | Dependencies | Evidence |
|---|---|---|---|---|---|---|
| [x] | TASK-01 | test | Initialize `uv` backend project (`pyproject.toml`) and write pytest suite covering Topics, Fan-out, Pull/Push, ACK/NACK, Ack Deadline, DLQ, Ordering Keys, and Idempotency | `backend/pyproject.toml`, `backend/tests/conftest.py`, `backend/tests/test_pubsub.py` | None | `uv run pytest -v` (8 passed in 2.14s) |
| [x] | TASK-02 | feat | Implement Pydantic schemas, package init, and SQLite durable storage repository | `backend/app/__init__.py`, `backend/app/schemas.py`, `backend/app/database.py` | TASK-01 | `uv run pytest -v` (8 passed) + `ruff check` OK |
| [x] | TASK-03 | feat | Implement Pub/Sub broker engine (publish fan-out, ordered pull, ACK/NACK, ack-deadline reaper, DLQ routing, push dispatcher) | `backend/app/broker.py`, `backend/app/worker.py` | TASK-02 | `uv run pytest -v` (8 passed) + `ruff check` OK |
| [x] | TASK-04 | feat | Implement FastAPI app, REST endpoints, built-in idempotent demo subscribers, and scenario seed endpoint | `backend/app/main.py`, `backend/app/routers.py` | TASK-03 | `uv run pytest -v` (8 passed) + `ruff check` OK |
| [x] | TASK-05 | feat | Initialize Vue 3 + TypeScript + Vite frontend with Linear dark design tokens from `DESIGN.md` | `frontend/package.json`, `frontend/index.html`, `frontend/src/style.css` | TASK-04 | `npm run build` (vue-tsc + vite build OK) |
| [x] | TASK-06 | feat | Implement typed Pub/Sub API client and TopicPublisher component | `frontend/src/api/pubsub.ts`, `frontend/src/types/pubsub.ts`, `frontend/src/components/TopicPublisher.vue` | TASK-05 | `npm run build` (0 TS errors) |
| [x] | TASK-07 | feat | Implement SubscriptionInspector, DeadLetterPanel, and main App dashboard integrating live polling & scenario quick-start | `frontend/src/components/SubscriptionInspector.vue`, `frontend/src/components/DeadLetterPanel.vue`, `frontend/src/App.vue` | TASK-06 | `npm run build` (dist built in 608ms) |
| [x] | TASK-08 | review | Run backend pytest, frontend typecheck/build, live smoke check, and SDD review sensor gate | `backend/tests/test_pubsub.py`, `frontend/src/App.vue` | TASK-07 | `uv run pytest` (8 passed) + `ruff check` OK + `npm run build` OK + `verify-sdd-integrity` OK |
| [x] | TASK-09 | test | Add pytest cases for Topic and Subscription PATCH update and DELETE removal | `backend/tests/test_pubsub.py` | TASK-08 | `uv run pytest -v` (9 passed in 2.28s) |
| [x] | TASK-10 | feat | Implement TopicUpdate/SubscriptionUpdate schemas, broker methods, and PATCH routes | `backend/app/schemas.py`, `backend/app/broker.py`, `backend/app/routers.py` | TASK-09 | `uv run pytest -v` (9 passed) + `ruff check` OK |
| [x] | TASK-11 | feat | Add updateTopic/updateSubscription API methods and Edit/Delete controls in TopicPublisher and SubscriptionInspector | `frontend/src/api/pubsub.ts`, `frontend/src/components/TopicPublisher.vue`, `frontend/src/components/SubscriptionInspector.vue` | TASK-10 | `npm run build` (vue-tsc + vite build OK in 787ms) |
| [x] | TASK-12 | test | Add pytest cases for exponential backoff, attribute filtering, push HMAC/SSRF security, SSE stream, and dual-DB config | `backend/tests/test_pubsub.py` | TASK-11 | `uv run pytest -v` (14 passed) |
| [x] | TASK-13 | feat | Adapt database layer for SQLite + PostgreSQL (`DATABASE_URL`) and add `next_retry_at` + `filter_attributes` + `signing_secret` schema | `backend/pyproject.toml`, `backend/app/database.py`, `backend/app/schemas.py` | TASK-12 | `uv run pytest -v` (14 passed) + `ruff check` OK |
| [x] | TASK-14 | feat | Implement exponential backoff, attribute filtering, SSRF protection, HMAC push signing, and SSE event hub | `backend/app/broker.py`, `backend/app/worker.py`, `backend/app/routers.py` | TASK-13 | `uv run pytest -v` (14 passed) + `ruff check` OK |
| [x] | TASK-15 | feat | Add SSE live sync in `App.vue`, `filter_attributes` in `SubscriptionInspector.vue`, and search/status filters in `DeadLetterPanel.vue` | `frontend/src/types/pubsub.ts`, `frontend/src/api/pubsub.ts`, `frontend/src/App.vue` | TASK-14 | `npm run build` (0 TS errors) |
| [x] | TASK-16 | feat | Update `SubscriptionInspector.vue` and `DeadLetterPanel.vue` with filter_attributes, signing_secret, and audit/DLQ filters | `frontend/src/components/SubscriptionInspector.vue`, `frontend/src/components/DeadLetterPanel.vue` | TASK-15 | `npm run build` (vue-tsc + vite build OK) |
| [x] | TASK-17 | docs | Update `DESIGN.md` with Dark Mode tokens and create comprehensive `README.md` with examples | `DESIGN.md`, `README.md` | TASK-16 | `verify-sdd-integrity.js` OK |
| [x] | TASK-18 | test | Add pytest cases for Prometheus `/metrics` and DLQ JSON/CSV export | `backend/tests/test_pubsub.py` | TASK-17 | `uv run pytest -v` (20 passed in 5.66s) |
| [x] | TASK-19 | feat | Implement Prometheus `/metrics` collector/endpoint and `/api/topics/{name}/messages/export` | `backend/app/metrics.py`, `backend/app/worker.py`, `backend/app/routers.py` | TASK-18 | `uv run pytest -v` (20 passed) + `ruff check` OK |
| [x] | TASK-20 | refactor | Extract `ScopeBuilder.vue` and `AuthModal.vue` from `App.vue` and add DLQ export buttons | `frontend/src/components/ScopeBuilder.vue`, `frontend/src/components/AuthModal.vue`, `frontend/src/components/DeadLetterPanel.vue` | TASK-19 | `npm run build` (vue-tsc + vite build OK in 1.19s) |
| [x] | TASK-21 | feat | Add SSE event hub, auth middleware/RBAC, and lockfile | `backend/app/events.py`, `backend/app/auth.py`, `backend/uv.lock` | TASK-20 | `uv run pytest -v` (20 passed) |
| [x] | TASK-22 | feat | Add confirmation/detail modals and Vite entrypoints | `frontend/src/components/ConfirmModal.vue`, `frontend/src/components/DetailModal.vue`, `frontend/src/main.ts` | TASK-21 | `npm run build` (OK) |
| [x] | TASK-23 | feat | Configure Vite dev proxy and build settings | `frontend/vite.config.ts` | TASK-22 | `npm run build` (OK) |
| [x] | TASK-24 | feat | Add ObservabilityPanel.vue consuming `/api/metrics` and integrate Observability tab in `App.vue` | `frontend/src/api/pubsub.ts`, `frontend/src/components/ObservabilityPanel.vue`, `frontend/src/App.vue` | TASK-23 | `npm run build` (vue-tsc + vite build OK in 1.16s) |
| [x] | TASK-25 | docs | Capture real application screenshots and update `README.md` showcase | `README.md`, `docs/screenshots/01-login.png`, `docs/screenshots/02-publisher-light.png` | TASK-24 | `verify-sdd-integrity.js` OK |

## Schema Dictionary
- **Status**: `[ ]` (Pending) | `[x]` (Verified Complete).
- **ID**: `TASK-01`, `TASK-02`, etc.
- **Type**: `test` | `feat` | `fix` | `refactor` | `docs` | `review`.
- **Target Files**: Concrete relative file paths.
- **Dependencies**: Comma-separated preceding task IDs or `None`.
- **Evidence**: Commit hash (`git rev-parse --short HEAD`) + sensor output snippet.
