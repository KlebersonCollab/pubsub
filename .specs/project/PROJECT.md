# Project Vision: Pub/Sub Messaging System

## North Star
Build a full-stack, interactive, production-inspired **Publish-Subscribe (Pub/Sub)** messaging broker and visual control plane using **Python + uv + FastAPI** on the backend and **Vue 3 + TypeScript** on the frontend.

## Core Capabilities
- **Topics & Fan-out**: Named topics (`pedido-criado`, etc.) that accept JSON/text/base64-binary payloads with metadata attributes and fan out independent logical message copies to every attached subscription.
- **Subscriptions (Pull & Push)**:
  - **Pull**: Active consumer polling (`max_messages`) with `ack_deadline_seconds` lease tracking.
  - **Push**: Automated HTTP POST delivery from the broker to subscriber webhook endpoints (including built-in demo/simulation endpoints).
- **ACK / NACK & Retry Lifecycle**: Explicit ACK removes the message from the subscription; NACK or expired `ack_deadline` returns the message to pending for retry (at-least-once delivery).
- **Dead-Letter Topic (DLQ)**: Automatic redirection to a configured `dead_letter_topic` once `delivery_attempts >= max_delivery_attempts`.
- **Ordering Keys**: Per-`ordering_key` sequential delivery guarantee (blocking head-of-line per key while allowing parallelism across distinct keys).
- **Idempotency Demonstration**: Tracking `message_id` / `idempotency_key` on subscribers to prevent duplicate side effects under at-least-once redelivery.
- **Interactive Control Plane**: Linear-inspired dark UI (`DESIGN.md`) to create topics/subscriptions, publish messages, pull/ACK/NACK, simulate push workers, inspect DLQs, and observe real-time broker state.
