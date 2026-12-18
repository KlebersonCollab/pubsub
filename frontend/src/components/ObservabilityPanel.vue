<script setup lang="ts">
import { computed, ref } from "vue";

const props = defineProps<{
  metricsText: string;
}>();

const emit = defineEmits<{
  (e: "notify", msg: string, isError?: boolean): void;
}>();

const showRaw = ref(false);

interface ParsedMetrics {
  topicsTotal: number;
  subscriptionsTotal: number;
  messagesTotal: number;
  dlqTotal: number;
  statuses: Record<string, number>;
  pushCount: number;
  pushSum: number;
  buckets: Array<{ label: string; count: number }>;
}

const parsed = computed<ParsedMetrics>(() => {
  const result: ParsedMetrics = {
    topicsTotal: 0,
    subscriptionsTotal: 0,
    messagesTotal: 0,
    dlqTotal: 0,
    statuses: {
      acked: 0,
      pending: 0,
      in_flight: 0,
      dead_lettered: 0,
      failed: 0,
    },
    pushCount: 0,
    pushSum: 0,
    buckets: [],
  };

  for (const rawLine of props.metricsText.split("\n")) {
    const line = rawLine.trim();
    if (!line || line.startsWith("#")) continue;

    const parts = line.split(/\s+/);
    if (parts.length < 2) continue;
    const key = parts[0];
    const val = Number(parts[1]);
    if (Number.isNaN(val)) continue;

    if (key === "pubsub_topics_total") result.topicsTotal = val;
    else if (key === "pubsub_subscriptions_total") result.subscriptionsTotal = val;
    else if (key === "pubsub_messages_stored_total") result.messagesTotal = val;
    else if (key === "pubsub_dlq_messages_total") result.dlqTotal = val;
    else if (key === "pubsub_push_delivery_duration_seconds_count") result.pushCount = val;
    else if (key === "pubsub_push_delivery_duration_seconds_sum") result.pushSum = val;
    else if (key.startsWith('pubsub_deliveries_status_total{status="')) {
      const match = key.match(/status="([^"]+)"/);
      if (match) result.statuses[match[1]] = val;
    } else if (key.startsWith('pubsub_push_delivery_duration_seconds_bucket{le="')) {
      const match = key.match(/le="([^"]+)"/);
      if (match && match[1] !== "+Inf") {
        const secs = Number(match[1]);
        const label = secs < 1 ? `${Math.round(secs * 1000)}ms` : `${secs}s`;
        result.buckets.push({ label: `<= ${label}`, count: val });
      }
    }
  }
  return result;
});

const totalDeliveries = computed(() =>
  Object.values(parsed.value.statuses).reduce((acc, v) => acc + v, 0),
);

const avgPushLatencyMs = computed(() => {
  if (parsed.value.pushCount === 0) return "0.0";
  return ((parsed.value.pushSum / parsed.value.pushCount) * 1000).toFixed(1);
});

const statusMeta = [
  { key: "acked", label: "acked", barClass: "bar-success" },
  { key: "pending", label: "pending", barClass: "bar-secondary" },
  { key: "in_flight", label: "in_flight", barClass: "bar-primary" },
  { key: "dead_lettered", label: "dead_lettered", barClass: "bar-accent" },
  { key: "failed", label: "failed", barClass: "bar-error" },
];

function statusPercent(count: number): number {
  if (totalDeliveries.value === 0) return 0;
  return Math.round((count / totalDeliveries.value) * 100);
}

function bucketPercent(count: number): number {
  if (parsed.value.pushCount === 0) return 0;
  return Math.round((count / parsed.value.pushCount) * 100);
}

async function copyRawMetrics() {
  try {
    await navigator.clipboard.writeText(props.metricsText);
    emit("notify", "Métricas Prometheus copiadas.");
  } catch {
    emit("notify", "Não foi possível copiar automaticamente.", true);
  }
}
</script>

<template>
  <section class="card obs-card">
    <div class="section-header row-between">
      <div>
        <span class="eyebrow">7. Observabilidade (Prometheus)</span>
        <h2 class="section-title">Métricas em Tempo Real do Broker</h2>
      </div>
      <div class="btn-group">
        <button type="button" class="btn btn-tertiary btn-xs" @click="showRaw = !showRaw">
          {{ showRaw ? "Ocultar Prometheus Raw" : "Ver Prometheus Raw" }}
        </button>
      </div>
    </div>

    <div class="kpi-grid">
      <div class="kpi-tile">
        <span class="label">Tópicos</span>
        <strong class="kpi-val">{{ parsed.topicsTotal }}</strong>
      </div>
      <div class="kpi-tile">
        <span class="label">Assinaturas</span>
        <strong class="kpi-val">{{ parsed.subscriptionsTotal }}</strong>
      </div>
      <div class="kpi-tile">
        <span class="label">Mensagens Armazenadas</span>
        <strong class="kpi-val">{{ parsed.messagesTotal }}</strong>
      </div>
      <div class="kpi-tile">
        <span class="label">Mensagens em DLQ</span>
        <strong class="kpi-val" :class="{ 'kpi-danger': parsed.dlqTotal > 0 }">
          {{ parsed.dlqTotal }}
        </strong>
      </div>
      <div class="kpi-tile">
        <span class="label">Entregas Push</span>
        <strong class="kpi-val">{{ parsed.pushCount }}</strong>
      </div>
      <div class="kpi-tile">
        <span class="label">Latência Média Push</span>
        <strong class="kpi-val">{{ avgPushLatencyMs }} ms</strong>
      </div>
    </div>

    <div class="obs-panels">
      <div class="obs-subcard">
        <div class="subcard-title">Distribuição de Entregas ({{ totalDeliveries }})</div>
        <div class="bars-list">
          <div v-for="item in statusMeta" :key="item.key" class="bar-row">
            <div class="bar-head">
              <span class="mono">{{ item.label }}</span>
              <span class="mono">
                {{ parsed.statuses[item.key] ?? 0 }} ({{ statusPercent(parsed.statuses[item.key] ?? 0) }}%)
              </span>
            </div>
            <div class="bar-track">
              <div
                class="bar-fill"
                :class="item.barClass"
                :style="{ width: `${statusPercent(parsed.statuses[item.key] ?? 0)}%` }"
              />
            </div>
          </div>
        </div>
      </div>

      <div class="obs-subcard">
        <div class="subcard-title">Histograma de Latência Push (acumulado)</div>
        <div v-if="parsed.buckets.length > 0" class="bars-list">
          <div v-for="b in parsed.buckets" :key="b.label" class="bar-row">
            <div class="bar-head">
              <span class="mono">{{ b.label }}</span>
              <span class="mono">{{ b.count }} / {{ parsed.pushCount }}</span>
            </div>
            <div class="bar-track">
              <div class="bar-fill bar-primary" :style="{ width: `${bucketPercent(b.count)}%` }" />
            </div>
          </div>
        </div>
        <div v-else class="empty-state">Nenhuma métrica de latência coletada ainda.</div>
      </div>
    </div>

    <div v-if="showRaw" class="raw-box-wrap">
      <div class="raw-toolbar">
        <span class="mono">GET /api/metrics</span>
        <button type="button" class="btn btn-tertiary btn-xs" @click="copyRawMetrics">
          Copiar
        </button>
      </div>
      <pre class="raw-box mono">{{ metricsText }}</pre>
    </div>
  </section>
</template>

<style scoped>
.obs-card {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.section-header {
  margin-bottom: 0;
}

.row-between {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.section-title {
  margin: 4px 0 0;
  font-size: 20px;
  font-weight: 700;
}

.btn-group {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.btn-xs {
  padding: 5px 12px;
  font-size: 12px;
}

.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 12px;
}

.kpi-tile {
  padding: 14px 16px;
  background-color: var(--color-surface-subtle);
  border: 1px solid var(--color-neutral-20);
  border-radius: var(--rounded-md);
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.kpi-val {
  font-family: var(--font-display);
  font-size: 24px;
  font-weight: 700;
  color: var(--color-neutral);
}

.kpi-danger {
  color: var(--color-error);
}

.obs-panels {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}

@media (max-width: 900px) {
  .obs-panels {
    grid-template-columns: 1fr;
  }
}

.obs-subcard {
  padding: 16px;
  background-color: var(--color-surface-subtle);
  border: 1px solid var(--color-neutral-20);
  border-radius: var(--rounded-md);
}

.subcard-title {
  font-family: var(--font-ui);
  font-size: 14px;
  font-weight: 600;
  color: var(--color-neutral);
  margin-bottom: 12px;
}

.bars-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.bar-head {
  display: flex;
  justify-content: space-between;
  font-size: 12.5px;
  margin-bottom: 4px;
}

.bar-track {
  height: 8px;
  background-color: var(--color-neutral-20);
  border-radius: var(--rounded-full);
  overflow: hidden;
}

.bar-fill {
  height: 100%;
  border-radius: var(--rounded-full);
  transition: width 0.2s ease;
}

.bar-primary {
  background-color: var(--color-primary);
}

.bar-secondary {
  background-color: var(--color-secondary);
}

.bar-success {
  background-color: var(--color-tertiary);
}

.bar-accent {
  background-color: var(--color-primary-60);
}

.bar-error {
  background-color: var(--color-error);
}

.raw-box-wrap {
  padding: 12px;
  background-color: var(--color-surface-subtle);
  border: 1px solid var(--color-neutral-20);
  border-radius: var(--rounded-md);
}

.raw-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}

.raw-box {
  margin: 0;
  padding: 12px;
  background-color: var(--color-surface);
  border: 1px solid var(--color-neutral-20);
  border-radius: var(--rounded-sm);
  color: var(--color-neutral);
  overflow-x: auto;
  max-height: 260px;
}

.empty-state {
  padding: 16px;
  text-align: center;
  color: var(--color-neutral-80);
}
</style>
