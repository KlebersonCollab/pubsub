<script setup lang="ts">
import { computed, ref } from "vue";
import { pubsubApi } from "../api/pubsub";
import type { AuditEvent, Delivery, PubSubMessage } from "../types/pubsub";
import ConfirmModal from "./ConfirmModal.vue";
import DetailModal from "./DetailModal.vue";

interface AuditEntry {
  key: string;
  kind: "event" | "delivery";
  timestamp: string;
  label: string;
  messageId: string;
  meta: string;
  badge: string;
  badgeClass: string;
  event?: AuditEvent;
  delivery?: Delivery;
}

const props = defineProps<{
  deliveries: Delivery[];
  auditEvents: AuditEvent[];
  dlqMessages: PubSubMessage[];
}>();

const emit = defineEmits<{
  (e: "refresh"): void;
  (e: "notify", msg: string, isError?: boolean): void;
}>();

const busyId = ref<string | null>(null);
const pendingDiscardMsg = ref<PubSubMessage | null>(null);
const inspectingDlqMsg = ref<PubSubMessage | null>(null);
const inspectingAuditEntry = ref<AuditEntry | null>(null);
const dlqSearch = ref("");
const auditSearch = ref("");
const auditStatusFilter = ref("all");

const filteredDlqMessages = computed(() => {
  const q = dlqSearch.value.trim().toLowerCase();
  if (!q) return props.dlqMessages;
  return props.dlqMessages.filter(
    (m) =>
      m.message_id.toLowerCase().includes(q) ||
      m.topic_name.toLowerCase().includes(q) ||
      (m.attributes["x-original-subscription"] ?? "").toLowerCase().includes(q),
  );
});

const auditEntries = computed<AuditEntry[]>(() => {
  const fromEvents: AuditEntry[] = props.auditEvents.map((ev) => ({
    key: `ev-${ev.id}`,
    kind: "event",
    timestamp: ev.created_at,
    label: ev.subscription_name ? `${ev.subscription_name} (${ev.topic_name})` : ev.topic_name,
    messageId: ev.message_id,
    meta: ev.detail,
    badge: ev.event_type,
    badgeClass: ev.event_type === "dlq_discarded" ? "pill-error" : "pill-accent",
    event: ev,
  }));

  const fromDeliveries: AuditEntry[] = props.deliveries.map((d) => ({
    key: `del-${d.delivery_id}`,
    kind: "delivery",
    timestamp: d.updated_at ?? d.message.published_at,
    label: d.subscription_name,
    messageId: d.message.message_id,
    meta: `tentativas: ${d.delivery_attempts}`,
    badge: d.status,
    badgeClass:
      d.status === "acked"
        ? "pill-success"
        : d.status === "dead_lettered"
          ? "pill-accent"
          : d.status === "failed"
            ? "pill-error"
            : "",
    delivery: d,
  }));

  return [...fromEvents, ...fromDeliveries]
    .sort((a, b) => b.timestamp.localeCompare(a.timestamp))
    .slice(0, 60);
});

const filteredAuditEntries = computed(() => {
  const q = auditSearch.value.trim().toLowerCase();
  return auditEntries.value.filter((entry) => {
    if (auditStatusFilter.value !== "all" && entry.badge !== auditStatusFilter.value) {
      return false;
    }
    if (!q) return true;
    return (
      entry.label.toLowerCase().includes(q) ||
      entry.messageId.toLowerCase().includes(q) ||
      entry.meta.toLowerCase().includes(q)
    );
  });
});

async function handleReplayAll() {
  for (const msg of filteredDlqMessages.value) {
    await handleReplay(msg);
  }
}

async function handleExportDlq(format: "json" | "csv") {
  const topics = Array.from(new Set(filteredDlqMessages.value.map((m) => m.topic_name)));
  if (topics.length === 0) return;
  try {
    for (const topic of topics) {
      await pubsubApi.exportTopicMessages(topic, format);
    }
    emit("notify", `Exportação ${format.toUpperCase()} concluída.`);
  } catch (err) {
    emit("notify", (err as Error).message, true);
  }
}

async function handleReplay(msg: PubSubMessage) {
  busyId.value = msg.message_id;
  try {
    const res = await pubsubApi.replayDlqMessage(msg.topic_name, msg.message_id);
    if (inspectingDlqMsg.value?.message_id === msg.message_id) {
      inspectingDlqMsg.value = null;
    }
    emit(
      "notify",
      `Mensagem reprocessada para '${res.topic_name}' (${res.fanout_count} assinatura(s)).`,
    );
    emit("refresh");
  } catch (err) {
    emit("notify", (err as Error).message, true);
  } finally {
    busyId.value = null;
  }
}

function requestDiscard(msg: PubSubMessage) {
  pendingDiscardMsg.value = msg;
}

async function confirmDiscard() {
  const msg = pendingDiscardMsg.value;
  if (!msg) return;
  pendingDiscardMsg.value = null;
  busyId.value = msg.message_id;
  try {
    await pubsubApi.deleteTopicMessage(msg.topic_name, msg.message_id);
    if (inspectingDlqMsg.value?.message_id === msg.message_id) {
      inspectingDlqMsg.value = null;
    }
    emit("notify", `Mensagem ${msg.message_id.slice(0, 8)} descartada da DLQ.`);
    emit("refresh");
  } catch (err) {
    emit("notify", (err as Error).message, true);
  } finally {
    busyId.value = null;
  }
}
</script>

<template>
  <div class="dlq-grid">
    <section class="card">
      <div class="section-header row-between">
        <div>
          <span class="eyebrow">5. Dead-Letter Topic (DLQ)</span>
          <h2 class="section-title">Mensagens Redirecionadas para DLQ</h2>
        </div>
        <div v-if="filteredDlqMessages.length > 0" class="btn-group">
          <button
            class="btn btn-tertiary btn-xs"
            @click="handleExportDlq('json')"
          >
            Exportar JSON
          </button>
          <button
            class="btn btn-tertiary btn-xs"
            @click="handleExportDlq('csv')"
          >
            Exportar CSV
          </button>
          <button
            class="btn btn-primary btn-xs"
            :disabled="busyId !== null"
            @click="handleReplayAll"
          >
            Replay Todas ({{ filteredDlqMessages.length }})
          </button>
        </div>
      </div>
      <div class="filter-bar">
        <input
          v-model="dlqSearch"
          class="input"
          placeholder="Filtrar DLQ por message_id, tópico ou assinatura..."
        />
      </div>
      <div class="list-wrap">
        <div
          v-for="msg in filteredDlqMessages"
          :key="msg.message_id"
          class="compact-row clickable"
          @click="inspectingDlqMsg = msg"
        >
          <div class="row-left">
            <span class="mono row-title">{{ msg.topic_name }} · {{ msg.message_id.slice(0, 8) }}</span>
            <span class="row-sub mono">
              orig: {{ msg.attributes["x-original-subscription"] ?? "?" }} ·
              {{ msg.attributes["x-dead-letter-reason"] ?? "max_attempts" }}
            </span>
          </div>
          <div class="btn-group" @click.stop>
            <button
              class="btn btn-tertiary btn-xs"
              @click="inspectingDlqMsg = msg"
            >
              Ver
            </button>
            <button
              class="btn btn-primary btn-xs"
              :disabled="busyId === msg.message_id"
              @click="handleReplay(msg)"
            >
              Replay
            </button>
            <button
              class="btn btn-tertiary btn-xs btn-danger"
              :disabled="busyId === msg.message_id"
              @click="requestDiscard(msg)"
            >
              Descartar
            </button>
          </div>
        </div>
        <div v-if="dlqMessages.length === 0" class="empty-state">
          Nenhuma mensagem redirecionada para Dead-Letter Topic até o momento.
        </div>
      </div>
    </section>

    <section class="card">
      <div class="section-header">
        <span class="eyebrow">6. Auditoria do Broker</span>
        <h2 class="section-title">Histórico Recente de Entregas</h2>
      </div>
      <div class="filter-bar audit-filters">
        <input
          v-model="auditSearch"
          class="input"
          placeholder="Buscar por assinatura, tópico ou message_id..."
        />
        <select v-model="auditStatusFilter" class="select status-select">
          <option value="all">Todos os status</option>
          <option value="acked">acked</option>
          <option value="pending">pending</option>
          <option value="in_flight">in_flight</option>
          <option value="dead_lettered">dead_lettered</option>
          <option value="dlq_replayed">dlq_replayed</option>
          <option value="dlq_discarded">dlq_discarded</option>
          <option value="failed">failed</option>
        </select>
      </div>
      <div class="list-wrap">
        <div
          v-for="entry in filteredAuditEntries"
          :key="entry.key"
          class="compact-row clickable"
          @click="inspectingAuditEntry = entry"
        >
          <div class="row-left">
            <span class="mono row-title">{{ entry.label }}</span>
            <span class="row-sub mono"> · {{ entry.messageId.slice(0, 8) }}</span>
          </div>
          <div class="audit-right">
            <span class="mono row-sub">{{ entry.meta }}</span>
            <span class="pill" :class="entry.badgeClass">
              {{ entry.badge }}
            </span>
          </div>
        </div>
        <div v-if="auditEntries.length === 0" class="empty-state">
          Nenhum evento ou entrega registrada ainda.
        </div>
      </div>
    </section>

    <!-- Modal de inspeção de mensagem DLQ -->
    <DetailModal
      :open="inspectingDlqMsg !== null"
      eyebrow="Dead-Letter Queue"
      :title="`Mensagem ${inspectingDlqMsg?.message_id.slice(0, 8) ?? ''}`"
      @close="inspectingDlqMsg = null"
    >
      <template v-if="inspectingDlqMsg">
        <div class="detail-meta-grid">
          <div>
            <span class="label">Message ID</span>
            <div class="mono">{{ inspectingDlqMsg.message_id }}</div>
          </div>
          <div>
            <span class="label">Tópico DLQ</span>
            <div class="mono">{{ inspectingDlqMsg.topic_name }}</div>
          </div>
          <div>
            <span class="label">Assinatura Original</span>
            <div class="mono">{{ inspectingDlqMsg.attributes["x-original-subscription"] ?? "—" }}</div>
          </div>
          <div>
            <span class="label">Motivo</span>
            <div class="mono">{{ inspectingDlqMsg.attributes["x-dead-letter-reason"] ?? "max_attempts" }}</div>
          </div>
        </div>
        <div>
          <span class="label">Payload</span>
          <pre class="payload-box">{{ JSON.stringify(inspectingDlqMsg.payload, null, 2) }}</pre>
        </div>
        <div>
          <span class="label">Atributos</span>
          <pre class="payload-box">{{ JSON.stringify(inspectingDlqMsg.attributes, null, 2) }}</pre>
        </div>
      </template>
      <template v-if="inspectingDlqMsg" #actions>
        <button
          class="btn btn-tertiary btn-danger"
          :disabled="busyId === inspectingDlqMsg.message_id"
          @click="requestDiscard(inspectingDlqMsg)"
        >
          Descartar
        </button>
        <button
          class="btn btn-primary"
          :disabled="busyId === inspectingDlqMsg.message_id"
          @click="handleReplay(inspectingDlqMsg)"
        >
          Reprocessar (Replay)
        </button>
      </template>
    </DetailModal>

    <!-- Modal de inspeção de item da Auditoria -->
    <DetailModal
      :open="inspectingAuditEntry !== null"
      eyebrow="Auditoria do Broker"
      :title="inspectingAuditEntry ? `${inspectingAuditEntry.label} · ${inspectingAuditEntry.badge}` : ''"
      @close="inspectingAuditEntry = null"
    >
      <template v-if="inspectingAuditEntry?.event">
        <div class="detail-meta-grid">
          <div>
            <span class="label">Evento</span>
            <div class="mono">{{ inspectingAuditEntry.event.event_type }}</div>
          </div>
          <div>
            <span class="label">Tópico</span>
            <div class="mono">{{ inspectingAuditEntry.event.topic_name }}</div>
          </div>
          <div>
            <span class="label">Message ID</span>
            <div class="mono">{{ inspectingAuditEntry.event.message_id }}</div>
          </div>
          <div>
            <span class="label">Data</span>
            <div class="mono">{{ inspectingAuditEntry.event.created_at }}</div>
          </div>
        </div>
        <div>
          <span class="label">Detalhes</span>
          <div class="mono">{{ inspectingAuditEntry.event.detail }}</div>
        </div>
      </template>
      <template v-else-if="inspectingAuditEntry?.delivery">
        <div class="detail-meta-grid">
          <div>
            <span class="label">Assinatura</span>
            <div class="mono">{{ inspectingAuditEntry.delivery.subscription_name }}</div>
          </div>
          <div>
            <span class="label">Status</span>
            <div class="mono">{{ inspectingAuditEntry.delivery.status }}</div>
          </div>
          <div>
            <span class="label">Tentativas</span>
            <div class="mono">{{ inspectingAuditEntry.delivery.delivery_attempts }}</div>
          </div>
          <div>
            <span class="label">Ordering Key</span>
            <div class="mono">{{ inspectingAuditEntry.delivery.message.ordering_key ?? "—" }}</div>
          </div>
        </div>
        <div>
          <span class="label">Payload</span>
          <pre class="payload-box">{{ JSON.stringify(inspectingAuditEntry.delivery.message.payload, null, 2) }}</pre>
        </div>
        <div>
          <span class="label">Atributos</span>
          <pre class="payload-box">{{ JSON.stringify(inspectingAuditEntry.delivery.message.attributes, null, 2) }}</pre>
        </div>
      </template>
    </DetailModal>

    <ConfirmModal
      :open="pendingDiscardMsg !== null"
      title="Descartar mensagem da DLQ"
      :message="`Tem certeza que deseja descartar permanentemente a mensagem '${pendingDiscardMsg?.message_id.slice(0, 8)}' da DLQ?`"
      confirm-label="Descartar"
      :danger="true"
      @confirm="confirmDiscard"
      @cancel="pendingDiscardMsg = null"
    />
  </div>
</template>

<style scoped>
.dlq-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}

@media (max-width: 960px) {
  .dlq-grid {
    grid-template-columns: 1fr;
  }
}

.section-header {
  margin-bottom: 14px;
}

.row-between {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.filter-bar {
  margin-bottom: 12px;
}

.audit-filters {
  display: grid;
  grid-template-columns: 1fr 165px;
  gap: 8px;
}

@media (max-width: 560px) {
  .audit-filters {
    grid-template-columns: 1fr;
  }
}

.section-title {
  margin: 4px 0 0;
  font-size: 20px;
  font-weight: 700;
}

.list-wrap {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 320px;
  overflow-y: auto;
}

.compact-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding: 10px 12px;
  background-color: var(--color-surface-subtle);
  border: 1px solid var(--color-neutral-20);
  border-radius: var(--rounded-md);
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.clickable {
  cursor: pointer;
}

.clickable:hover {
  border-color: var(--color-primary-60);
  background-color: var(--color-primary-10);
}

.row-left {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.row-title {
  font-weight: 600;
  color: var(--color-neutral);
}

.row-sub {
  font-size: 12px;
  color: var(--color-neutral-80);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.audit-right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}

.btn-group {
  display: flex;
  gap: 6px;
  flex-shrink: 0;
}

.btn-xs {
  padding: 5px 10px;
  font-size: 12px;
}

.btn-danger:hover:not(:disabled) {
  color: var(--color-error);
  border-color: var(--color-error);
  background-color: var(--color-error-bg);
}

.detail-meta-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

@media (max-width: 560px) {
  .detail-meta-grid {
    grid-template-columns: 1fr;
  }
}

.payload-box {
  margin: 0;
  padding: 12px;
  background-color: var(--color-surface-subtle);
  border: 1px solid var(--color-neutral-20);
  border-radius: var(--rounded-sm);
  color: var(--color-neutral);
  overflow-x: auto;
}

.empty-state {
  padding: 20px;
  text-align: center;
  color: var(--color-neutral-80);
  background-color: var(--color-surface-subtle);
  border-radius: var(--rounded-md);
}
</style>
