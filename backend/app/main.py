from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware

from app.auth import ApiKeyAuthMiddleware, hash_secret
from app.broker import PubSubBroker
from app.database import Database, serialize_json, utcnow_iso
from app.events import EventHub
from app.metrics import MetricsCollector
from app.routers import create_api_router
from app.worker import BrokerBackgroundWorker, PushDispatcher


def _ensure_default_admin(db: Database) -> None:
    if os.getenv("PUBSUB_DISABLE_DEFAULT_ADMIN") == "1":
        return
    username = os.getenv("PUBSUB_ADMIN_USER", "admin").strip() or "admin"
    password = os.getenv("PUBSUB_ADMIN_PASSWORD", "admin123")
    with db.transaction() as conn:
        has_user = conn.execute("SELECT 1 FROM users LIMIT 1").fetchone()
        has_client = conn.execute("SELECT 1 FROM api_clients LIMIT 1").fetchone()
        if not has_user and not has_client:
            conn.execute(
                "INSERT INTO users (username, display_name, password_hash, scopes_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (username, "Administrador", hash_secret(password), serialize_json(["admin"]), utcnow_iso()),
            )


def create_app(
    db_path: str | None = None,
    start_background_worker: bool = True,
) -> FastAPI:
    db = Database(db_path=db_path)
    _ensure_default_admin(db)
    event_hub = EventHub()
    metrics = MetricsCollector()
    broker = PubSubBroker(db=db, event_hub=event_hub, metrics=metrics)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if start_background_worker:
            app.state.worker.start()
        try:
            yield
        finally:
            if start_background_worker:
                await app.state.worker.stop()

    app = FastAPI(
        title="Pub/Sub Messaging Broker",
        version="0.1.0",
        description="Asynchronous Pub/Sub system with Fan-out, Pull/Push, ACK/NACK, DLQ, Ordering Keys, and Idempotency.",
        lifespan=lifespan,
    )

    app.add_middleware(ApiKeyAuthMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    dispatcher = PushDispatcher(broker=broker, app=app, metrics=metrics)
    worker = BrokerBackgroundWorker(dispatcher=dispatcher, interval_seconds=0.5)
    app.state.db = db
    app.state.event_hub = event_hub
    app.state.metrics = metrics
    app.state.broker = broker
    app.state.dispatcher = dispatcher
    app.state.worker = worker

    @app.get("/metrics", include_in_schema=False)
    @app.get("/api/metrics", include_in_schema=False)
    def prometheus_metrics() -> Response:
        return Response(
            content=metrics.render_prometheus(db),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    app.include_router(create_api_router(db=db, broker=broker))
    return app


app = create_app()
