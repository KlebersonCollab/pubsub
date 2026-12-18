# Feature Specification: Pub/Sub Messaging System (`pubsub-core`)

## 1. User Stories
- **US-1**: As a **Publisher**, I want to publish an event (JSON/binary payload + metadata attributes + optional `ordering_key`) to a named **Topic** (e.g., `pedido-criado`) and immediately receive a `message_id` confirmation, without coupling to consumers.
- **US-2**: As a **System Architect**, I want **Fan-out** routing so that a single message published to a Topic creates independent logical deliveries for each attached **Subscription** (e.g., `estoque`, `notificacoes`, `faturamento`).
- **US-3**: As a **Pull Subscriber**, I want to actively pull up to `max_messages` from my Subscription, process them, and send **ACK** (removing the message) or **NACK** (returning it for retry), with automatic retry if `ack_deadline_seconds` expires.
- **US-4**: As a **Push Subscriber**, I want the broker to deliver messages via HTTP POST to my `push_endpoint`, ACKing on 2xx responses and retrying on failures.
- **US-5**: As a **Production Operator**, I want failing messages that exceed `max_delivery_attempts` to be automatically routed to a **Dead-Letter Topic (DLQ)** so poison messages do not block the subscription.
- **US-6**: As a **Consumer**, I want **Ordering Keys** (`ordering_key`) to guarantee sequential FIFO delivery per key, and **Idempotency** tracking on demo subscribers so duplicate at-least-once deliveries do not trigger duplicate side effects.

## 2. Business Rules & Invariants
- **BR-1 (Topic Uniqueness)**: Topic names must be unique, non-empty slugs (`^[a-zA-Z0-9._-]+$`).
- **BR-2 (Subscription Binding)**: A Subscription must bind to an existing Topic. If `delivery_type == "push"`, `push_endpoint` must be a valid HTTP(S) URL or local `/api/demo-subscribers/...` path.
- **BR-3 (Fan-out Isolation)**: ACKing or NACKing a delivery in Subscription A must never affect Subscription B's delivery of the same published message.
- **BR-4 (At-least-once & Ack Deadline)**: Pulling a message transitions it to `in_flight` with `ack_deadline_at = now + ack_deadline_seconds` and increments `delivery_attempts`. If `ack_deadline_at` expires without ACK, it transitions back to `pending`.
- **BR-5 (Dead-Letter Routing)**: When a delivery is NACKed or its `ack_deadline` expires and `delivery_attempts >= max_delivery_attempts`, if `dead_letter_topic` is configured on the Subscription, the message is republished to `dead_letter_topic` (with metadata `x-dead-letter-reason`, `x-original-subscription`, `x-original-message-id`) and the original delivery is marked `dead_lettered`. Otherwise it is marked `failed`.
- **BR-6 (Ordering Key Head-of-Line)**: Within a Subscription, a `pending` delivery with a non-null `ordering_key` cannot be delivered while an earlier delivery (lower `sequence_id`) with the same `(subscription_id, ordering_key)` is still `pending` or `in_flight`.
- **BR-7 (Subscriber Idempotency)**: Demo subscribers record `message_id` in an idempotency ledger; receiving the same `message_id` again returns 200 OK with `duplicate_ignored: true` and does not execute side effects twice.

## 3. Acceptance Criteria (BDD)

### Happy Path
- **AC-1 (Topic & Fan-out Publish)**:
  - **Given** a Topic `pedido-criado` with 3 Subscriptions (`estoque`, `notificacoes`, `faturamento`)
  - **When** a Publisher sends `POST /api/topics/pedido-criado/publish` with JSON payload and attributes
  - **Then** the broker returns `201` with `message_id` and creates 3 independent `pending` deliveries (1 per Subscription).
- **AC-2 (Pull & ACK)**:
  - **Given** a Pull Subscription `estoque` with 1 `pending` delivery
  - **When** a Subscriber calls `POST /api/subscriptions/estoque/pull` with `max_messages: 5` and then `POST /api/subscriptions/estoque/ack` with the returned `ack_id`
  - **Then** the delivery is marked `acked` and subsequent pulls return `0` messages, while `notificacoes` still has its `pending` delivery.
- **AC-3 (Push Delivery)**:
  - **Given** a Push Subscription targeting `/api/demo-subscribers/notificacoes`
  - **When** a message is published to its Topic and the push dispatcher runs
  - **Then** the broker sends an HTTP POST with `{message, subscription}` and marks the delivery `acked` upon `2xx` response.

### Resilience & Production Guarantees
- **AC-4 (NACK & Ack Deadline Retry)**:
  - **Given** a Pull Subscription with `ack_deadline_seconds: 1` and `max_delivery_attempts: 3`
  - **When** a Subscriber pulls a message and either sends `NACK` or lets 1s elapse without `ACK`
  - **Then** the reaper/NACK returns the delivery to `pending`, allowing a subsequent pull to redeliver it (`delivery_attempts == 2`).
- **AC-5 (Dead-Letter Topic Forwarding)**:
  - **Given** a Subscription with `max_delivery_attempts: 2` and `dead_letter_topic: "pedido-dlq"`
  - **When** a message fails delivery twice (2 NACKs or 2 expired deadlines)
  - **Then** the original delivery becomes `dead_lettered` and a copy of the message is published to `pedido-dlq` with original metadata attributes.
- **AC-6 (Ordering Key Sequentiality)**:
  - **Given** messages `M1` and `M2` published with `ordering_key: "order-42"`, and `M3` published with `ordering_key: "order-99"`
  - **When** a Subscriber pulls with `max_messages: 10`
  - **Then** only `M1` (for `order-42`) and `M3` (for `order-99`) are delivered; `M2` is held until `M1` is `acked`.
- **AC-7 (Idempotent Subscriber)**:
  - **Given** a Demo Subscriber `/api/demo-subscribers/faturamento` that already processed `message_id: "msg-1"`
  - **When** `"msg-1"` is delivered a second time (at-least-once redelivery)
  - **Then** the subscriber returns `200` with `duplicate_ignored: true` and side-effect count remains `1`.

### Input & Validation
- **AC-8 (Validation Errors)**:
  - **Given** a non-existent topic or an invalid subscription configuration (`push` without `push_endpoint`, or `dead_letter_topic` equal to the source topic)
  - **When** a client calls `POST /api/topics/{name}/publish` or `POST /api/subscriptions`
  - **Then** the API returns `404` or `422` with a clear structured error message.
- **AC-9 (Topic & Subscription Edit/Delete)**:
  - **Given** an existing Topic and Subscription
  - **When** a client calls `PATCH /api/topics/{name}`, `PATCH /api/subscriptions/{name}`, `DELETE /api/subscriptions/{name}`, or `DELETE /api/topics/{name}`
  - **Then** the Topic description and Subscription settings (`delivery_type`, `push_endpoint`, `ack_deadline_seconds`, `max_delivery_attempts`, `dead_letter_topic`) are updated (with `422`/`404` validation) or deleted (`204`), and the UI exposes Edit and Delete controls for both.
- **AC-10 (Exponential Backoff & Jitter)**:
  - **Given** a Subscription with `retry_backoff_seconds > 0`
  - **When** a delivery is NACKed (and `delivery_attempts < max_delivery_attempts`)
  - **Then** `next_retry_at` is set in the future using exponential backoff and the delivery is not pulled until `next_retry_at <= now`.
- **AC-11 (Attribute Filtering)**:
  - **Given** a Subscription with `filter_attributes: {"origin": "checkout"}`
  - **When** messages are published with `{"origin": "checkout"}` and `{"origin": "mobile"}`
  - **Then** only the message matching all `filter_attributes` creates a delivery for that Subscription.
- **AC-12 (Push Security & HMAC Signature)**:
  - **Given** a Push Subscription with `signing_secret` or blocked SSRF metadata URL (`http://169.254.169.254/...`)
  - **When** creating the subscription or dispatching a Push delivery
  - **Then** blocked SSRF endpoints are rejected with `422`, and valid Push deliveries include `X-PubSub-Signature: sha256=<hex>`.
- **AC-13 (Dual DB & SSE Stream)**:
  - **Given** `DATABASE_URL` configured for SQLite (`sqlite:///...`) or PostgreSQL (`postgresql://...`) and an active `/api/events/stream` SSE client
  - **When** broker mutations occur (publish, ack, nack, dlq)
  - **Then** the repository adapts SQL dialects cleanly and the SSE stream emits real-time update events.

## 4. Sensor Thresholds
- **Backend Tests**: `uv run pytest` — 100% pass rate, 0 skipped assertions.
- **Frontend Typecheck & Build**: `npm run build` (includes `vue-tsc --noEmit` + `vite build`) — 0 errors.
- **Spec Drift**: `node .agents/scripts/check-spec-drift.js --working-tree` — 0 undeclared files.
