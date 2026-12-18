from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta
from typing import Any

from fastapi import HTTPException, status

from app.database import Database, DBSession, deserialize_json, serialize_json, utcnow, utcnow_iso
from app.events import EventHub
from app.schemas import (
    AckResponse,
    DeliveryOut,
    MessageOut,
    NackResponse,
    PublishRequest,
    PublishResponse,
    SubscriptionCreate,
    SubscriptionOut,
    SubscriptionUpdate,
    TopicCreate,
    TopicOut,
    TopicUpdate,
    validate_subscription_config,
)


class PubSubBroker:
    """Core Pub/Sub broker engine handling topics, fan-out, ordering keys, ACK/NACK, and DLQ."""

    def __init__(
        self,
        db: Database,
        event_hub: EventHub | None = None,
        metrics: Any = None,
    ) -> None:
        self.db = db
        self.event_hub = event_hub
        self.metrics = metrics

    def _notify(self, event_type: str, detail: dict[str, Any] | None = None) -> None:
        if self.event_hub is not None:
            self.event_hub.publish(event_type, detail)

    def create_topic(self, data: TopicCreate) -> TopicOut:
        now = utcnow_iso()
        with self.db.transaction() as conn:
            existing = conn.execute(
                "SELECT name FROM topics WHERE name = ?", (data.name,)
            ).fetchone()
            if existing:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Topic '{data.name}' already exists",
                )
            conn.execute(
                "INSERT INTO topics (name, description, created_at) VALUES (?, ?, ?)",
                (data.name, data.description, now),
            )
        return TopicOut(
            name=data.name,
            description=data.description,
            created_at=datetime.fromisoformat(now),
            subscription_count=0,
            message_count=0,
        )

    def list_topics(self) -> list[TopicOut]:
        with self.db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT
                    t.name,
                    t.description,
                    t.created_at,
                    (SELECT COUNT(*) FROM subscriptions s WHERE s.topic_name = t.name) AS subscription_count,
                    (SELECT COUNT(*) FROM messages m WHERE m.topic_name = t.name) AS message_count
                FROM topics t
                ORDER BY t.created_at ASC
                """
            ).fetchall()
        return [
            TopicOut(
                name=row["name"],
                description=row["description"],
                created_at=datetime.fromisoformat(row["created_at"]),
                subscription_count=row["subscription_count"],
                message_count=row["message_count"],
            )
            for row in rows
        ]

    def update_topic(self, topic_name: str, data: TopicUpdate) -> TopicOut:
        with self.db.transaction() as conn:
            cur = conn.execute(
                "UPDATE topics SET description = ? WHERE name = ?",
                (data.description, topic_name),
            )
            if cur.rowcount == 0:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Topic '{topic_name}' not found",
                )
            row = conn.execute(
                """
                SELECT
                    t.name, t.description, t.created_at,
                    (SELECT COUNT(*) FROM subscriptions s WHERE s.topic_name = t.name) AS subscription_count,
                    (SELECT COUNT(*) FROM messages m WHERE m.topic_name = t.name) AS message_count
                FROM topics t WHERE t.name = ?
                """,
                (topic_name,),
            ).fetchone()
        return TopicOut(
            name=row["name"],
            description=row["description"],
            created_at=datetime.fromisoformat(row["created_at"]),
            subscription_count=row["subscription_count"],
            message_count=row["message_count"],
        )

    def delete_topic(self, topic_name: str) -> None:
        with self.db.transaction() as conn:
            cur = conn.execute("DELETE FROM topics WHERE name = ?", (topic_name,))
            if cur.rowcount == 0:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Topic '{topic_name}' not found",
                )

    def create_subscription(self, data: SubscriptionCreate) -> SubscriptionOut:
        now = utcnow_iso()
        with self.db.transaction() as conn:
            if not conn.execute(
                "SELECT 1 FROM topics WHERE name = ?", (data.topic_name,)
            ).fetchone():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Topic '{data.topic_name}' not found",
                )
            if data.dead_letter_topic and not conn.execute(
                "SELECT 1 FROM topics WHERE name = ?", (data.dead_letter_topic,)
            ).fetchone():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Dead-letter topic '{data.dead_letter_topic}' not found",
                )
            if conn.execute(
                "SELECT 1 FROM subscriptions WHERE name = ?", (data.name,)
            ).fetchone():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Subscription '{data.name}' already exists",
                )
            conn.execute(
                """
                INSERT INTO subscriptions (
                    name, topic_name, delivery_type, push_endpoint,
                    ack_deadline_seconds, max_delivery_attempts, dead_letter_topic,
                    filter_attributes_json, retry_backoff_seconds, signing_secret, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data.name,
                    data.topic_name,
                    data.delivery_type,
                    data.push_endpoint,
                    data.ack_deadline_seconds,
                    data.max_delivery_attempts,
                    data.dead_letter_topic,
                    serialize_json(data.filter_attributes),
                    data.retry_backoff_seconds,
                    data.signing_secret,
                    now,
                ),
            )
        self._notify("subscription_created", {"name": data.name})
        return SubscriptionOut(
            name=data.name,
            topic_name=data.topic_name,
            delivery_type=data.delivery_type,
            push_endpoint=data.push_endpoint,
            ack_deadline_seconds=data.ack_deadline_seconds,
            max_delivery_attempts=data.max_delivery_attempts,
            dead_letter_topic=data.dead_letter_topic,
            filter_attributes=data.filter_attributes,
            retry_backoff_seconds=data.retry_backoff_seconds,
            has_signing_secret=bool(data.signing_secret),
            created_at=datetime.fromisoformat(now),
        )

    def list_subscriptions(self) -> list[SubscriptionOut]:
        with self.db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT
                    s.*,
                    SUM(CASE WHEN d.status = 'pending' THEN 1 ELSE 0 END) AS pending_count,
                    SUM(CASE WHEN d.status = 'in_flight' THEN 1 ELSE 0 END) AS in_flight_count,
                    SUM(CASE WHEN d.status = 'acked' THEN 1 ELSE 0 END) AS acked_count,
                    SUM(CASE WHEN d.status = 'dead_lettered' THEN 1 ELSE 0 END) AS dead_lettered_count
                FROM subscriptions s
                LEFT JOIN deliveries d ON d.subscription_name = s.name
                GROUP BY s.name
                ORDER BY s.created_at ASC
                """
            ).fetchall()
        return [
            SubscriptionOut(
                name=row["name"],
                topic_name=row["topic_name"],
                delivery_type=row["delivery_type"],
                push_endpoint=row["push_endpoint"],
                ack_deadline_seconds=row["ack_deadline_seconds"],
                max_delivery_attempts=row["max_delivery_attempts"],
                dead_letter_topic=row["dead_letter_topic"],
                filter_attributes=deserialize_json(row["filter_attributes_json"] or "{}"),
                retry_backoff_seconds=row["retry_backoff_seconds"] or 0,
                has_signing_secret=bool(row["signing_secret"]),
                created_at=datetime.fromisoformat(row["created_at"]),
                pending_count=row["pending_count"] or 0,
                in_flight_count=row["in_flight_count"] or 0,
                acked_count=row["acked_count"] or 0,
                dead_lettered_count=row["dead_lettered_count"] or 0,
            )
            for row in rows
        ]

    def update_subscription(self, sub_name: str, data: SubscriptionUpdate) -> SubscriptionOut:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM subscriptions WHERE name = ?", (sub_name,)
            ).fetchone()
            if not row:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Subscription '{sub_name}' not found",
                )
            fields = data.model_fields_set
            delivery_type = data.delivery_type if "delivery_type" in fields and data.delivery_type is not None else row["delivery_type"]
            push_endpoint = data.push_endpoint if "push_endpoint" in fields else row["push_endpoint"]
            ack_deadline = data.ack_deadline_seconds if "ack_deadline_seconds" in fields and data.ack_deadline_seconds is not None else row["ack_deadline_seconds"]
            max_attempts = data.max_delivery_attempts if "max_delivery_attempts" in fields and data.max_delivery_attempts is not None else row["max_delivery_attempts"]
            dlq_topic = data.dead_letter_topic if "dead_letter_topic" in fields else row["dead_letter_topic"]
            filter_attrs = (
                data.filter_attributes
                if "filter_attributes" in fields and data.filter_attributes is not None
                else deserialize_json(row["filter_attributes_json"] or "{}")
            )
            retry_backoff = (
                data.retry_backoff_seconds
                if "retry_backoff_seconds" in fields and data.retry_backoff_seconds is not None
                else (row["retry_backoff_seconds"] or 0)
            )
            signing_secret = (
                data.signing_secret if "signing_secret" in fields else row["signing_secret"]
            )

            if delivery_type == "pull" and "push_endpoint" not in fields:
                push_endpoint = None

            try:
                validate_subscription_config(
                    delivery_type, push_endpoint, dlq_topic, row["topic_name"]
                )
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=str(exc),
                ) from exc

            if dlq_topic and not conn.execute(
                "SELECT 1 FROM topics WHERE name = ?", (dlq_topic,)
            ).fetchone():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Dead-letter topic '{dlq_topic}' not found",
                )

            conn.execute(
                """
                UPDATE subscriptions
                SET delivery_type = ?, push_endpoint = ?, ack_deadline_seconds = ?,
                    max_delivery_attempts = ?, dead_letter_topic = ?,
                    filter_attributes_json = ?, retry_backoff_seconds = ?, signing_secret = ?
                WHERE name = ?
                """,
                (
                    delivery_type,
                    push_endpoint,
                    ack_deadline,
                    max_attempts,
                    dlq_topic,
                    serialize_json(filter_attrs),
                    retry_backoff,
                    signing_secret,
                    sub_name,
                ),
            )
            counts = conn.execute(
                """
                SELECT
                    SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) AS pending_count,
                    SUM(CASE WHEN status = 'in_flight' THEN 1 ELSE 0 END) AS in_flight_count,
                    SUM(CASE WHEN status = 'acked' THEN 1 ELSE 0 END) AS acked_count,
                    SUM(CASE WHEN status = 'dead_lettered' THEN 1 ELSE 0 END) AS dead_lettered_count
                FROM deliveries WHERE subscription_name = ?
                """,
                (sub_name,),
            ).fetchone()
        self._notify("subscription_updated", {"name": sub_name})
        return SubscriptionOut(
            name=sub_name,
            topic_name=row["topic_name"],
            delivery_type=delivery_type,
            push_endpoint=push_endpoint,
            ack_deadline_seconds=ack_deadline,
            max_delivery_attempts=max_attempts,
            dead_letter_topic=dlq_topic,
            filter_attributes=filter_attrs,
            retry_backoff_seconds=retry_backoff,
            has_signing_secret=bool(signing_secret),
            created_at=datetime.fromisoformat(row["created_at"]),
            pending_count=counts["pending_count"] or 0,
            in_flight_count=counts["in_flight_count"] or 0,
            acked_count=counts["acked_count"] or 0,
            dead_lettered_count=counts["dead_lettered_count"] or 0,
        )

    def delete_subscription(self, sub_name: str) -> None:
        with self.db.transaction() as conn:
            cur = conn.execute("DELETE FROM subscriptions WHERE name = ?", (sub_name,))
            if cur.rowcount == 0:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Subscription '{sub_name}' not found",
                )

    def _insert_message_and_fanout(
        self,
        conn: DBSession,
        topic_name: str,
        payload: Any,
        payload_type: str,
        attributes: dict[str, str],
        ordering_key: str | None,
    ) -> tuple[str, str, int]:
        message_id = str(uuid.uuid4())
        now = utcnow_iso()
        conn.execute(
            """
            INSERT INTO messages (
                message_id, topic_name, payload_json, payload_type,
                attributes_json, ordering_key, published_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                message_id,
                topic_name,
                serialize_json(payload),
                payload_type,
                serialize_json(attributes),
                ordering_key,
                now,
            ),
        )
        subs = conn.execute(
            "SELECT name, filter_attributes_json FROM subscriptions WHERE topic_name = ?",
            (topic_name,),
        ).fetchall()
        matched_count = 0
        for sub in subs:
            sub_filter = deserialize_json(sub["filter_attributes_json"] or "{}")
            if sub_filter and not all(attributes.get(k) == v for k, v in sub_filter.items()):
                continue
            conn.execute(
                """
                INSERT INTO deliveries (
                    subscription_name, message_id, ordering_key,
                    status, delivery_attempts, created_at, updated_at
                ) VALUES (?, ?, ?, 'pending', 0, ?, ?)
                """,
                (sub["name"], message_id, ordering_key, now, now),
            )
            matched_count += 1
        if self.metrics is not None:
            self.metrics.inc_published(1)
        return message_id, now, matched_count

    def publish(self, topic_name: str, req: PublishRequest) -> PublishResponse:
        with self.db.transaction() as conn:
            if not conn.execute(
                "SELECT 1 FROM topics WHERE name = ?", (topic_name,)
            ).fetchone():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Topic '{topic_name}' not found",
                )
            message_id, now, fanout_count = self._insert_message_and_fanout(
                conn=conn,
                topic_name=topic_name,
                payload=req.payload,
                payload_type=req.payload_type,
                attributes=req.attributes,
                ordering_key=req.ordering_key,
            )
        self._notify("message_published", {"topic_name": topic_name, "message_id": message_id})
        return PublishResponse(
            message_id=message_id,
            topic_name=topic_name,
            published_at=datetime.fromisoformat(now),
            fanout_count=fanout_count,
        )

    def lease_deliveries(
        self, sub_name: str, max_messages: int, expected_delivery_type: str | None = None
    ) -> list[DeliveryOut]:
        now_dt = utcnow()
        now = now_dt.isoformat()
        with self.db.transaction() as conn:
            sub = conn.execute(
                "SELECT * FROM subscriptions WHERE name = ?", (sub_name,)
            ).fetchone()
            if not sub:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Subscription '{sub_name}' not found",
                )
            if expected_delivery_type and sub["delivery_type"] != expected_delivery_type:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Subscription '{sub_name}' is '{sub['delivery_type']}', expected '{expected_delivery_type}'",
                )

            # Ordering key head-of-line: keys currently in_flight cannot deliver another message yet
            in_flight_keys_rows = conn.execute(
                """
                SELECT DISTINCT ordering_key FROM deliveries
                WHERE subscription_name = ? AND status = 'in_flight' AND ordering_key IS NOT NULL
                """,
                (sub_name,),
            ).fetchall()
            blocked_keys: set[str] = {r["ordering_key"] for r in in_flight_keys_rows}

            pending_rows = conn.execute(
                """
                SELECT d.*, m.topic_name, m.payload_json, m.payload_type, m.attributes_json, m.published_at
                FROM deliveries d
                JOIN messages m ON m.message_id = d.message_id
                WHERE d.subscription_name = ? AND d.status = 'pending'
                  AND (d.next_retry_at IS NULL OR d.next_retry_at <= ?)
                ORDER BY d.delivery_id ASC
                """,
                (sub_name, now),
            ).fetchall()

            deadline_dt = now_dt + timedelta(seconds=int(sub["ack_deadline_seconds"]))
            deadline_iso = deadline_dt.isoformat()
            leased: list[DeliveryOut] = []

            for row in pending_rows:
                if len(leased) >= max_messages:
                    break
                okey = row["ordering_key"]
                if okey is not None:
                    if okey in blocked_keys:
                        continue
                    # Block subsequent pending messages for the same ordering_key in this batch
                    blocked_keys.add(okey)

                ack_id = str(uuid.uuid4())
                new_attempts = int(row["delivery_attempts"]) + 1
                conn.execute(
                    """
                    UPDATE deliveries
                    SET status = 'in_flight',
                        ack_id = ?,
                        delivery_attempts = ?,
                        ack_deadline_at = ?,
                        next_retry_at = NULL,
                        updated_at = ?
                    WHERE delivery_id = ?
                    """,
                    (ack_id, new_attempts, deadline_iso, now, row["delivery_id"]),
                )
                leased.append(
                    DeliveryOut(
                        delivery_id=row["delivery_id"],
                        ack_id=ack_id,
                        subscription_name=sub_name,
                        status="in_flight",
                        delivery_attempts=new_attempts,
                        ack_deadline_at=deadline_dt,
                        message=MessageOut(
                            message_id=row["message_id"],
                            topic_name=row["topic_name"],
                            payload=deserialize_json(row["payload_json"]),
                            payload_type=row["payload_type"],
                            attributes=deserialize_json(row["attributes_json"]),
                            ordering_key=okey,
                            published_at=datetime.fromisoformat(row["published_at"]),
                        ),
                    )
                )
        return leased

    def pull(self, sub_name: str, max_messages: int) -> list[DeliveryOut]:
        return self.lease_deliveries(
            sub_name=sub_name, max_messages=max_messages, expected_delivery_type="pull"
        )

    def ack(self, sub_name: str, ack_ids: list[str]) -> AckResponse:
        now = utcnow_iso()
        with self.db.transaction() as conn:
            if not conn.execute(
                "SELECT 1 FROM subscriptions WHERE name = ?", (sub_name,)
            ).fetchone():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Subscription '{sub_name}' not found",
                )
            acked_count = 0
            for ack_id in ack_ids:
                cur = conn.execute(
                    """
                    UPDATE deliveries
                    SET status = 'acked', ack_id = NULL, ack_deadline_at = NULL, updated_at = ?
                    WHERE subscription_name = ? AND ack_id = ? AND status = 'in_flight'
                    """,
                    (now, sub_name, ack_id),
                )
                acked_count += cur.rowcount
        return AckResponse(acked_count=acked_count)

    def _handle_failure(
        self, conn: DBSession, row: Any, reason: str, now_dt: datetime
    ) -> str:
        """Transition a failed/expired delivery to pending (with exponential backoff), dead_lettered, or failed."""
        now = now_dt.isoformat()
        attempts = int(row["delivery_attempts"])
        max_attempts = int(row["max_delivery_attempts"])
        dlq_topic = row["dead_letter_topic"]
        base_backoff = int(row["retry_backoff_seconds"] or 0)

        if attempts >= max_attempts:
            if dlq_topic and conn.execute(
                "SELECT 1 FROM topics WHERE name = ?", (dlq_topic,)
            ).fetchone():
                attrs = deserialize_json(row["attributes_json"])
                attrs["x-dead-letter-reason"] = reason
                attrs["x-original-subscription"] = row["subscription_name"]
                attrs["x-original-message-id"] = row["message_id"]
                self._insert_message_and_fanout(
                    conn=conn,
                    topic_name=dlq_topic,
                    payload=deserialize_json(row["payload_json"]),
                    payload_type=row["payload_type"],
                    attributes=attrs,
                    ordering_key=row["ordering_key"],
                )
                conn.execute(
                    """
                    UPDATE deliveries
                    SET status = 'dead_lettered', ack_id = NULL, ack_deadline_at = NULL, next_retry_at = NULL, updated_at = ?
                    WHERE delivery_id = ?
                    """,
                    (now, row["delivery_id"]),
                )
                return "dead_lettered"

            conn.execute(
                """
                UPDATE deliveries
                SET status = 'failed', ack_id = NULL, ack_deadline_at = NULL, next_retry_at = NULL, updated_at = ?
                WHERE delivery_id = ?
                """,
                (now, row["delivery_id"]),
            )
            return "failed"

        next_retry_at: str | None = None
        if base_backoff > 0:
            delay = min(base_backoff * (2 ** max(attempts - 1, 0)), 300) + random.uniform(0.0, 0.25)
            next_retry_at = (now_dt + timedelta(seconds=delay)).isoformat()

        conn.execute(
            """
            UPDATE deliveries
            SET status = 'pending', ack_id = NULL, ack_deadline_at = NULL, next_retry_at = ?, updated_at = ?
            WHERE delivery_id = ?
            """,
            (next_retry_at, now, row["delivery_id"]),
        )
        return "requeued"

    def nack(self, sub_name: str, ack_ids: list[str]) -> NackResponse:
        now_dt = utcnow()
        requeued = 0
        dead_lettered = 0
        failed = 0
        with self.db.transaction() as conn:
            if not conn.execute(
                "SELECT 1 FROM subscriptions WHERE name = ?", (sub_name,)
            ).fetchone():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Subscription '{sub_name}' not found",
                )
            for ack_id in ack_ids:
                row = conn.execute(
                    """
                    SELECT d.*, s.max_delivery_attempts, s.dead_letter_topic, s.retry_backoff_seconds,
                           m.payload_json, m.payload_type, m.attributes_json
                    FROM deliveries d
                    JOIN subscriptions s ON s.name = d.subscription_name
                    JOIN messages m ON m.message_id = d.message_id
                    WHERE d.subscription_name = ? AND d.ack_id = ? AND d.status = 'in_flight'
                    """,
                    (sub_name, ack_id),
                ).fetchone()
                if not row:
                    continue
                outcome = self._handle_failure(conn, row, reason="nack", now_dt=now_dt)
                if outcome == "requeued":
                    requeued += 1
                elif outcome == "dead_lettered":
                    dead_lettered += 1
                else:
                    failed += 1
        self._notify("delivery_nacked", {"subscription": sub_name})
        return NackResponse(
            requeued_count=requeued,
            dead_lettered_count=dead_lettered,
            failed_count=failed,
        )

    def reclaim_expired_leases(self) -> tuple[int, int, int, int]:
        now_dt = utcnow()
        now = now_dt.isoformat()
        reclaimed = 0
        requeued = 0
        dead_lettered = 0
        failed = 0
        with self.db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT d.*, s.max_delivery_attempts, s.dead_letter_topic, s.retry_backoff_seconds,
                       m.payload_json, m.payload_type, m.attributes_json
                FROM deliveries d
                JOIN subscriptions s ON s.name = d.subscription_name
                JOIN messages m ON m.message_id = d.message_id
                WHERE d.status = 'in_flight' AND d.ack_deadline_at <= ?
                """,
                (now,),
            ).fetchall()
            for row in rows:
                reclaimed += 1
                outcome = self._handle_failure(
                    conn, row, reason="ack_deadline_expired", now_dt=now_dt
                )
                if outcome == "requeued":
                    requeued += 1
                elif outcome == "dead_lettered":
                    dead_lettered += 1
                else:
                    failed += 1
        if reclaimed > 0:
            self._notify("leases_reclaimed", {"reclaimed": reclaimed})
        return reclaimed, requeued, dead_lettered, failed

    def list_push_subscriptions(self) -> list[dict[str, str | None]]:
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT name, push_endpoint, signing_secret FROM subscriptions WHERE delivery_type = 'push'"
            ).fetchall()
        return [
            {
                "name": r["name"],
                "push_endpoint": r["push_endpoint"],
                "signing_secret": r["signing_secret"],
            }
            for r in rows
        ]

    def _record_audit_event(
        self,
        conn: DBSession,
        event_type: str,
        topic_name: str,
        message_id: str,
        subscription_name: str | None = None,
        detail: str = "",
    ) -> None:
        conn.execute(
            """
            INSERT INTO audit_events (
                event_type, topic_name, subscription_name, message_id, detail, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (event_type, topic_name, subscription_name, message_id, detail, utcnow_iso()),
        )

    def list_audit_events(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_events ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [
            {
                "id": r["id"],
                "event_type": r["event_type"],
                "topic_name": r["topic_name"],
                "subscription_name": r["subscription_name"],
                "message_id": r["message_id"],
                "detail": r["detail"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def delete_message(self, topic_name: str, message_id: str) -> None:
        with self.db.transaction() as conn:
            msg_row = conn.execute(
                "SELECT attributes_json FROM messages WHERE topic_name = ? AND message_id = ?",
                (topic_name, message_id),
            ).fetchone()
            if not msg_row:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Message '{message_id}' not found in topic '{topic_name}'",
                )
            attrs = deserialize_json(msg_row["attributes_json"])
            conn.execute(
                "DELETE FROM messages WHERE topic_name = ? AND message_id = ?",
                (topic_name, message_id),
            )
            self._record_audit_event(
                conn=conn,
                event_type="dlq_discarded",
                topic_name=topic_name,
                subscription_name=attrs.get("x-original-subscription"),
                message_id=message_id,
                detail=f"Descartada de '{topic_name}'",
            )

    def replay_message(
        self, dlq_topic: str, message_id: str, target_topic: str | None = None
    ) -> PublishResponse:
        with self.db.transaction() as conn:
            msg_row = conn.execute(
                "SELECT * FROM messages WHERE topic_name = ? AND message_id = ?",
                (dlq_topic, message_id),
            ).fetchone()
            if not msg_row:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Message '{message_id}' not found in topic '{dlq_topic}'",
                )
            attrs = deserialize_json(msg_row["attributes_json"])
            resolved_target = target_topic
            if not resolved_target:
                orig_sub = attrs.get("x-original-subscription")
                if orig_sub:
                    sub_row = conn.execute(
                        "SELECT topic_name FROM subscriptions WHERE name = ?",
                        (orig_sub,),
                    ).fetchone()
                    if sub_row:
                        resolved_target = sub_row["topic_name"]

            if not resolved_target:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Could not determine target_topic; please specify target_topic explicitly",
                )
            if not conn.execute(
                "SELECT 1 FROM topics WHERE name = ?", (resolved_target,)
            ).fetchone():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Target topic '{resolved_target}' not found",
                )

            cleaned_attrs = {
                k: v
                for k, v in attrs.items()
                if k not in ("x-dead-letter-reason", "x-original-subscription", "x-original-message-id")
            }
            cleaned_attrs["x-replayed-from"] = dlq_topic

            new_msg_id, now, fanout_count = self._insert_message_and_fanout(
                conn=conn,
                topic_name=resolved_target,
                payload=deserialize_json(msg_row["payload_json"]),
                payload_type=msg_row["payload_type"],
                attributes=cleaned_attrs,
                ordering_key=msg_row["ordering_key"],
            )
            conn.execute(
                "DELETE FROM messages WHERE topic_name = ? AND message_id = ?",
                (dlq_topic, message_id),
            )
            self._record_audit_event(
                conn=conn,
                event_type="dlq_replayed",
                topic_name=resolved_target,
                subscription_name=attrs.get("x-original-subscription"),
                message_id=message_id,
                detail=f"Reprocessada de '{dlq_topic}' para '{resolved_target}'",
            )
        return PublishResponse(
            message_id=new_msg_id,
            topic_name=resolved_target,
            published_at=datetime.fromisoformat(now),
            fanout_count=fanout_count,
        )

    def list_messages(self, topic_name: str | None = None, limit: int = 50) -> list[MessageOut]:
        with self.db.transaction() as conn:
            if topic_name:
                rows = conn.execute(
                    """
                    SELECT * FROM messages WHERE topic_name = ?
                    ORDER BY published_at DESC LIMIT ?
                    """,
                    (topic_name, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM messages ORDER BY published_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [
            MessageOut(
                message_id=r["message_id"],
                topic_name=r["topic_name"],
                payload=deserialize_json(r["payload_json"]),
                payload_type=r["payload_type"],
                attributes=deserialize_json(r["attributes_json"]),
                ordering_key=r["ordering_key"],
                published_at=datetime.fromisoformat(r["published_at"]),
            )
            for r in rows
        ]

    def list_deliveries(
        self, subscription_name: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            query = """
                SELECT d.*, m.topic_name, m.payload_json, m.payload_type, m.attributes_json, m.published_at
                FROM deliveries d
                JOIN messages m ON m.message_id = d.message_id
            """
            params: list[Any] = []
            if subscription_name:
                query += " WHERE d.subscription_name = ?"
                params.append(subscription_name)
            query += " ORDER BY d.delivery_id DESC LIMIT ?"
            params.append(limit)
            rows = conn.execute(query, params).fetchall()
        return [
            {
                "delivery_id": r["delivery_id"],
                "subscription_name": r["subscription_name"],
                "status": r["status"],
                "ack_id": r["ack_id"],
                "delivery_attempts": r["delivery_attempts"],
                "ack_deadline_at": r["ack_deadline_at"],
                "ordering_key": r["ordering_key"],
                "updated_at": r["updated_at"],
                "message": {
                    "message_id": r["message_id"],
                    "topic_name": r["topic_name"],
                    "payload": deserialize_json(r["payload_json"]),
                    "payload_type": r["payload_type"],
                    "attributes": deserialize_json(r["attributes_json"]),
                    "ordering_key": r["ordering_key"],
                    "published_at": r["published_at"],
                },
            }
            for r in rows
        ]

    def seed_demo_scenario(self) -> dict[str, Any]:
        """Idempotently create the canonical pedido-criado fan-out + DLQ demo topology."""
        created_topics: list[str] = []
        created_subs: list[str] = []
        for t_name, desc in (
            ("pedido-criado", "Eventos de novos pedidos do e-commerce (fan-out principal)"),
            ("pedido-dlq", "Dead-Letter Topic para mensagens que excederam tentativas"),
        ):
            try:
                self.create_topic(TopicCreate(name=t_name, description=desc))
                created_topics.append(t_name)
            except HTTPException:
                pass

        demo_subs = [
            SubscriptionCreate(
                name="estoque",
                topic_name="pedido-criado",
                delivery_type="pull",
                ack_deadline_seconds=15,
                max_delivery_attempts=3,
                dead_letter_topic="pedido-dlq",
            ),
            SubscriptionCreate(
                name="notificacoes",
                topic_name="pedido-criado",
                delivery_type="push",
                push_endpoint="/api/demo-subscribers/notificacoes",
                ack_deadline_seconds=10,
                max_delivery_attempts=3,
                dead_letter_topic="pedido-dlq",
            ),
            SubscriptionCreate(
                name="faturamento",
                topic_name="pedido-criado",
                delivery_type="push",
                push_endpoint="/api/demo-subscribers/faturamento",
                ack_deadline_seconds=10,
                max_delivery_attempts=3,
                dead_letter_topic="pedido-dlq",
            ),
            SubscriptionCreate(
                name="dlq-inspector",
                topic_name="pedido-dlq",
                delivery_type="pull",
                ack_deadline_seconds=30,
                max_delivery_attempts=5,
            ),
        ]
        for sub in demo_subs:
            try:
                self.create_subscription(sub)
                created_subs.append(sub.name)
            except HTTPException:
                pass

        return {"created_topics": created_topics, "created_subscriptions": created_subs}
