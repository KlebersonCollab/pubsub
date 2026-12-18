export type DeliveryType = "pull" | "push";
export type PayloadType = "json" | "text" | "binary";
export type DeliveryStatus = "pending" | "in_flight" | "acked" | "dead_lettered" | "failed";

export interface Topic {
  name: string;
  description: string;
  created_at: string;
  subscription_count: number;
  message_count: number;
}

export interface Subscription {
  name: string;
  topic_name: string;
  delivery_type: DeliveryType;
  push_endpoint: string | null;
  ack_deadline_seconds: number;
  max_delivery_attempts: number;
  dead_letter_topic: string | null;
  filter_attributes: Record<string, string>;
  retry_backoff_seconds: number;
  has_signing_secret: boolean;
  created_at: string;
  pending_count: number;
  in_flight_count: number;
  acked_count: number;
  dead_lettered_count: number;
}

export interface PubSubMessage {
  message_id: string;
  topic_name: string;
  payload: unknown;
  payload_type: PayloadType;
  attributes: Record<string, string>;
  ordering_key: string | null;
  published_at: string;
}

export interface Delivery {
  delivery_id: number;
  ack_id: string | null;
  subscription_name: string;
  status: DeliveryStatus;
  delivery_attempts: number;
  ack_deadline_at: string | null;
  ordering_key?: string | null;
  updated_at?: string;
  message: PubSubMessage;
}

export interface PublishResponse {
  message_id: string;
  topic_name: string;
  published_at: string;
  fanout_count: number;
}

export interface DemoSubscriberLog {
  id: number;
  subscriber_name: string;
  message_id: string;
  subscription_name: string;
  duplicate_ignored: boolean;
  status_code: number;
  signature_valid?: boolean | null;
  payload: unknown;
  created_at: string;
}

export interface AuditEvent {
  id: number;
  event_type: "dlq_discarded" | "dlq_replayed" | string;
  topic_name: string;
  subscription_name: string | null;
  message_id: string;
  detail: string;
  created_at: string;
}

export interface ApiClient {
  client_id: string;
  name: string;
  scopes: string[];
  created_at: string;
}

export interface ApiClientCreated extends ApiClient {
  client_secret: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: "Bearer";
  expires_in: number;
}

export interface ApiUser {
  username: string;
  display_name: string;
  scopes: string[];
  created_at: string;
}

export interface AuthMe {
  authenticated: boolean;
  sub: string | null;
  subject_type: "user" | "client" | "api_key" | "anonymous";
  scopes: string[];
}
