# ADR 0001: Pub/Sub Monorepo Architecture, Persistence, and Delivery Engine

## Status
Accepted

## Date
2026-12-18

## Context
We need to build a complete Pub/Sub system using Python + `uv` + FastAPI (backend) and Vue 3 + TypeScript (frontend) supporting Topics, Subscriptions (Pull & Push), Fan-out, ACK/NACK with `ack_deadline`, At-least-once retry, Dead-Letter Topics (DLQ), `ordering_key` sequentiality, and Subscriber idempotency.

## Decision
1. **Monorepo Layout**:
   - `backend/`: Python 3.12+ managed with `uv`, FastAPI, Pydantic v2, `httpx` (for Push HTTP POST delivery), and `pytest` + `pytest-asyncio`.
   - `frontend/`: Vue 3 + TypeScript + Vite SPA styled strictly with `DESIGN.md` tokens (Linear dark theme: `#010102` canvas, `#0f1011` surface-1, `#5e6ad2` primary).
2. **Storage & Concurrency**:
   - Use SQLite (via Python's built-in `sqlite3` with WAL mode or `aiosqlite` / thread-safe repository) as the durable single-node broker store so Topics, Subscriptions, Messages, Delivery records, and Idempotency logs survive restarts and support atomic transactions.
   - Run an asyncio background loop inside FastAPI lifespan that:
     - Reclaims expired in-flight leases (`ack_deadline_at <= now`) and routes exhausted deliveries (`delivery_attempts >= max_delivery_attempts`) to `dead_letter_topic` (or marks them `dead_lettered` / `failed`).
     - Dispatches `push` subscription messages via `httpx.AsyncClient` HTTP POST to `push_endpoint`, automatically ACKing on 2xx or NACKing on non-2xx/timeout.
3. **Ordering Key Semantics**:
   - Within a subscription, if a message has an `ordering_key`, it is eligible for delivery only if no *earlier* undelivered/in-flight message with the same `(subscription_id, ordering_key)` is ahead of it. Different `ordering_key` values (or `null` keys) deliver concurrently.
4. **Idempotency & Demo Subscribers**:
   - Provide built-in `/api/demo-subscribers/{name}` endpoints (e.g. `estoque`, `notificacoes`, `faturamento`, `flaky-worker`) with a persistent `processed_event_ids` ledger so users can test Push delivery, simulated failures, retries, DLQ routing, and idempotency directly from the UI.

## Consequences
- Zero external broker dependencies (no Redis/RabbitMQ/Postgres required to run locally).
- Deterministic, fast test suite using temporary SQLite databases and ASGI `httpx.AsyncClient`.
- Real HTTP Push delivery and real Pull lease semantics in a self-contained local stack.
