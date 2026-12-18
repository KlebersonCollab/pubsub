from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, model_validator

SLUG_PATTERN = r"^[a-zA-Z0-9._-]+$"
BLOCKED_METADATA_HOSTS = {
    "169.254.169.254",
    "metadata.google.internal",
    "100.100.100.200",
}

DeliveryType = Literal["pull", "push"]
PayloadType = Literal["json", "text", "binary"]
DeliveryStatus = Literal["pending", "in_flight", "acked", "dead_lettered", "failed"]


class TopicCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120, pattern=SLUG_PATTERN)
    description: str = Field(default="", max_length=500)


class TopicUpdate(BaseModel):
    description: str = Field(..., max_length=500)


class TopicOut(BaseModel):
    name: str
    description: str
    created_at: datetime
    subscription_count: int = 0
    message_count: int = 0


def validate_subscription_config(
    delivery_type: DeliveryType,
    push_endpoint: str | None,
    dead_letter_topic: str | None,
    topic_name: str,
) -> None:
    if delivery_type == "push":
        if not push_endpoint or not push_endpoint.startswith(("http://", "https://", "/")):
            raise ValueError(
                "push_endpoint is required for push subscriptions and must start with http://, https://, or /"
            )
        if not push_endpoint.startswith("/"):
            parsed = urlparse(push_endpoint)
            host = (parsed.hostname or "").lower()
            if not host or host in BLOCKED_METADATA_HOSTS:
                raise ValueError(f"push_endpoint host '{host}' is blocked for security reasons")
    if dead_letter_topic and dead_letter_topic == topic_name:
        raise ValueError("dead_letter_topic cannot be the same as topic_name")


class SubscriptionCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120, pattern=SLUG_PATTERN)
    topic_name: str = Field(..., min_length=1, max_length=120, pattern=SLUG_PATTERN)
    delivery_type: DeliveryType = "pull"
    push_endpoint: str | None = Field(default=None, max_length=500)
    ack_deadline_seconds: int = Field(default=10, ge=1, le=600)
    max_delivery_attempts: int = Field(default=5, ge=1, le=100)
    dead_letter_topic: str | None = Field(default=None, max_length=120, pattern=SLUG_PATTERN)
    filter_attributes: dict[str, str] = Field(default_factory=dict)
    retry_backoff_seconds: int = Field(default=0, ge=0, le=300)
    signing_secret: str | None = Field(default=None, max_length=256)

    @model_validator(mode="after")
    def validate_delivery_and_dlq(self) -> SubscriptionCreate:
        validate_subscription_config(
            self.delivery_type, self.push_endpoint, self.dead_letter_topic, self.topic_name
        )
        return self


class SubscriptionUpdate(BaseModel):
    delivery_type: DeliveryType | None = None
    push_endpoint: str | None = Field(default=None, max_length=500)
    ack_deadline_seconds: int | None = Field(default=None, ge=1, le=600)
    max_delivery_attempts: int | None = Field(default=None, ge=1, le=100)
    dead_letter_topic: str | None = Field(default=None, max_length=120, pattern=SLUG_PATTERN)
    filter_attributes: dict[str, str] | None = None
    retry_backoff_seconds: int | None = Field(default=None, ge=0, le=300)
    signing_secret: str | None = Field(default=None, max_length=256)


class SubscriptionOut(BaseModel):
    name: str
    topic_name: str
    delivery_type: DeliveryType
    push_endpoint: str | None
    ack_deadline_seconds: int
    max_delivery_attempts: int
    dead_letter_topic: str | None
    filter_attributes: dict[str, str] = Field(default_factory=dict)
    retry_backoff_seconds: int = 0
    has_signing_secret: bool = False
    created_at: datetime
    pending_count: int = 0
    in_flight_count: int = 0
    acked_count: int = 0
    dead_lettered_count: int = 0


class PublishRequest(BaseModel):
    payload: Any
    payload_type: PayloadType = "json"
    attributes: dict[str, str] = Field(default_factory=dict)
    ordering_key: str | None = Field(default=None, max_length=120)


class ReplayRequest(BaseModel):
    target_topic: str | None = Field(default=None, max_length=120, pattern=SLUG_PATTERN)


class PublishResponse(BaseModel):
    message_id: str
    topic_name: str
    published_at: datetime
    fanout_count: int


class MessageOut(BaseModel):
    message_id: str
    topic_name: str
    payload: Any
    payload_type: PayloadType
    attributes: dict[str, str]
    ordering_key: str | None
    published_at: datetime


class PullRequest(BaseModel):
    max_messages: int = Field(default=10, ge=1, le=100)


class DeliveryOut(BaseModel):
    delivery_id: int
    ack_id: str
    subscription_name: str
    status: DeliveryStatus
    delivery_attempts: int
    ack_deadline_at: datetime | None
    message: MessageOut


class PullResponse(BaseModel):
    deliveries: list[DeliveryOut]


class AckRequest(BaseModel):
    ack_ids: list[str] = Field(..., min_length=1)


class AckResponse(BaseModel):
    acked_count: int


class NackResponse(BaseModel):
    requeued_count: int
    dead_lettered_count: int
    failed_count: int


class BrokerTickResponse(BaseModel):
    reclaimed_count: int
    requeued_count: int
    dead_lettered_count: int
    failed_count: int
    push_attempted: int
    push_acked: int
    push_failed: int


class DemoSubscriberPayload(BaseModel):
    subscription: str
    message: dict[str, Any]


class DemoSubscriberLogOut(BaseModel):
    id: int
    subscriber_name: str
    message_id: str
    subscription_name: str
    duplicate_ignored: bool
    status_code: int
    signature_valid: bool | None = None
    payload: Any
    created_at: datetime


class DemoSubscriberConfigUpdate(BaseModel):
    fail_mode: bool = False


class ClientCreate(BaseModel):
    client_id: str = Field(..., min_length=1, max_length=120, pattern=SLUG_PATTERN)
    name: str = Field(..., min_length=1, max_length=120)
    scopes: list[str] = Field(default_factory=lambda: ["admin"])


class ClientUpdate(BaseModel):
    scopes: list[str] = Field(..., min_length=1)


class ClientOut(BaseModel):
    client_id: str
    name: str
    scopes: list[str] = Field(default_factory=lambda: ["admin"])
    created_at: datetime


class ClientCreatedOut(ClientOut):
    client_secret: str


class TokenRequest(BaseModel):
    client_id: str = Field(..., min_length=1, max_length=120)
    client_secret: str = Field(..., min_length=1, max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["Bearer"] = "Bearer"
    expires_in: int


class UserCreate(BaseModel):
    username: str = Field(..., min_length=1, max_length=120, pattern=SLUG_PATTERN)
    display_name: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=4, max_length=256)
    scopes: list[str] = Field(default_factory=lambda: ["admin"])


class UserUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    password: str | None = Field(default=None, min_length=4, max_length=256)
    scopes: list[str] | None = None


class UserOut(BaseModel):
    username: str
    display_name: str
    scopes: list[str] = Field(default_factory=lambda: ["admin"])
    created_at: datetime


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=1, max_length=256)


class AuthMeOut(BaseModel):
    authenticated: bool
    sub: str | None = None
    subject_type: Literal["user", "client", "api_key", "anonymous"] = "anonymous"
    scopes: list[str] = Field(default_factory=list)
