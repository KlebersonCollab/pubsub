import asyncio
import base64
from pathlib import Path

import httpx
import pytest


async def test_topic_creation_and_fan_out_to_multiple_subscriptions(
    client: httpx.AsyncClient,
) -> None:
    """AC-1: Publishing to a topic fans out independent deliveries to all subscriptions."""
    resp = await client.post("/api/topics", json={"name": "pedido-criado"})
    assert resp.status_code == 201
    assert resp.json()["name"] == "pedido-criado"

    for sub_name in ("estoque", "notificacoes", "faturamento"):
        sub_resp = await client.post(
            "/api/subscriptions",
            json={
                "name": sub_name,
                "topic_name": "pedido-criado",
                "delivery_type": "pull",
                "ack_deadline_seconds": 10,
                "max_delivery_attempts": 3,
            },
        )
        assert sub_resp.status_code == 201

    pub_resp = await client.post(
        "/api/topics/pedido-criado/publish",
        json={
            "payload": {"pedido_id": "ORD-100", "valor": 199.90},
            "attributes": {"origin": "checkout", "priority": "high"},
        },
    )
    assert pub_resp.status_code == 201
    body = pub_resp.json()
    assert body["message_id"]
    assert body["fanout_count"] == 3

    for sub_name in ("estoque", "notificacoes", "faturamento"):
        pull_resp = await client.post(
            f"/api/subscriptions/{sub_name}/pull",
            json={"max_messages": 5},
        )
        assert pull_resp.status_code == 200
        deliveries = pull_resp.json()["deliveries"]
        assert len(deliveries) == 1
        assert deliveries[0]["message"]["payload"] == {"pedido_id": "ORD-100", "valor": 199.90}
        assert deliveries[0]["message"]["attributes"] == {"origin": "checkout", "priority": "high"}


async def test_pull_and_ack_isolation_between_subscriptions(
    client: httpx.AsyncClient,
) -> None:
    """AC-2: ACKing a message in one subscription does not remove it from another."""
    await client.post("/api/topics", json={"name": "pedido-criado"})
    await client.post(
        "/api/subscriptions",
        json={"name": "estoque", "topic_name": "pedido-criado", "delivery_type": "pull"},
    )
    await client.post(
        "/api/subscriptions",
        json={"name": "notificacoes", "topic_name": "pedido-criado", "delivery_type": "pull"},
    )
    await client.post(
        "/api/topics/pedido-criado/publish",
        json={"payload": {"pedido_id": "ORD-200"}},
    )

    estoque_pull = await client.post("/api/subscriptions/estoque/pull", json={"max_messages": 5})
    ack_id = estoque_pull.json()["deliveries"][0]["ack_id"]

    ack_resp = await client.post("/api/subscriptions/estoque/ack", json={"ack_ids": [ack_id]})
    assert ack_resp.status_code == 200
    assert ack_resp.json()["acked_count"] == 1

    # Estoque has no more pending deliveries
    estoque_pull_2 = await client.post("/api/subscriptions/estoque/pull", json={"max_messages": 5})
    assert estoque_pull_2.json()["deliveries"] == []

    # Notificacoes still has its independent pending delivery
    notif_pull = await client.post("/api/subscriptions/notificacoes/pull", json={"max_messages": 5})
    assert len(notif_pull.json()["deliveries"]) == 1


async def test_binary_base64_payload_publish_and_pull(client: httpx.AsyncClient) -> None:
    """Binary payloads encoded as base64 are preserved with payload_type='binary'."""
    await client.post("/api/topics", json={"name": "bin-events"})
    await client.post(
        "/api/subscriptions",
        json={"name": "bin-sub", "topic_name": "bin-events", "delivery_type": "pull"},
    )
    raw_b64 = base64.b64encode(b"\x00\x01\x02pubsub-binary").decode("ascii")
    pub_resp = await client.post(
        "/api/topics/bin-events/publish",
        json={"payload": raw_b64, "payload_type": "binary", "attributes": {"encoding": "base64"}},
    )
    assert pub_resp.status_code == 201

    pull_resp = await client.post("/api/subscriptions/bin-sub/pull", json={"max_messages": 1})
    delivery = pull_resp.json()["deliveries"][0]
    assert delivery["message"]["payload_type"] == "binary"
    assert delivery["message"]["payload"] == raw_b64


async def test_push_delivery_and_idempotent_demo_subscriber(
    client: httpx.AsyncClient,
) -> None:
    """AC-3 & AC-7: Push subscription delivers via HTTP POST and demo subscriber is idempotent."""
    await client.post("/api/topics", json={"name": "pagamentos"})
    await client.post(
        "/api/subscriptions",
        json={
            "name": "faturamento-push",
            "topic_name": "pagamentos",
            "delivery_type": "push",
            "push_endpoint": "/api/demo-subscribers/faturamento",
        },
    )
    pub_resp = await client.post(
        "/api/topics/pagamentos/publish",
        json={"payload": {"charge_id": "CHG-1", "amount": 5000}},
    )
    message_id = pub_resp.json()["message_id"]

    # Trigger push dispatch cycle deterministically via admin tick endpoint
    tick_resp = await client.post("/api/broker/tick")
    assert tick_resp.status_code == 200
    assert tick_resp.json()["push_acked"] == 1

    # Verify demo subscriber recorded the event once
    logs_resp = await client.get("/api/demo-subscribers/faturamento/logs")
    assert logs_resp.status_code == 200
    logs = logs_resp.json()["logs"]
    assert len(logs) == 1
    assert logs[0]["message_id"] == message_id
    assert logs[0]["duplicate_ignored"] is False

    # Simulate at-least-once duplicate delivery directly to the demo subscriber
    dup_resp = await client.post(
        "/api/demo-subscribers/faturamento",
        json={
            "subscription": "faturamento-push",
            "message": {
                "message_id": message_id,
                "topic_name": "pagamentos",
                "payload": {"charge_id": "CHG-1", "amount": 5000},
                "payload_type": "json",
                "attributes": {},
            },
        },
    )
    assert dup_resp.status_code == 200
    assert dup_resp.json()["duplicate_ignored"] is True
    assert dup_resp.json()["side_effect_count"] == 1


async def test_nack_and_ack_deadline_expiration_retry(client: httpx.AsyncClient) -> None:
    """AC-4: NACK or ack_deadline expiry returns message to pending for retry."""
    await client.post("/api/topics", json={"name": "jobs"})
    await client.post(
        "/api/subscriptions",
        json={
            "name": "worker",
            "topic_name": "jobs",
            "delivery_type": "pull",
            "ack_deadline_seconds": 1,
            "max_delivery_attempts": 4,
        },
    )
    await client.post("/api/topics/jobs/publish", json={"payload": {"job": 1}})

    # First pull -> NACK
    pull1 = await client.post("/api/subscriptions/worker/pull", json={"max_messages": 1})
    d1 = pull1.json()["deliveries"][0]
    assert d1["delivery_attempts"] == 1

    nack_resp = await client.post(
        "/api/subscriptions/worker/nack",
        json={"ack_ids": [d1["ack_id"]]},
    )
    assert nack_resp.status_code == 200
    assert nack_resp.json()["requeued_count"] == 1

    # Second pull -> let ack_deadline expire without ACK
    pull2 = await client.post("/api/subscriptions/worker/pull", json={"max_messages": 1})
    d2 = pull2.json()["deliveries"][0]
    assert d2["delivery_attempts"] == 2

    await asyncio.sleep(1.15)
    tick_resp = await client.post("/api/broker/tick")
    assert tick_resp.status_code == 200
    assert tick_resp.json()["reclaimed_count"] == 1

    # Third pull -> succeeds
    pull3 = await client.post("/api/subscriptions/worker/pull", json={"max_messages": 1})
    d3 = pull3.json()["deliveries"][0]
    assert d3["delivery_attempts"] == 3


async def test_dead_letter_topic_forwarding_after_max_attempts(
    client: httpx.AsyncClient,
) -> None:
    """AC-5: Exhausting max_delivery_attempts forwards message to dead_letter_topic."""
    await client.post("/api/topics", json={"name": "pedidos"})
    await client.post("/api/topics", json={"name": "pedidos-dlq"})
    await client.post(
        "/api/subscriptions",
        json={"name": "dlq-inspector", "topic_name": "pedidos-dlq", "delivery_type": "pull"},
    )
    await client.post(
        "/api/subscriptions",
        json={
            "name": "processador",
            "topic_name": "pedidos",
            "delivery_type": "pull",
            "ack_deadline_seconds": 10,
            "max_delivery_attempts": 2,
            "dead_letter_topic": "pedidos-dlq",
        },
    )
    pub_resp = await client.post(
        "/api/topics/pedidos/publish",
        json={"payload": {"poison": True}, "attributes": {"trace": "abc"}},
    )
    orig_msg_id = pub_resp.json()["message_id"]

    # Attempt 1 -> NACK
    p1 = await client.post("/api/subscriptions/processador/pull", json={"max_messages": 1})
    await client.post(
        "/api/subscriptions/processador/nack",
        json={"ack_ids": [p1.json()["deliveries"][0]["ack_id"]]},
    )

    # Attempt 2 -> NACK -> triggers DLQ
    p2 = await client.post("/api/subscriptions/processador/pull", json={"max_messages": 1})
    nack2 = await client.post(
        "/api/subscriptions/processador/nack",
        json={"ack_ids": [p2.json()["deliveries"][0]["ack_id"]]},
    )
    assert nack2.json()["dead_lettered_count"] == 1

    # Original subscription is now empty
    p3 = await client.post("/api/subscriptions/processador/pull", json={"max_messages": 1})
    assert p3.json()["deliveries"] == []

    # DLQ received the forwarded message with metadata
    dlq_pull = await client.post("/api/subscriptions/dlq-inspector/pull", json={"max_messages": 5})
    dlq_deliveries = dlq_pull.json()["deliveries"]
    assert len(dlq_deliveries) == 1
    dlq_msg = dlq_deliveries[0]["message"]
    assert dlq_msg["payload"] == {"poison": True}
    assert dlq_msg["attributes"]["x-original-subscription"] == "processador"
    assert dlq_msg["attributes"]["x-original-message-id"] == orig_msg_id


async def test_ordering_key_head_of_line_sequentiality(client: httpx.AsyncClient) -> None:
    """AC-6: Messages with the same ordering_key deliver strictly sequentially per key."""
    await client.post("/api/topics", json={"name": "conta-eventos"})
    await client.post(
        "/api/subscriptions",
        json={"name": "ledger", "topic_name": "conta-eventos", "delivery_type": "pull"},
    )

    await client.post(
        "/api/topics/conta-eventos/publish",
        json={"payload": {"step": 1}, "ordering_key": "order-42"},
    )
    await client.post(
        "/api/topics/conta-eventos/publish",
        json={"payload": {"step": 2}, "ordering_key": "order-42"},
    )
    await client.post(
        "/api/topics/conta-eventos/publish",
        json={"payload": {"step": 1}, "ordering_key": "order-99"},
    )

    # First pull should deliver step 1 of order-42 and step 1 of order-99, holding step 2 of order-42
    pull1 = await client.post("/api/subscriptions/ledger/pull", json={"max_messages": 10})
    deliveries1 = pull1.json()["deliveries"]
    assert len(deliveries1) == 2
    keys_and_steps = [(d["message"]["ordering_key"], d["message"]["payload"]["step"]) for d in deliveries1]
    assert ("order-42", 1) in keys_and_steps
    assert ("order-99", 1) in keys_and_steps

    # ACK step 1 of order-42
    ack_42_1 = next(
        d["ack_id"] for d in deliveries1 if d["message"]["ordering_key"] == "order-42"
    )
    await client.post("/api/subscriptions/ledger/ack", json={"ack_ids": [ack_42_1]})

    # Now step 2 of order-42 becomes eligible
    pull2 = await client.post("/api/subscriptions/ledger/pull", json={"max_messages": 10})
    deliveries2 = pull2.json()["deliveries"]
    assert len(deliveries2) == 1
    assert deliveries2[0]["message"]["ordering_key"] == "order-42"
    assert deliveries2[0]["message"]["payload"]["step"] == 2


async def test_validation_errors_for_missing_topic_and_bad_subscription(
    client: httpx.AsyncClient,
) -> None:
    """AC-8: Missing topic returns 404; invalid subscription config returns 422."""
    pub_missing = await client.post("/api/topics/nao-existe/publish", json={"payload": {"x": 1}})
    assert pub_missing.status_code == 404

    bad_push = await client.post(
        "/api/topics",
        json={"name": "valid-topic"},
    )
    assert bad_push.status_code == 201

    sub_no_endpoint = await client.post(
        "/api/subscriptions",
        json={"name": "bad-push", "topic_name": "valid-topic", "delivery_type": "push"},
    )
    assert sub_no_endpoint.status_code == 422

    sub_self_dlq = await client.post(
        "/api/subscriptions",
        json={
            "name": "self-dlq",
            "topic_name": "valid-topic",
            "delivery_type": "pull",
            "dead_letter_topic": "valid-topic",
        },
    )
    assert sub_self_dlq.status_code == 422


async def test_topic_and_subscription_update_and_delete(client: httpx.AsyncClient) -> None:
    """AC-9: Topics and Subscriptions can be updated via PATCH and removed via DELETE."""
    await client.post("/api/topics", json={"name": "eventos", "description": "Inicial"})
    await client.post("/api/topics", json={"name": "eventos-dlq", "description": "DLQ"})

    patch_topic = await client.patch(
        "/api/topics/eventos",
        json={"description": "Eventos atualizados"},
    )
    assert patch_topic.status_code == 200
    assert patch_topic.json()["description"] == "Eventos atualizados"

    await client.post(
        "/api/subscriptions",
        json={
            "name": "worker-sub",
            "topic_name": "eventos",
            "delivery_type": "pull",
            "ack_deadline_seconds": 10,
            "max_delivery_attempts": 3,
        },
    )

    # Invalid update: push without push_endpoint -> 422
    bad_patch = await client.patch(
        "/api/subscriptions/worker-sub",
        json={"delivery_type": "push"},
    )
    assert bad_patch.status_code == 422

    # Valid update: switch to push with endpoint, update deadline, max attempts, and DLQ
    patch_sub = await client.patch(
        "/api/subscriptions/worker-sub",
        json={
            "delivery_type": "push",
            "push_endpoint": "/api/demo-subscribers/notificacoes",
            "ack_deadline_seconds": 25,
            "max_delivery_attempts": 6,
            "dead_letter_topic": "eventos-dlq",
        },
    )
    assert patch_sub.status_code == 200
    updated = patch_sub.json()
    assert updated["delivery_type"] == "push"
    assert updated["push_endpoint"] == "/api/demo-subscribers/notificacoes"
    assert updated["ack_deadline_seconds"] == 25
    assert updated["max_delivery_attempts"] == 6
    assert updated["dead_letter_topic"] == "eventos-dlq"

    # Delete subscription and topic
    del_sub = await client.delete("/api/subscriptions/worker-sub")
    assert del_sub.status_code == 204
    subs_after = await client.get("/api/subscriptions")
    assert subs_after.json() == []

    del_topic = await client.delete("/api/topics/eventos")
    assert del_topic.status_code == 204
    topics_after = await client.get("/api/topics")
    assert [t["name"] for t in topics_after.json()] == ["eventos-dlq"]


async def test_dlq_replay_and_discard(client: httpx.AsyncClient) -> None:
    """DLQ messages can be replayed back to the source topic or discarded."""
    await client.post("/api/topics", json={"name": "pedidos"})
    await client.post("/api/topics", json={"name": "pedidos-dlq"})
    await client.post(
        "/api/subscriptions",
        json={
            "name": "worker",
            "topic_name": "pedidos",
            "delivery_type": "pull",
            "max_delivery_attempts": 1,
            "dead_letter_topic": "pedidos-dlq",
        },
    )

    await client.post("/api/topics/pedidos/publish", json={"payload": {"id": 1}})
    p1 = await client.post("/api/subscriptions/worker/pull", json={"max_messages": 1})
    await client.post(
        "/api/subscriptions/worker/nack",
        json={"ack_ids": [p1.json()["deliveries"][0]["ack_id"]]},
    )

    dlq_msgs = (await client.get("/api/topics/pedidos-dlq/messages")).json()
    assert len(dlq_msgs) == 1
    dlq_msg_id = dlq_msgs[0]["message_id"]

    # Replay back to original topic 'pedidos'
    replay_resp = await client.post(
        f"/api/topics/pedidos-dlq/messages/{dlq_msg_id}/replay",
        json={},
    )
    assert replay_resp.status_code == 201
    assert replay_resp.json()["topic_name"] == "pedidos"
    assert replay_resp.json()["fanout_count"] == 1

    # DLQ is now empty after replay
    assert (await client.get("/api/topics/pedidos-dlq/messages")).json() == []

    # Worker receives the replayed message
    p2 = await client.post("/api/subscriptions/worker/pull", json={"max_messages": 1})
    assert len(p2.json()["deliveries"]) == 1
    assert p2.json()["deliveries"][0]["message"]["attributes"]["x-replayed-from"] == "pedidos-dlq"

    # NACK again to send to DLQ, then discard it via DELETE
    await client.post(
        "/api/subscriptions/worker/nack",
        json={"ack_ids": [p2.json()["deliveries"][0]["ack_id"]]},
    )
    dlq_msgs_2 = (await client.get("/api/topics/pedidos-dlq/messages")).json()
    assert len(dlq_msgs_2) == 1
    del_resp = await client.delete(
        f"/api/topics/pedidos-dlq/messages/{dlq_msgs_2[0]['message_id']}"
    )
    assert del_resp.status_code == 204
    assert (await client.get("/api/topics/pedidos-dlq/messages")).json() == []

    # Audit events must record both dlq_replayed and dlq_discarded
    audit_resp = await client.get("/api/audit-events")
    assert audit_resp.status_code == 200
    event_types = [e["event_type"] for e in audit_resp.json()["events"]]
    assert "dlq_discarded" in event_types
    assert "dlq_replayed" in event_types


async def test_exponential_backoff_delays_redelivery(client: httpx.AsyncClient) -> None:
    """AC-10: NACK with retry_backoff_seconds > 0 delays redelivery until next_retry_at."""
    await client.post("/api/topics", json={"name": "backoff-topic"})
    await client.post(
        "/api/subscriptions",
        json={
            "name": "backoff-sub",
            "topic_name": "backoff-topic",
            "delivery_type": "pull",
            "retry_backoff_seconds": 2,
            "max_delivery_attempts": 3,
        },
    )
    await client.post("/api/topics/backoff-topic/publish", json={"payload": {"n": 1}})

    p1 = await client.post("/api/subscriptions/backoff-sub/pull", json={"max_messages": 1})
    ack_id = p1.json()["deliveries"][0]["ack_id"]
    await client.post("/api/subscriptions/backoff-sub/nack", json={"ack_ids": [ack_id]})

    # Immediately pulling again should return 0 messages because of backoff
    p2 = await client.post("/api/subscriptions/backoff-sub/pull", json={"max_messages": 1})
    assert p2.json()["deliveries"] == []


async def test_attribute_filtering_on_subscription(client: httpx.AsyncClient) -> None:
    """AC-11: Subscriptions with filter_attributes only receive matching messages."""
    await client.post("/api/topics", json={"name": "orders"})
    await client.post(
        "/api/subscriptions",
        json={
            "name": "vip-only",
            "topic_name": "orders",
            "delivery_type": "pull",
            "filter_attributes": {"tier": "vip", "region": "br"},
        },
    )
    await client.post(
        "/api/subscriptions",
        json={"name": "all-orders", "topic_name": "orders", "delivery_type": "pull"},
    )

    # Non-matching message
    pub1 = await client.post(
        "/api/topics/orders/publish",
        json={"payload": {"id": 1}, "attributes": {"tier": "free", "region": "br"}},
    )
    assert pub1.json()["fanout_count"] == 1

    # Matching message
    pub2 = await client.post(
        "/api/topics/orders/publish",
        json={"payload": {"id": 2}, "attributes": {"tier": "vip", "region": "br", "extra": "ok"}},
    )
    assert pub2.json()["fanout_count"] == 2

    vip_pull = await client.post("/api/subscriptions/vip-only/pull", json={"max_messages": 10})
    deliveries = vip_pull.json()["deliveries"]
    assert len(deliveries) == 1
    assert deliveries[0]["message"]["payload"] == {"id": 2}


async def test_push_ssrf_block_and_hmac_signature(client: httpx.AsyncClient) -> None:
    """AC-12: Metadata SSRF endpoints are rejected with 422; valid push includes HMAC signature."""
    await client.post("/api/topics", json={"name": "sec-topic"})

    ssrf_sub = await client.post(
        "/api/subscriptions",
        json={
            "name": "ssrf-sub",
            "topic_name": "sec-topic",
            "delivery_type": "push",
            "push_endpoint": "http://169.254.169.254/latest/meta-data/",
        },
    )
    assert ssrf_sub.status_code == 422

    ok_sub = await client.post(
        "/api/subscriptions",
        json={
            "name": "signed-sub",
            "topic_name": "sec-topic",
            "delivery_type": "push",
            "push_endpoint": "/api/demo-subscribers/notificacoes",
            "signing_secret": "super-secret-key",
        },
    )
    assert ok_sub.status_code == 201

    await client.post("/api/topics/sec-topic/publish", json={"payload": {"secure": True}})
    tick = await client.post("/api/broker/tick")
    assert tick.json()["push_acked"] == 1

    logs = (await client.get("/api/demo-subscribers/notificacoes/logs")).json()["logs"]
    assert len(logs) == 1
    assert logs[0]["signature_valid"] is True


async def test_database_url_sqlite_and_postgres_dialect() -> None:
    """AC-13: Database adapter supports SQLite URLs and translates SQL placeholders for PostgreSQL."""
    from app.database import Database, translate_sql_for_postgres

    sql = "SELECT * FROM topics WHERE name = ? AND description = ?"
    assert translate_sql_for_postgres(sql) == "SELECT * FROM topics WHERE name = %s AND description = %s"

    mem_db = Database(db_path="sqlite:///:memory:")
    assert mem_db.dialect == "sqlite"


async def test_api_key_auth_protection(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When PUBSUB_API_KEY is set, protected /api/* routes require X-API-Key or Bearer token."""
    monkeypatch.setenv("PUBSUB_API_KEY", "secret-token-123")

    health = await client.get("/api/health")
    assert health.status_code == 200

    auth_status = await client.get("/api/auth/status")
    assert auth_status.json() == {"auth_required": True}

    unauth = await client.get("/api/topics")
    assert unauth.status_code == 401

    wrong = await client.get("/api/topics", headers={"X-API-Key": "wrong"})
    assert wrong.status_code == 401

    ok_x_key = await client.get("/api/topics", headers={"X-API-Key": "secret-token-123"})
    assert ok_x_key.status_code == 200

    ok_bearer = await client.get(
        "/api/topics", headers={"Authorization": "Bearer secret-token-123"}
    )
    assert ok_bearer.status_code == 200


async def test_client_credentials_oauth_token_and_revocation(
    client: httpx.AsyncClient,
) -> None:
    """Creating an API client enables auth and issues signed Bearer tokens via /api/auth/token."""
    create_resp = await client.post(
        "/api/auth/clients",
        json={"client_id": "checkout-svc", "name": "Checkout Service"},
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["client_id"] == "checkout-svc"
    assert created["client_secret"]

    # Now auth is required even without PUBSUB_API_KEY
    assert (await client.get("/api/auth/status")).json() == {"auth_required": True}
    assert (await client.get("/api/topics")).status_code == 401

    # Wrong secret -> 401
    bad_tok = await client.post(
        "/api/auth/token",
        json={"client_id": "checkout-svc", "client_secret": "wrong-secret"},
    )
    assert bad_tok.status_code == 401

    # Valid client_id + client_secret -> Bearer token
    tok_resp = await client.post(
        "/api/auth/token",
        json={"client_id": "checkout-svc", "client_secret": created["client_secret"]},
    )
    assert tok_resp.status_code == 200
    token_data = tok_resp.json()
    assert token_data["token_type"] == "Bearer"
    access_token = token_data["access_token"]

    # Use Bearer token on protected route
    ok_topics = await client.get(
        "/api/topics", headers={"Authorization": f"Bearer {access_token}"}
    )
    assert ok_topics.status_code == 200

    # List clients does not expose client_secret
    clients_list = (
        await client.get("/api/auth/clients", headers={"Authorization": f"Bearer {access_token}"})
    ).json()
    assert len(clients_list) == 1
    assert "client_secret" not in clients_list[0]

    # Revoke client -> token is rejected (or auth no longer has clients)
    del_resp = await client.delete(
        "/api/auth/clients/checkout-svc",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert del_resp.status_code == 204
    assert (await client.get("/api/auth/status")).json() == {"auth_required": False}


async def test_default_admin_protects_routes_out_of_the_box(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Out of the box, default admin user is created and /api/* routes require authentication."""
    from app.main import create_app

    monkeypatch.delenv("PUBSUB_DISABLE_DEFAULT_ADMIN", raising=False)
    app = create_app(db_path=str(tmp_path / "default_auth.db"), start_background_worker=False)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as ac:
        assert (await ac.get("/api/auth/status")).json() == {"auth_required": True}
        assert (await ac.get("/api/topics")).status_code == 401

        login = await ac.post(
            "/api/auth/login", json={"username": "admin", "password": "admin123"}
        )
        assert login.status_code == 200
        tok = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {tok}"}
        assert (await ac.get("/api/topics", headers=headers)).status_code == 200

        # Seed demo scenario and publish a message -> PushDispatcher must deliver to demo subscriber
        assert (await ac.post("/api/broker/seed", headers=headers)).status_code == 200
        assert (
            await ac.post("/api/topics/pedido-criado/publish", json={"payload": {"ok": 1}}, headers=headers)
        ).status_code == 201
        tick = await ac.post("/api/broker/tick", headers=headers)
        assert tick.json()["push_acked"] == 2
        logs = (await ac.get("/api/demo-subscribers/faturamento/logs", headers=headers)).json()["logs"]
        assert len(logs) == 1


async def test_client_scopes_rbac_per_topic_and_subscription(
    client: httpx.AsyncClient,
) -> None:
    """Clients with scoped roles are restricted to their allowed topics and subscriptions (403 otherwise)."""
    await client.post("/api/topics", json={"name": "pedidos"})
    await client.post("/api/topics", json={"name": "pagamentos"})
    await client.post(
        "/api/subscriptions",
        json={"name": "worker-a", "topic_name": "pedidos", "delivery_type": "pull"},
    )
    await client.post(
        "/api/subscriptions",
        json={"name": "worker-b", "topic_name": "pagamentos", "delivery_type": "pull"},
    )

    # Create admin client first, then restricted client
    admin_res = await client.post(
        "/api/auth/clients",
        json={"client_id": "root-admin", "name": "Admin", "scopes": ["admin"]},
    )
    admin_tok = (
        await client.post(
            "/api/auth/token",
            json={"client_id": "root-admin", "client_secret": admin_res.json()["client_secret"]},
        )
    ).json()["access_token"]

    scoped_res = await client.post(
        "/api/auth/clients",
        json={
            "client_id": "orders-worker",
            "name": "Orders Worker",
            "scopes": ["topic:publish:pedidos", "sub:consume:worker-a"],
        },
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert scoped_res.status_code == 201
    scoped_tok = (
        await client.post(
            "/api/auth/token",
            json={
                "client_id": "orders-worker",
                "client_secret": scoped_res.json()["client_secret"],
            },
        )
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {scoped_tok}"}

    # Allowed topic publish -> 201; forbidden topic publish -> 403
    assert (
        await client.post("/api/topics/pedidos/publish", json={"payload": {"ok": 1}}, headers=headers)
    ).status_code == 201
    assert (
        await client.post("/api/topics/pagamentos/publish", json={"payload": {"no": 1}}, headers=headers)
    ).status_code == 403

    # Allowed subscription pull -> 200; forbidden subscription pull -> 403
    assert (
        await client.post("/api/subscriptions/worker-a/pull", json={"max_messages": 1}, headers=headers)
    ).status_code == 200
    assert (
        await client.post("/api/subscriptions/worker-b/pull", json={"max_messages": 1}, headers=headers)
    ).status_code == 403

    # Restricted client cannot create other clients -> 403
    assert (
        await client.post(
            "/api/auth/clients",
            json={"client_id": "hacker", "name": "Hacker"},
            headers=headers,
        )
    ).status_code == 403

    # Admin can update client scopes to include new topic
    patch_client = await client.patch(
        "/api/auth/clients/orders-worker",
        json={"scopes": ["topic:publish:pedidos", "topic:publish:pagamentos"]},
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert patch_client.status_code == 200
    assert "topic:publish:pagamentos" in patch_client.json()["scopes"]


async def test_user_login_rbac_and_management(client: httpx.AsyncClient) -> None:
    """Users can be created with password + scopes, authenticate via /api/auth/login, and enforce RBAC."""
    await client.post("/api/topics", json={"name": "pedidos"})
    await client.post("/api/topics", json={"name": "pagamentos"})

    # Create first admin user
    admin_res = await client.post(
        "/api/auth/users",
        json={
            "username": "kleber",
            "display_name": "Kleber Admin",
            "password": "secret-password-123",
            "scopes": ["admin"],
        },
    )
    assert admin_res.status_code == 201
    assert (await client.get("/api/auth/status")).json() == {"auth_required": True}

    # Login with wrong password -> 401
    bad_login = await client.post(
        "/api/auth/login",
        json={"username": "kleber", "password": "wrong"},
    )
    assert bad_login.status_code == 401

    # Login as admin
    admin_login = await client.post(
        "/api/auth/login",
        json={"username": "kleber", "password": "secret-password-123"},
    )
    assert admin_login.status_code == 200
    admin_tok = admin_login.json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_tok}"}

    me = await client.get("/api/auth/me", headers=admin_headers)
    assert me.status_code == 200
    assert me.json()["sub"] == "kleber"
    assert me.json()["subject_type"] == "user"

    # Admin creates a restricted operator user
    op_res = await client.post(
        "/api/auth/users",
        json={
            "username": "operador",
            "display_name": "Operador Pedidos",
            "password": "op-password-123",
            "scopes": ["topic:publish:pedidos"],
        },
        headers=admin_headers,
    )
    assert op_res.status_code == 201

    op_tok = (
        await client.post(
            "/api/auth/login",
            json={"username": "operador", "password": "op-password-123"},
        )
    ).json()["access_token"]
    op_headers = {"Authorization": f"Bearer {op_tok}"}

    assert (
        await client.post("/api/topics/pedidos/publish", json={"payload": {"ok": 1}}, headers=op_headers)
    ).status_code == 201
    assert (
        await client.post("/api/topics/pagamentos/publish", json={"payload": {"no": 1}}, headers=op_headers)
    ).status_code == 403

    # Update and delete user as admin
    patch_op = await client.patch(
        "/api/auth/users/operador",
        json={"scopes": ["topic:publish:pedidos", "topic:publish:pagamentos"]},
        headers=admin_headers,
    )
    assert patch_op.status_code == 200
    assert "topic:publish:pagamentos" in patch_op.json()["scopes"]

    assert (
        await client.delete("/api/auth/users/operador", headers=admin_headers)
    ).status_code == 204
    assert (
        await client.delete("/api/auth/users/kleber", headers=admin_headers)
    ).status_code == 204
    assert (await client.get("/api/auth/status")).json() == {"auth_required": False}


async def test_prometheus_metrics_and_dlq_export(client: httpx.AsyncClient) -> None:
    """Prometheus /metrics exposes broker gauges/histograms and DLQ messages export as JSON and CSV."""
    await client.post("/api/broker/seed")
    await client.post(
        "/api/topics/pedido-criado/publish",
        json={"payload": {"pedido_id": "P-99"}, "ordering_key": "k1"},
    )
    await client.post("/api/broker/tick")

    # Force a message into DLQ via 3 NACKs on estoque
    for _ in range(3):
        pull = await client.post("/api/subscriptions/estoque/pull", json={"max_messages": 1})
        ack_id = pull.json()["deliveries"][0]["ack_id"]
        await client.post("/api/subscriptions/estoque/nack", json={"ack_ids": [ack_id]})

    metrics_resp = await client.get("/metrics")
    assert metrics_resp.status_code == 200
    assert (await client.get("/api/metrics")).status_code == 200
    assert "text/plain" in metrics_resp.headers["content-type"]
    text = metrics_resp.text
    assert "pubsub_messages_published_total" in text
    assert 'pubsub_deliveries_status_total{status="in_flight"}' in text
    assert "pubsub_dlq_messages_total 1" in text
    assert "pubsub_push_delivery_duration_seconds_count 2" in text

    json_export = await client.get("/api/topics/pedido-dlq/messages/export?format=json")
    assert json_export.status_code == 200
    assert "attachment" in json_export.headers["content-disposition"]
    assert len(json_export.json()) == 1

    csv_export = await client.get("/api/topics/pedido-dlq/messages/export?format=csv")
    assert csv_export.status_code == 200
    assert "text/csv" in csv_export.headers["content-type"]
    assert "message_id,topic_name,published_at,ordering_key,payload,attributes" in csv_export.text
    assert "P-99" in csv_export.text
