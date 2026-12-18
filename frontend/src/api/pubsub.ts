import type {
  ApiClient,
  ApiClientCreated,
  ApiUser,
  AuditEvent,
  AuthMe,
  Delivery,
  DeliveryType,
  DemoSubscriberLog,
  PayloadType,
  PubSubMessage,
  PublishResponse,
  Subscription,
  TokenResponse,
  Topic,
} from "../types/pubsub";

const API_KEY_STORAGE = "pubsub-api-key";

export function getStoredApiKey(): string {
  return window.localStorage.getItem(API_KEY_STORAGE) ?? "";
}

export function setStoredApiKey(key: string): void {
  const trimmed = key.trim();
  if (trimmed) {
    window.localStorage.setItem(API_KEY_STORAGE, trimmed);
  } else {
    window.localStorage.removeItem(API_KEY_STORAGE);
  }
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const apiKey = getStoredApiKey();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(apiKey ? { Authorization: `Bearer ${apiKey}` } : {}),
    ...((options?.headers as Record<string, string>) ?? {}),
  };
  const res = await fetch(path, {
    ...options,
    headers,
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      detail = body.detail ? JSON.stringify(body.detail) : detail;
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const pubsubApi = {
  getMetricsText: async (): Promise<string> => {
    const res = await fetch("/api/metrics");
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    return await res.text();
  },
  getAuthStatus: () => request<{ auth_required: boolean }>("/api/auth/status"),
  getAuthMe: () => request<AuthMe>("/api/auth/me"),
  loginUser: (username: string, password: string) =>
    request<TokenResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  listUsers: () => request<ApiUser[]>("/api/auth/users"),
  createUser: (input: {
    username: string;
    display_name: string;
    password: string;
    scopes: string[];
  }) =>
    request<ApiUser>("/api/auth/users", {
      method: "POST",
      body: JSON.stringify(input),
    }),
  updateUser: (username: string, scopes: string[]) =>
    request<ApiUser>(`/api/auth/users/${encodeURIComponent(username)}`, {
      method: "PATCH",
      body: JSON.stringify({ scopes }),
    }),
  deleteUser: (username: string) =>
    request<void>(`/api/auth/users/${encodeURIComponent(username)}`, { method: "DELETE" }),
  issueToken: (clientId: string, clientSecret: string) =>
    request<TokenResponse>("/api/auth/token", {
      method: "POST",
      body: JSON.stringify({ client_id: clientId, client_secret: clientSecret }),
    }),
  listClients: () => request<ApiClient[]>("/api/auth/clients"),
  createClient: (clientId: string, name: string, scopes: string[] = ["admin"]) =>
    request<ApiClientCreated>("/api/auth/clients", {
      method: "POST",
      body: JSON.stringify({ client_id: clientId, name, scopes }),
    }),
  updateClient: (clientId: string, scopes: string[]) =>
    request<ApiClient>(`/api/auth/clients/${encodeURIComponent(clientId)}`, {
      method: "PATCH",
      body: JSON.stringify({ scopes }),
    }),
  deleteClient: (clientId: string) =>
    request<void>(`/api/auth/clients/${encodeURIComponent(clientId)}`, { method: "DELETE" }),
  seedDemo: () => request<{ created_topics: string[]; created_subscriptions: string[] }>("/api/broker/seed", { method: "POST" }),
  tickBroker: () => request<Record<string, number>>("/api/broker/tick", { method: "POST" }),

  listTopics: () => request<Topic[]>("/api/topics"),
  createTopic: (name: string, description = "") =>
    request<Topic>("/api/topics", {
      method: "POST",
      body: JSON.stringify({ name, description }),
    }),
  updateTopic: (name: string, description: string) =>
    request<Topic>(`/api/topics/${encodeURIComponent(name)}`, {
      method: "PATCH",
      body: JSON.stringify({ description }),
    }),
  deleteTopic: (name: string) => request<void>(`/api/topics/${encodeURIComponent(name)}`, { method: "DELETE" }),

  publish: (
    topicName: string,
    payload: unknown,
    payloadType: PayloadType,
    attributes: Record<string, string>,
    orderingKey: string | null,
  ) =>
    request<PublishResponse>(`/api/topics/${encodeURIComponent(topicName)}/publish`, {
      method: "POST",
      body: JSON.stringify({
        payload,
        payload_type: payloadType,
        attributes,
        ordering_key: orderingKey || null,
      }),
    }),

  listTopicMessages: (topicName: string) =>
    request<PubSubMessage[]>(`/api/topics/${encodeURIComponent(topicName)}/messages`),

  exportTopicMessages: async (topicName: string, format: "json" | "csv"): Promise<void> => {
    const apiKey = getStoredApiKey();
    const res = await fetch(
      `/api/topics/${encodeURIComponent(topicName)}/messages/export?format=${format}`,
      {
        headers: apiKey ? { Authorization: `Bearer ${apiKey}` } : {},
      },
    );
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${topicName}-messages.${format}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  deleteTopicMessage: (topicName: string, messageId: string) =>
    request<void>(
      `/api/topics/${encodeURIComponent(topicName)}/messages/${encodeURIComponent(messageId)}`,
      { method: "DELETE" },
    ),

  replayDlqMessage: (dlqTopic: string, messageId: string, targetTopic?: string | null) =>
    request<PublishResponse>(
      `/api/topics/${encodeURIComponent(dlqTopic)}/messages/${encodeURIComponent(messageId)}/replay`,
      {
        method: "POST",
        body: JSON.stringify({ target_topic: targetTopic || null }),
      },
    ),

  listSubscriptions: () => request<Subscription[]>("/api/subscriptions"),
  createSubscription: (input: {
    name: string;
    topic_name: string;
    delivery_type: DeliveryType;
    push_endpoint: string | null;
    ack_deadline_seconds: number;
    max_delivery_attempts: number;
    dead_letter_topic: string | null;
    filter_attributes?: Record<string, string>;
    retry_backoff_seconds?: number;
    signing_secret?: string | null;
  }) =>
    request<Subscription>("/api/subscriptions", {
      method: "POST",
      body: JSON.stringify(input),
    }),
  updateSubscription: (
    name: string,
    input: {
      delivery_type: DeliveryType;
      push_endpoint: string | null;
      ack_deadline_seconds: number;
      max_delivery_attempts: number;
      dead_letter_topic: string | null;
      filter_attributes?: Record<string, string>;
      retry_backoff_seconds?: number;
      signing_secret?: string | null;
    },
  ) =>
    request<Subscription>(`/api/subscriptions/${encodeURIComponent(name)}`, {
      method: "PATCH",
      body: JSON.stringify(input),
    }),
  deleteSubscription: (name: string) =>
    request<void>(`/api/subscriptions/${encodeURIComponent(name)}`, { method: "DELETE" }),

  pull: (subName: string, maxMessages = 5) =>
    request<{ deliveries: Delivery[] }>(`/api/subscriptions/${encodeURIComponent(subName)}/pull`, {
      method: "POST",
      body: JSON.stringify({ max_messages: maxMessages }),
    }),

  ack: (subName: string, ackIds: string[]) =>
    request<{ acked_count: number }>(`/api/subscriptions/${encodeURIComponent(subName)}/ack`, {
      method: "POST",
      body: JSON.stringify({ ack_ids: ackIds }),
    }),

  nack: (subName: string, ackIds: string[]) =>
    request<{ requeued_count: number; dead_lettered_count: number; failed_count: number }>(
      `/api/subscriptions/${encodeURIComponent(subName)}/nack`,
      {
        method: "POST",
        body: JSON.stringify({ ack_ids: ackIds }),
      },
    ),

  listDeliveries: (subscriptionName?: string) => {
    const qs = subscriptionName ? `?subscription_name=${encodeURIComponent(subscriptionName)}` : "";
    return request<{ deliveries: Delivery[] }>(`/api/deliveries${qs}`);
  },

  listAuditEvents: (limit = 50) =>
    request<{ events: AuditEvent[] }>(`/api/audit-events?limit=${limit}`),

  getDemoConfig: (subscriberName: string) =>
    request<{ subscriber_name: string; fail_mode: boolean }>(
      `/api/demo-subscribers/${encodeURIComponent(subscriberName)}/config`,
    ),

  setDemoConfig: (subscriberName: string, failMode: boolean) =>
    request<{ subscriber_name: string; fail_mode: boolean }>(
      `/api/demo-subscribers/${encodeURIComponent(subscriberName)}/config`,
      {
        method: "PUT",
        body: JSON.stringify({ fail_mode: failMode }),
      },
    ),

  getDemoLogs: (subscriberName: string) =>
    request<{ logs: DemoSubscriberLog[] }>(
      `/api/demo-subscribers/${encodeURIComponent(subscriberName)}/logs`,
    ),

  clearDemoLogs: (subscriberName: string) =>
    request<void>(`/api/demo-subscribers/${encodeURIComponent(subscriberName)}/logs`, {
      method: "DELETE",
    }),

  simulateDuplicatePush: (subscriberName: string, subscription: string, message: PubSubMessage) =>
    request<{ duplicate_ignored: boolean; side_effect_count: number }>(
      `/api/demo-subscribers/${encodeURIComponent(subscriberName)}`,
      {
        method: "POST",
        body: JSON.stringify({ subscription, message }),
      },
    ),
};
