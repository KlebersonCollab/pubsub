from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import os
import time
from typing import TYPE_CHECKING, Any

import httpx

from app.broker import PubSubBroker
from app.schemas import BrokerTickResponse

if TYPE_CHECKING:
    from app.metrics import MetricsCollector


class PushDispatcher:
    """Dispatches pending messages for push subscriptions over HTTP POST."""

    def __init__(
        self,
        broker: PubSubBroker,
        app: Any = None,
        metrics: MetricsCollector | None = None,
    ) -> None:
        self.broker = broker
        self.app = app
        self.metrics = metrics

    async def run_tick(self) -> BrokerTickResponse:
        reclaimed, requeued, dead_lettered, failed = self.broker.reclaim_expired_leases()
        push_attempted = 0
        push_acked = 0
        push_failed = 0

        push_subs = self.broker.list_push_subscriptions()
        for sub in push_subs:
            sub_name = sub["name"] or ""
            endpoint = sub["push_endpoint"] or ""
            signing_secret = sub.get("signing_secret") or os.getenv("PUBSUB_PUSH_SIGNING_SECRET")
            deliveries = self.broker.lease_deliveries(
                sub_name=sub_name, max_messages=10, expected_delivery_type="push"
            )
            for delivery in deliveries:
                push_attempted += 1
                payload = {
                    "subscription": sub_name,
                    "ack_id": delivery.ack_id,
                    "delivery_attempts": delivery.delivery_attempts,
                    "message": delivery.message.model_dump(mode="json"),
                }
                started = time.perf_counter()
                ok = await self._post_delivery(endpoint, payload, signing_secret=signing_secret)
                if self.metrics is not None:
                    self.metrics.observe_push_duration(time.perf_counter() - started)
                if ok:
                    self.broker.ack(sub_name, [delivery.ack_id])
                    push_acked += 1
                else:
                    nack_res = self.broker.nack(sub_name, [delivery.ack_id])
                    push_failed += 1
                    requeued += nack_res.requeued_count
                    dead_lettered += nack_res.dead_lettered_count
                    failed += nack_res.failed_count

        return BrokerTickResponse(
            reclaimed_count=reclaimed,
            requeued_count=requeued,
            dead_lettered_count=dead_lettered,
            failed_count=failed,
            push_attempted=push_attempted,
            push_acked=push_acked,
            push_failed=push_failed,
        )

    async def _post_delivery(
        self, endpoint: str, payload: dict[str, Any], signing_secret: str | None = None
    ) -> bool:
        raw_body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if signing_secret:
            digest = hmac.new(
                signing_secret.encode("utf-8"), raw_body, hashlib.sha256
            ).hexdigest()
            headers["X-PubSub-Signature"] = f"sha256={digest}"
        try:
            if endpoint.startswith("/") and self.app is not None:
                transport = httpx.ASGITransport(app=self.app)
                async with httpx.AsyncClient(
                    transport=transport, base_url="http://local", timeout=5.0
                ) as client:
                    resp = await client.post(endpoint, content=raw_body, headers=headers)
                    return 200 <= resp.status_code < 300
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.post(endpoint, content=raw_body, headers=headers)
                return 200 <= resp.status_code < 300
        except httpx.HTTPError:
            return False


class BrokerBackgroundWorker:
    """Periodic background loop for ack-deadline reclamation and push delivery."""

    def __init__(self, dispatcher: PushDispatcher, interval_seconds: float = 0.5) -> None:
        self.dispatcher = dispatcher
        self.interval_seconds = interval_seconds
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    def start(self) -> None:
        if self._task is None:
            self._stop_event.clear()
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task is not None:
            self._stop_event.set()
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _loop(self) -> None:
        while not self._stop_event.is_set():
            with contextlib.suppress(Exception):
                await self.dispatcher.run_tick()
            await asyncio.sleep(self.interval_seconds)
