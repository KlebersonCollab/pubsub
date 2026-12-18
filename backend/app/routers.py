from __future__ import annotations

import csv
import hashlib
import hmac
import io
import os
import secrets
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import StreamingResponse

from app.auth import (
    hash_secret,
    is_auth_required,
    issue_bearer_token,
    require_scope,
    verify_secret,
)
from app.broker import PubSubBroker
from app.database import Database, deserialize_json, serialize_json, utcnow_iso
from app.schemas import (
    AckRequest,
    AckResponse,
    AuthMeOut,
    BrokerTickResponse,
    ClientCreate,
    ClientCreatedOut,
    ClientOut,
    ClientUpdate,
    DemoSubscriberConfigUpdate,
    DemoSubscriberLogOut,
    DemoSubscriberPayload,
    LoginRequest,
    MessageOut,
    NackResponse,
    PublishRequest,
    PublishResponse,
    PullRequest,
    PullResponse,
    ReplayRequest,
    SubscriptionCreate,
    SubscriptionOut,
    SubscriptionUpdate,
    TokenRequest,
    TokenResponse,
    TopicCreate,
    TopicOut,
    TopicUpdate,
    UserCreate,
    UserOut,
    UserUpdate,
)


def create_api_router(db: Database, broker: PubSubBroker) -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "database_dialect": db.dialect}

    @router.get("/auth/status")
    def auth_status() -> dict[str, bool]:
        return {"auth_required": is_auth_required(db)}

    @router.post("/auth/token", response_model=TokenResponse)
    def create_access_token(body: TokenRequest) -> TokenResponse:
        with db.transaction() as conn:
            row = conn.execute(
                "SELECT client_id, secret_hash, scopes_json FROM api_clients WHERE client_id = ?",
                (body.client_id,),
            ).fetchone()
        if not row or not verify_secret(body.client_secret, row["secret_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid client_id or client_secret",
            )
        scopes = deserialize_json(row["scopes_json"] or '["admin"]')
        ttl = 3600
        return TokenResponse(
            access_token=issue_bearer_token(row["client_id"], scopes=scopes, ttl_seconds=ttl),
            expires_in=ttl,
        )

    @router.get("/auth/clients", response_model=list[ClientOut])
    def list_api_clients() -> list[ClientOut]:
        with db.transaction() as conn:
            rows = conn.execute(
                "SELECT client_id, name, scopes_json, created_at FROM api_clients ORDER BY created_at DESC"
            ).fetchall()
        return [
            ClientOut(
                client_id=r["client_id"],
                name=r["name"],
                scopes=deserialize_json(r["scopes_json"] or '["admin"]'),
                created_at=datetime.fromisoformat(r["created_at"]),
            )
            for r in rows
        ]

    @router.post(
        "/auth/clients",
        response_model=ClientCreatedOut,
        status_code=status.HTTP_201_CREATED,
    )
    def create_api_client(body: ClientCreate, request: Request) -> ClientCreatedOut:
        require_scope(request, db, "admin")
        raw_secret = secrets.token_urlsafe(32)
        now = utcnow_iso()
        scopes = body.scopes or ["admin"]
        with db.transaction() as conn:
            if conn.execute(
                "SELECT 1 FROM api_clients WHERE client_id = ?", (body.client_id,)
            ).fetchone():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Client '{body.client_id}' already exists",
                )
            conn.execute(
                "INSERT INTO api_clients (client_id, name, secret_hash, scopes_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (body.client_id, body.name, hash_secret(raw_secret), serialize_json(scopes), now),
            )
        return ClientCreatedOut(
            client_id=body.client_id,
            name=body.name,
            scopes=scopes,
            client_secret=raw_secret,
            created_at=datetime.fromisoformat(now),
        )

    @router.patch("/auth/clients/{client_id}", response_model=ClientOut)
    def update_api_client(
        client_id: str, body: ClientUpdate, request: Request
    ) -> ClientOut:
        require_scope(request, db, "admin")
        with db.transaction() as conn:
            cur = conn.execute(
                "UPDATE api_clients SET scopes_json = ? WHERE client_id = ?",
                (serialize_json(body.scopes), client_id),
            )
            if cur.rowcount == 0:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Client '{client_id}' not found",
                )
            row = conn.execute(
                "SELECT client_id, name, scopes_json, created_at FROM api_clients WHERE client_id = ?",
                (client_id,),
            ).fetchone()
        return ClientOut(
            client_id=row["client_id"],
            name=row["name"],
            scopes=deserialize_json(row["scopes_json"] or '["admin"]'),
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    @router.delete("/auth/clients/{client_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_api_client(client_id: str, request: Request) -> Response:
        require_scope(request, db, "admin")
        with db.transaction() as conn:
            cur = conn.execute("DELETE FROM api_clients WHERE client_id = ?", (client_id,))
            if cur.rowcount == 0:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Client '{client_id}' not found",
                )
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.post("/auth/login", response_model=TokenResponse)
    def login_user(body: LoginRequest) -> TokenResponse:
        with db.transaction() as conn:
            row = conn.execute(
                "SELECT username, password_hash, scopes_json FROM users WHERE username = ?",
                (body.username,),
            ).fetchone()
        if not row or not verify_secret(body.password, row["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid username or password",
            )
        scopes = deserialize_json(row["scopes_json"] or '["admin"]')
        ttl = 3600
        return TokenResponse(
            access_token=issue_bearer_token(
                row["username"], scopes=scopes, subject_type="user", ttl_seconds=ttl
            ),
            expires_in=ttl,
        )

    @router.get("/auth/me", response_model=AuthMeOut)
    def auth_me(request: Request) -> AuthMeOut:
        if not is_auth_required(db):
            return AuthMeOut(authenticated=False, sub=None, subject_type="anonymous", scopes=["admin"])
        return AuthMeOut(
            authenticated=True,
            sub=getattr(request.state, "auth_subject", None),
            subject_type=getattr(request.state, "auth_subject_type", "anonymous"),
            scopes=getattr(request.state, "auth_scopes", []),
        )

    @router.get("/auth/users", response_model=list[UserOut])
    def list_users() -> list[UserOut]:
        with db.transaction() as conn:
            rows = conn.execute(
                "SELECT username, display_name, scopes_json, created_at FROM users ORDER BY created_at DESC"
            ).fetchall()
        return [
            UserOut(
                username=r["username"],
                display_name=r["display_name"],
                scopes=deserialize_json(r["scopes_json"] or '["admin"]'),
                created_at=datetime.fromisoformat(r["created_at"]),
            )
            for r in rows
        ]

    @router.post("/auth/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
    def create_user(body: UserCreate, request: Request) -> UserOut:
        require_scope(request, db, "admin")
        now = utcnow_iso()
        scopes = body.scopes or ["admin"]
        with db.transaction() as conn:
            if conn.execute(
                "SELECT 1 FROM users WHERE username = ?", (body.username,)
            ).fetchone():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"User '{body.username}' already exists",
                )
            conn.execute(
                "INSERT INTO users (username, display_name, password_hash, scopes_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (body.username, body.display_name, hash_secret(body.password), serialize_json(scopes), now),
            )
        return UserOut(
            username=body.username,
            display_name=body.display_name,
            scopes=scopes,
            created_at=datetime.fromisoformat(now),
        )

    @router.patch("/auth/users/{username}", response_model=UserOut)
    def update_user(username: str, body: UserUpdate, request: Request) -> UserOut:
        require_scope(request, db, "admin")
        with db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE username = ?", (username,)
            ).fetchone()
            if not row:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"User '{username}' not found",
                )
            display_name = body.display_name if body.display_name is not None else row["display_name"]
            password_hash = hash_secret(body.password) if body.password else row["password_hash"]
            scopes = body.scopes if body.scopes is not None else deserialize_json(row["scopes_json"] or '["admin"]')
            conn.execute(
                "UPDATE users SET display_name = ?, password_hash = ?, scopes_json = ? WHERE username = ?",
                (display_name, password_hash, serialize_json(scopes), username),
            )
        return UserOut(
            username=username,
            display_name=display_name,
            scopes=scopes,
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    @router.delete("/auth/users/{username}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_user(username: str, request: Request) -> Response:
        require_scope(request, db, "admin")
        with db.transaction() as conn:
            cur = conn.execute("DELETE FROM users WHERE username = ?", (username,))
            if cur.rowcount == 0:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"User '{username}' not found",
                )
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.get("/events/stream")
    async def stream_events(request: Request) -> StreamingResponse:
        return StreamingResponse(
            request.app.state.event_hub.subscribe(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    # --- Topics ---
    @router.post("/topics", response_model=TopicOut, status_code=status.HTTP_201_CREATED)
    def create_topic(body: TopicCreate, request: Request) -> TopicOut:
        require_scope(request, db, "topic:write:*")
        return broker.create_topic(body)

    @router.get("/topics", response_model=list[TopicOut])
    def list_topics() -> list[TopicOut]:
        return broker.list_topics()

    @router.patch("/topics/{topic_name}", response_model=TopicOut)
    def update_topic(topic_name: str, body: TopicUpdate, request: Request) -> TopicOut:
        require_scope(request, db, f"topic:write:{topic_name}", "topic:write:*")
        return broker.update_topic(topic_name, body)

    @router.delete("/topics/{topic_name}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_topic(topic_name: str, request: Request) -> Response:
        require_scope(request, db, f"topic:write:{topic_name}", "topic:write:*")
        broker.delete_topic(topic_name)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.post(
        "/topics/{topic_name}/publish",
        response_model=PublishResponse,
        status_code=status.HTTP_201_CREATED,
    )
    def publish_message(topic_name: str, body: PublishRequest, request: Request) -> PublishResponse:
        require_scope(request, db, f"topic:publish:{topic_name}", "topic:publish:*")
        return broker.publish(topic_name, body)

    @router.get("/topics/{topic_name}/messages", response_model=list[MessageOut])
    def list_topic_messages(topic_name: str, request: Request, limit: int = 50) -> list[MessageOut]:
        require_scope(request, db, f"topic:read:{topic_name}", "topic:read:*", "dlq:manage:*")
        return broker.list_messages(topic_name=topic_name, limit=limit)

    @router.get("/topics/{topic_name}/messages/export")
    def export_topic_messages(
        topic_name: str,
        request: Request,
        format: Literal["json", "csv"] = "json",
        limit: int = 500,
    ) -> Response:
        require_scope(request, db, f"topic:read:{topic_name}", "topic:read:*", "dlq:manage:*")
        msgs = broker.list_messages(topic_name=topic_name, limit=limit)
        if format == "csv":
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(
                ["message_id", "topic_name", "published_at", "ordering_key", "payload", "attributes"]
            )
            for m in msgs:
                writer.writerow(
                    [
                        m.message_id,
                        m.topic_name,
                        m.published_at.isoformat(),
                        m.ordering_key or "",
                        serialize_json(m.payload),
                        serialize_json(m.attributes),
                    ]
                )
            return Response(
                content=buf.getvalue(),
                media_type="text/csv; charset=utf-8",
                headers={
                    "Content-Disposition": f'attachment; filename="{topic_name}-messages.csv"'
                },
            )
        return Response(
            content=serialize_json([m.model_dump(mode="json") for m in msgs]),
            media_type="application/json; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{topic_name}-messages.json"'
            },
        )

    @router.delete(
        "/topics/{topic_name}/messages/{message_id}",
        status_code=status.HTTP_204_NO_CONTENT,
    )
    def delete_topic_message(topic_name: str, message_id: str, request: Request) -> Response:
        require_scope(request, db, f"dlq:manage:{topic_name}", "dlq:manage:*")
        broker.delete_message(topic_name, message_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.post(
        "/topics/{topic_name}/messages/{message_id}/replay",
        response_model=PublishResponse,
        status_code=status.HTTP_201_CREATED,
    )
    def replay_dlq_message(
        topic_name: str, message_id: str, request: Request, body: ReplayRequest | None = None
    ) -> PublishResponse:
        require_scope(request, db, f"dlq:manage:{topic_name}", "dlq:manage:*")
        return broker.replay_message(
            dlq_topic=topic_name,
            message_id=message_id,
            target_topic=body.target_topic if body else None,
        )

    # --- Subscriptions ---
    @router.post(
        "/subscriptions",
        response_model=SubscriptionOut,
        status_code=status.HTTP_201_CREATED,
    )
    def create_subscription(body: SubscriptionCreate, request: Request) -> SubscriptionOut:
        require_scope(request, db, "sub:write:*")
        return broker.create_subscription(body)

    @router.get("/subscriptions", response_model=list[SubscriptionOut])
    def list_subscriptions() -> list[SubscriptionOut]:
        return broker.list_subscriptions()

    @router.patch("/subscriptions/{sub_name}", response_model=SubscriptionOut)
    def update_subscription(sub_name: str, body: SubscriptionUpdate, request: Request) -> SubscriptionOut:
        require_scope(request, db, f"sub:write:{sub_name}", "sub:write:*")
        return broker.update_subscription(sub_name, body)

    @router.delete("/subscriptions/{sub_name}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_subscription(sub_name: str, request: Request) -> Response:
        require_scope(request, db, f"sub:write:{sub_name}", "sub:write:*")
        broker.delete_subscription(sub_name)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.post("/subscriptions/{sub_name}/pull", response_model=PullResponse)
    def pull_messages(sub_name: str, body: PullRequest, request: Request) -> PullResponse:
        require_scope(request, db, f"sub:consume:{sub_name}", "sub:consume:*")
        deliveries = broker.pull(sub_name, max_messages=body.max_messages)
        return PullResponse(deliveries=deliveries)

    @router.post("/subscriptions/{sub_name}/ack", response_model=AckResponse)
    def ack_messages(sub_name: str, body: AckRequest, request: Request) -> AckResponse:
        require_scope(request, db, f"sub:consume:{sub_name}", "sub:consume:*")
        return broker.ack(sub_name, body.ack_ids)

    @router.post("/subscriptions/{sub_name}/nack", response_model=NackResponse)
    def nack_messages(sub_name: str, body: AckRequest, request: Request) -> NackResponse:
        require_scope(request, db, f"sub:consume:{sub_name}", "sub:consume:*")
        return broker.nack(sub_name, body.ack_ids)

    @router.get("/deliveries")
    def list_deliveries(subscription_name: str | None = None, limit: int = 100) -> dict[str, Any]:
        return {"deliveries": broker.list_deliveries(subscription_name=subscription_name, limit=limit)}

    @router.get("/audit-events")
    def list_audit_events(limit: int = 50) -> dict[str, Any]:
        return {"events": broker.list_audit_events(limit=limit)}

    # --- Broker Operations ---
    @router.post("/broker/tick", response_model=BrokerTickResponse)
    async def broker_tick(request: Request) -> BrokerTickResponse:
        dispatcher = request.app.state.dispatcher
        return await dispatcher.run_tick()

    @router.post("/broker/seed")
    def seed_demo() -> dict[str, Any]:
        return broker.seed_demo_scenario()

    # --- Built-in Idempotent Demo Subscribers ---
    @router.get("/demo-subscribers/{subscriber_name}/config")
    def get_demo_config(subscriber_name: str) -> dict[str, Any]:
        with db.transaction() as conn:
            row = conn.execute(
                "SELECT fail_mode FROM demo_subscriber_configs WHERE subscriber_name = ?",
                (subscriber_name,),
            ).fetchone()
        return {"subscriber_name": subscriber_name, "fail_mode": bool(row["fail_mode"]) if row else False}

    @router.put("/demo-subscribers/{subscriber_name}/config")
    def update_demo_config(
        subscriber_name: str, body: DemoSubscriberConfigUpdate
    ) -> dict[str, Any]:
        with db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO demo_subscriber_configs (subscriber_name, fail_mode)
                VALUES (?, ?)
                ON CONFLICT(subscriber_name) DO UPDATE SET fail_mode = excluded.fail_mode
                """,
                (subscriber_name, int(body.fail_mode)),
            )
        return {"subscriber_name": subscriber_name, "fail_mode": body.fail_mode}

    @router.post("/demo-subscribers/{subscriber_name}")
    async def receive_demo_push(
        subscriber_name: str, request: Request, response: Response
    ) -> dict[str, Any]:
        raw_bytes = await request.body()
        body = DemoSubscriberPayload.model_validate_json(raw_bytes)
        message_id = str(body.message.get("message_id", ""))
        now = utcnow_iso()
        sig_header = request.headers.get("X-PubSub-Signature")

        with db.transaction() as conn:
            sub_row = conn.execute(
                "SELECT signing_secret FROM subscriptions WHERE name = ?",
                (body.subscription,),
            ).fetchone()
            secret = (
                sub_row["signing_secret"] if sub_row and sub_row["signing_secret"] else None
            ) or os.getenv("PUBSUB_PUSH_SIGNING_SECRET")
            signature_valid: int | None = None
            if secret:
                expected = (
                    "sha256="
                    + hmac.new(secret.encode("utf-8"), raw_bytes, hashlib.sha256).hexdigest()
                )
                signature_valid = 1 if (sig_header and hmac.compare_digest(sig_header, expected)) else 0

            cfg = conn.execute(
                "SELECT fail_mode FROM demo_subscriber_configs WHERE subscriber_name = ?",
                (subscriber_name,),
            ).fetchone()
            if cfg and cfg["fail_mode"]:
                conn.execute(
                    """
                    INSERT INTO demo_subscriber_logs (
                        subscriber_name, message_id, subscription_name,
                        duplicate_ignored, status_code, signature_valid, payload_json, created_at
                    ) VALUES (?, ?, ?, 0, 500, ?, ?, ?)
                    """,
                    (
                        subscriber_name,
                        message_id,
                        body.subscription,
                        signature_valid,
                        serialize_json(body.message.get("payload")),
                        now,
                    ),
                )
                response.status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
                return {
                    "status": "error",
                    "detail": f"Simulated failure in subscriber '{subscriber_name}'",
                }

            already = conn.execute(
                """
                SELECT 1 FROM demo_subscriber_logs
                WHERE subscriber_name = ? AND message_id = ?
                  AND duplicate_ignored = 0 AND status_code < 400
                """,
                (subscriber_name, message_id),
            ).fetchone()
            duplicate_ignored = 1 if already else 0

            conn.execute(
                """
                INSERT INTO demo_subscriber_logs (
                    subscriber_name, message_id, subscription_name,
                    duplicate_ignored, status_code, signature_valid, payload_json, created_at
                ) VALUES (?, ?, ?, ?, 200, ?, ?, ?)
                """,
                (
                    subscriber_name,
                    message_id,
                    body.subscription,
                    duplicate_ignored,
                    signature_valid,
                    serialize_json(body.message.get("payload")),
                    now,
                ),
            )
            count_row = conn.execute(
                """
                SELECT COUNT(*) AS cnt FROM demo_subscriber_logs
                WHERE subscriber_name = ? AND duplicate_ignored = 0 AND status_code < 400
                """,
                (subscriber_name,),
            ).fetchone()
        return {
            "status": "ok",
            "subscriber": subscriber_name,
            "message_id": message_id,
            "duplicate_ignored": bool(duplicate_ignored),
            "side_effect_count": count_row["cnt"],
        }

    @router.get("/demo-subscribers/{subscriber_name}/logs")
    def list_demo_logs(subscriber_name: str, limit: int = 50) -> dict[str, list[DemoSubscriberLogOut]]:
        with db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT * FROM demo_subscriber_logs
                WHERE subscriber_name = ?
                ORDER BY id DESC LIMIT ?
                """,
                (subscriber_name, limit),
            ).fetchall()
        logs = [
            DemoSubscriberLogOut(
                id=r["id"],
                subscriber_name=r["subscriber_name"],
                message_id=r["message_id"],
                subscription_name=r["subscription_name"],
                duplicate_ignored=bool(r["duplicate_ignored"]),
                status_code=r["status_code"],
                signature_valid=None if r["signature_valid"] is None else bool(r["signature_valid"]),
                payload=deserialize_json(r["payload_json"]),
                created_at=datetime.fromisoformat(r["created_at"]),
            )
            for r in rows
        ]
        return {"logs": logs}

    @router.delete(
        "/demo-subscribers/{subscriber_name}/logs",
        status_code=status.HTTP_204_NO_CONTENT,
    )
    def clear_demo_logs(subscriber_name: str) -> Response:
        with db.transaction() as conn:
            conn.execute(
                "DELETE FROM demo_subscriber_logs WHERE subscriber_name = ?",
                (subscriber_name,),
            )
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router
