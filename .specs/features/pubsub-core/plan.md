# Feature Plan: Pub/Sub Messaging System (`pubsub-core`)

## 1. Problem Statement & Intent
Build an asynchronous **Publish-Subscribe (Pub/Sub)** messaging system with a **Python + uv + FastAPI** broker backend and a **Vue 3 + TypeScript** interactive control plane frontend. The system must faithfully model and execute the 4 core Pub/Sub components (**Publisher**, **Topic**, **Subscription**, **Subscriber**), **Fan-out** routing, **Pull** and **Push** delivery modes, **ACK/NACK** with `ack_deadline` expiration & retry (**at-least-once**), **Dead-Letter Topics (DLQ)**, **Ordering Keys** (`ordering_key`), and **Subscriber Idempotency**.

## 2. Scope & Boundaries
### In Scope
- **Backend (`backend/`)**:
  - `uv`-managed Python project with FastAPI, Pydantic v2, `httpx`, SQLite persistence, and `pytest`.
  - Topic CRUD & Publish endpoint (`payload` JSON/text/binary-base64, `attributes`, optional `ordering_key`).
  - Fan-out delivery creation across all Subscriptions attached to a Topic.
  - Subscription CRUD (`pull` or `push` delivery mode, `push_endpoint`, `ack_deadline_seconds`, `max_delivery_attempts`, `dead_letter_topic`).
  - Pull endpoint (`max_messages`) returning leased deliveries with `ack_id`, respecting `ordering_key` FIFO head-of-line per key.
  - ACK and NACK endpoints, plus background Ack-Deadline reaper and Push delivery worker.
  - Automatic Dead-Letter Topic (DLQ) forwarding when `delivery_attempts >= max_delivery_attempts`.
  - Built-in idempotent Demo Subscribers (`/api/demo-subscribers/{name}`) with failure simulation and idempotency ledger.
  - Real-time state/metrics summary endpoint for the frontend control plane.
- **Frontend (`frontend/`)**:
  - Vue 3 + TypeScript + Vite SPA styled strictly with `DESIGN.md` Linear dark tokens (`#010102` canvas, `#0f1011` surface-1, `#5e6ad2` primary accent, `#23252a` hairlines).
  - Interactive Topology & Metrics overview (Topics -> Subscriptions -> Subscribers/DLQ).
  - Topic Manager & Publisher console (publish JSON/binary + attributes + `ordering_key`, quick-seed preset like `pedido-criado` -> `estoque`, `notificacoes`, `faturamento` + DLQ).
  - Subscription Inspector with Pull Worker simulator (Pull batch, ACK, NACK, simulate slow/duplicate processing) and Push Worker monitor.
  - Dead-Letter Queue (DLQ) & Idempotency Log viewer.

### Out of Scope
- Multi-node distributed consensus or external cloud GCP/AWS credentials.
- User authentication / RBAC.

## 3. High-Level Strategy
1. **TDD Backend Core**: Define SQLite schema and Pydantic contracts, write `pytest` integration & unit tests covering all BDD acceptance criteria, then implement the FastAPI router, broker service, background reaper/push worker, and demo idempotent subscribers.
2. **Typed Vue 3 Frontend**: Scaffold Vite + Vue 3 + TypeScript, implement typed API client and modular components following `DESIGN.md`, and verify with `vue-tsc --noEmit` + `vite build`.
