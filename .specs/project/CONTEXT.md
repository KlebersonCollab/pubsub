# Project Context & Domain Glossary

## Domain Terms
- **SDD (Spec Driven Development)**: Software development lifecycle where executable and audited specifications precede code implementation.
- **Feature Cascade**: The top-down hierarchy: Feature (Epic/Capability) -> Plan / User Stories (Intent) -> Spec / Acceptance Criteria (BDD) -> Tasks (Atomic execution).
- **Spec Drift**: Divergence between actual repository code modifications and declared feature tasks.
- **Sensor Gate**: Automated command-line checks (linter, unit tests, build, drift detection) that must pass before task completion or commit approval.
- **Memory Graph**: JSONL-based persistent associative memory tracking entities, relations, and observations across sessions.
- **Canonical Governance**: Unified standards defined via `AGENTS.md`, `DESIGN.md`, and `.agents/`, serving as the framework's single source of truth across all tools.
- **Publisher**: Application or service that generates an event and publishes a message (payload + attributes + optional `ordering_key`) to a Topic without coupling to Subscribers.
- **Topic**: Named messaging channel that receives published messages and fans out independent logical copies to each attached Subscription.
- **Subscription**: Named binding between a Topic and a consumer workflow (`pull` or `push`), tracking per-message delivery state, `ack_deadline_seconds`, `max_delivery_attempts`, and optional `dead_letter_topic`.
- **Subscriber**: Consumer application (pull worker or push HTTP endpoint) that processes a delivered message and responds with `ACK` or `NACK`, ideally implemented idempotently using `message_id`.
- **Fan-out**: Broker behavior where one published message creates an independent logical delivery record for every Subscription attached to the Topic.
- **ACK / NACK**: `ACK` confirms successful processing and removes the message from the subscription; `NACK` (or `ack_deadline` expiration) returns the message to pending for retry.
- **At-least-once Delivery**: Delivery guarantee where a message may be delivered more than once upon retries/timeouts, requiring idempotent Subscribers.
- **Dead-Letter Topic (DLQ)**: Fallback Topic that receives messages whose `delivery_attempts` reach `max_delivery_attempts` without an `ACK`.
- **Ordering Key**: Optional string key on a message ensuring FIFO sequential delivery per key within a Subscription.
