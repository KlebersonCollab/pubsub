from __future__ import annotations

import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.database import Database

LATENCY_BUCKETS = (0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)


class MetricsCollector:
    """Thread-safe Prometheus metrics collector for the Pub/Sub broker."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._bucket_counts: list[int] = [0 for _ in LATENCY_BUCKETS]
        self._push_count = 0
        self._push_sum = 0.0
        self._published_total = 0

    def inc_published(self, count: int = 1) -> None:
        with self._lock:
            self._published_total += count

    def observe_push_duration(self, seconds: float) -> None:
        with self._lock:
            self._push_count += 1
            self._push_sum += seconds
            for idx, bound in enumerate(LATENCY_BUCKETS):
                if seconds <= bound:
                    self._bucket_counts[idx] += 1

    def render_prometheus(self, db: Database) -> str:
        with db.transaction() as conn:
            topics_total = conn.execute("SELECT COUNT(*) AS cnt FROM topics").fetchone()["cnt"]
            subs_total = conn.execute("SELECT COUNT(*) AS cnt FROM subscriptions").fetchone()["cnt"]
            msgs_total = conn.execute("SELECT COUNT(*) AS cnt FROM messages").fetchone()["cnt"]

            status_rows = conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM deliveries GROUP BY status"
            ).fetchall()
            status_counts = {
                "pending": 0,
                "in_flight": 0,
                "acked": 0,
                "dead_lettered": 0,
                "failed": 0,
            }
            for r in status_rows:
                status_counts[r["status"]] = r["cnt"]

            dlq_topics = {
                r["dead_letter_topic"]
                for r in conn.execute(
                    "SELECT DISTINCT dead_letter_topic FROM subscriptions WHERE dead_letter_topic IS NOT NULL"
                ).fetchall()
            }
            for r in conn.execute("SELECT name FROM topics").fetchall():
                if "dlq" in r["name"].lower():
                    dlq_topics.add(r["name"])

            dlq_messages_total = 0
            for t_name in dlq_topics:
                cnt_row = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM messages WHERE topic_name = ?",
                    (t_name,),
                ).fetchone()
                dlq_messages_total += cnt_row["cnt"]

        with self._lock:
            published_total = self._published_total

        lines: list[str] = [
            "# HELP pubsub_topics_total Total number of topics.",
            "# TYPE pubsub_topics_total gauge",
            f"pubsub_topics_total {topics_total}",
            "# HELP pubsub_subscriptions_total Total number of subscriptions.",
            "# TYPE pubsub_subscriptions_total gauge",
            f"pubsub_subscriptions_total {subs_total}",
            "# HELP pubsub_messages_stored_total Total messages currently stored in topics.",
            "# TYPE pubsub_messages_stored_total gauge",
            f"pubsub_messages_stored_total {msgs_total}",
            "# HELP pubsub_messages_published_total Total messages published since broker start.",
            "# TYPE pubsub_messages_published_total counter",
            f"pubsub_messages_published_total {published_total}",
            "# HELP pubsub_dlq_messages_total Total messages currently in Dead-Letter Topics.",
            "# TYPE pubsub_dlq_messages_total gauge",
            f"pubsub_dlq_messages_total {dlq_messages_total}",
            "# HELP pubsub_deliveries_status_total Deliveries grouped by status.",
            "# TYPE pubsub_deliveries_status_total gauge",
        ]
        for st, cnt in status_counts.items():
            lines.append(f'pubsub_deliveries_status_total{{status="{st}"}} {cnt}')

        lines.extend(
            [
                "# HELP pubsub_push_delivery_duration_seconds Push HTTP delivery latency in seconds.",
                "# TYPE pubsub_push_delivery_duration_seconds histogram",
            ]
        )
        with self._lock:
            for bound, b_count in zip(LATENCY_BUCKETS, self._bucket_counts, strict=True):
                lines.append(
                    f'pubsub_push_delivery_duration_seconds_bucket{{le="{bound}"}} {b_count}'
                )
            lines.append(
                f'pubsub_push_delivery_duration_seconds_bucket{{le="+Inf"}} {self._push_count}'
            )
            lines.append(f"pubsub_push_delivery_duration_seconds_sum {self._push_sum:.6f}")
            lines.append(f"pubsub_push_delivery_duration_seconds_count {self._push_count}")

        return "\n".join(lines) + "\n"
