<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { getStoredApiKey, pubsubApi } from "../api/pubsub";
import type { Delivery, DeliveryType, DemoSubscriberLog, Subscription, Topic } from "../types/pubsub";
import ConfirmModal from "./ConfirmModal.vue";
import DetailModal from "./DetailModal.vue";

const props = defineProps<{
  topics: Topic[];
  subscriptions: Subscription[];
}>();

const emit = defineEmits<{
  (e: "refresh"): void;
  (e: "notify", msg: string, isError?: boolean): void;
}>();

// Create subscription form
const subName = ref("");
const subTopic = ref("");
const deliveryType = ref<DeliveryType>("pull");
const pushEndpoint = ref("/api/demo-subscribers/notificacoes");
const ackDeadline = ref(10);
const maxAttempts = ref(3);
const dlqTopic = ref("");
const filterAttributesText = ref("");
const retryBackoffSeconds = ref(0);
const signingSecret = ref("");

// Pull worker state
const activePullSub = ref("");
const maxPullMessages = ref(5);
const pulledDeliveries = ref<Delivery[]>([]);

// Push demo subscriber state
const activeDemoSub = ref("");
const demoFailMode = ref(false);
const demoLogs = ref<DemoSubscriberLog[]>([]);
const busy = ref(false);

// Edit subscription state
const editingSubName = ref<string | null>(null);
const editDeliveryType = ref<DeliveryType>("pull");
const editPushEndpoint = ref("");
const editAckDeadline = ref(10);
const editMaxAttempts = ref(3);
const editDlqTopic = ref("");
const editFilterAttributesText = ref("");
const editRetryBackoffSeconds = ref(0);
const editSigningSecret = ref("");
const pendingDeleteSub = ref<string | null>(null);
const inspectingDemoLog = ref<DemoSubscriberLog | null>(null);

// Code view state (Pull & Push subscribers)
const showPullCode = ref(false);
const pullCodeLang = ref<"python" | "typescript" | "curl">("python");
const showPushCode = ref(false);
const pushCodeLang = ref<"python" | "typescript" | "payload">("python");

const pullCodeSnippet = computed(() => {
  const sub = activePullSub.value || "estoque";
  const maxMsgs = maxPullMessages.value || 5;
  const token = getStoredApiKey() || "<SEU_BEARER_TOKEN>";
  if (pullCodeLang.value === "curl") {
    return `# 1. Buscar mensagens (Pull)\ncurl -X POST "http://127.0.0.1:8000/api/subscriptions/${sub}/pull" \\\n  -H "Authorization: Bearer ${token}" \\\n  -H "Content-Type: application/json" \\\n  -d '{"max_messages": ${maxMsgs}}'\n\n# 2. Confirmar processamento (ACK)\ncurl -X POST "http://127.0.0.1:8000/api/subscriptions/${sub}/ack" \\\n  -H "Authorization: Bearer ${token}" \\\n  -H "Content-Type: application/json" \\\n  -d '{"ack_ids": ["<ack_id>"]}'`;
  }
  if (pullCodeLang.value === "typescript") {
    return `const TOKEN = "${token}";\nconst headers = {\n  "Authorization": \`Bearer \${TOKEN}\`,\n  "Content-Type": "application/json",\n};\nconst processedIds = new Set<string>();\n\nconst pullRes = await fetch("http://127.0.0.1:8000/api/subscriptions/${sub}/pull", {\n  method: "POST",\n  headers,\n  body: JSON.stringify({ max_messages: ${maxMsgs} }),\n});\nconst { deliveries } = await pullRes.json();\n\nfor (const d of deliveries) {\n  try {\n    if (!processedIds.has(d.message.message_id)) {\n      // Processar evento com idempotencia\n      processedIds.add(d.message.message_id);\n    }\n    await fetch("http://127.0.0.1:8000/api/subscriptions/${sub}/ack", {\n      method: "POST",\n      headers,\n      body: JSON.stringify({ ack_ids: [d.ack_id] }),\n    });\n  } catch {\n    await fetch("http://127.0.0.1:8000/api/subscriptions/${sub}/nack", {\n      method: "POST",\n      headers,\n      body: JSON.stringify({ ack_ids: [d.ack_id] }),\n    });\n  }\n}`;
  }
  return `import httpx\n\nTOKEN = "${token}"\nprocessed_ids: set[str] = set()\n\nwith httpx.Client(\n    base_url="http://127.0.0.1:8000",\n    headers={"Authorization": f"Bearer {TOKEN}"},\n) as client:\n    res = client.post("/api/subscriptions/${sub}/pull", json={"max_messages": ${maxMsgs}})\n    for d in res.json()["deliveries"]:\n        msg_id = d["message"]["message_id"]\n        try:\n            if msg_id not in processed_ids:\n                # Processar evento com idempotencia\n                processed_ids.add(msg_id)\n            client.post("/api/subscriptions/${sub}/ack", json={"ack_ids": [d["ack_id"]]})\n        except Exception:\n            client.post("/api/subscriptions/${sub}/nack", json={"ack_ids": [d["ack_id"]]})`;
});

const pushCodeSnippet = computed(() => {
  const name = activeDemoSub.value || "faturamento";
  if (pushCodeLang.value === "payload") {
    return `// HTTP POST enviado automaticamente pelo Broker para o seu endpoint\n// Header opcional: X-PubSub-Signature: sha256=<hmac_hex>\n{\n  "subscription": "${name}",\n  "ack_id": "uuid-da-entrega",\n  "delivery_attempts": 1,\n  "message": {\n    "message_id": "uuid-do-evento",\n    "topic_name": "pedido-criado",\n    "payload": { "pedido_id": "PED-1042", "valor": 249.9 },\n    "payload_type": "json",\n    "attributes": { "origin": "checkout" },\n    "ordering_key": null\n  }\n}`;
  }
  if (pushCodeLang.value === "typescript") {
    return `import crypto from "node:crypto";\nimport express from "express";\n\nconst app = express();\napp.use(express.json({ verify: (req: any, _res, buf) => { req.rawBody = buf; } }));\nconst SIGNING_SECRET = process.env.PUBSUB_PUSH_SIGNING_SECRET ?? "";\nconst processedIds = new Set<string>();\n\napp.post("/webhook/${name}", async (req: any, res) => {\n  if (SIGNING_SECRET) {\n    const sig = req.header("X-PubSub-Signature") ?? "";\n    const expected = "sha256=" + crypto.createHmac("sha256", SIGNING_SECRET).update(req.rawBody).digest("hex");\n    if (sig !== expected) return res.status(401).json({ error: "Invalid signature" });\n  }\n  const { message } = req.body;\n  if (processedIds.has(message.message_id)) {\n    return res.status(200).json({ duplicate_ignored: true });\n  }\n  processedIds.add(message.message_id);\n  return res.status(200).json({ status: "ok" });\n});`;
  }
  return `import hashlib\nimport hmac\nfrom fastapi import FastAPI, Header, HTTPException, Request\n\napp = FastAPI()\nSIGNING_SECRET = b""  # defina o mesmo signing_secret da assinatura\nprocessed_ids: set[str] = set()\n\n@app.post("/webhook/${name}")\nasync def receive_push(request: Request, x_pubsub_signature: str | None = Header(default=None)):\n    raw = await request.body()\n    if SIGNING_SECRET:\n        expected = "sha256=" + hmac.new(SIGNING_SECRET, raw, hashlib.sha256).hexdigest()\n        if not x_pubsub_signature or not hmac.compare_digest(x_pubsub_signature, expected):\n            raise HTTPException(status_code=401, detail="Invalid signature")\n    body = await request.json()\n    msg_id = body["message"]["message_id"]\n    if msg_id in processed_ids:\n        return {"status": "ok", "duplicate_ignored": True}\n    processed_ids.add(msg_id)\n    return {"status": "ok"}`;
});

async function copySnippet(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    emit("notify", "Código do subscriber copiado para a área de transferência.");
  } catch {
    emit("notify", "Não foi possível copiar automaticamente.", true);
  }
}

const pullSubscriptions = computed(() =>
  props.subscriptions.filter((s) => s.delivery_type === "pull"),
);

const demoSubscribers = computed(() => {
  const seen = new Set<string>();
  const list: Array<{ name: string; subscriptionName: string }> = [];
  for (const s of props.subscriptions) {
    if (s.delivery_type === "push" && s.push_endpoint?.startsWith("/api/demo-subscribers/")) {
      const slug = s.push_endpoint.replace("/api/demo-subscribers/", "").split("/")[0];
      if (slug && !seen.has(slug)) {
        seen.add(slug);
        list.push({ name: slug, subscriptionName: s.name });
      }
    }
  }
  return list;
});

watch(
  demoSubscribers,
  (list) => {
    if (list.length === 0) {
      activeDemoSub.value = "";
      demoLogs.value = [];
      demoFailMode.value = false;
    } else if (!list.some((item) => item.name === activeDemoSub.value)) {
      activeDemoSub.value = list[0].name;
    }
  },
  { immediate: true },
);

const pushPreset = computed({
  get: () => {
    if (subName.value.trim() && pushEndpoint.value === `/api/demo-subscribers/${subName.value.trim()}`) {
      return "auto";
    }
    if (pushEndpoint.value === "/api/demo-subscribers/notificacoes") return "notificacoes";
    if (pushEndpoint.value === "/api/demo-subscribers/faturamento") return "faturamento";
    return "custom";
  },
  set: (val: string) => {
    if (val === "auto") {
      const slug = subName.value.trim() || "meu-servico";
      pushEndpoint.value = `/api/demo-subscribers/${slug}`;
    } else if (val === "notificacoes") {
      pushEndpoint.value = "/api/demo-subscribers/notificacoes";
    } else if (val === "faturamento") {
      pushEndpoint.value = "/api/demo-subscribers/faturamento";
    }
  },
});

const editPushPreset = computed({
  get: () => {
    if (editPushEndpoint.value === "/api/demo-subscribers/notificacoes") return "notificacoes";
    if (editPushEndpoint.value === "/api/demo-subscribers/faturamento") return "faturamento";
    return "custom";
  },
  set: (val: string) => {
    if (val === "notificacoes") editPushEndpoint.value = "/api/demo-subscribers/notificacoes";
    else if (val === "faturamento") editPushEndpoint.value = "/api/demo-subscribers/faturamento";
  },
});

watch(
  () => props.topics,
  (list) => {
    if (!subTopic.value && list.length > 0) {
      subTopic.value = list[0].name;
    }
  },
  { immediate: true },
);

watch(
  pullSubscriptions,
  (list) => {
    if (!activePullSub.value && list.length > 0) {
      activePullSub.value = list[0].name;
    }
  },
  { immediate: true },
);

async function refreshDemoSubscriber() {
  if (!activeDemoSub.value) {
    demoFailMode.value = false;
    demoLogs.value = [];
    return;
  }
  try {
    const [cfg, logsRes] = await Promise.all([
      pubsubApi.getDemoConfig(activeDemoSub.value),
      pubsubApi.getDemoLogs(activeDemoSub.value),
    ]);
    demoFailMode.value = cfg.fail_mode;
    demoLogs.value = logsRes.logs;
  } catch {
    // ignore initial load error if backend isn't up yet
  }
}

async function handleClearDemoLogs() {
  if (!activeDemoSub.value) return;
  try {
    await pubsubApi.clearDemoLogs(activeDemoSub.value);
    demoLogs.value = [];
    emit("notify", `Logs de '${activeDemoSub.value}' limpos.`);
  } catch (err) {
    emit("notify", (err as Error).message, true);
  }
}

watch(activeDemoSub, refreshDemoSubscriber, { immediate: true });

async function handleCreateSubscription() {
  if (!subName.value.trim() || !subTopic.value) return;
  busy.value = true;
  try {
    const parsedFilter = filterAttributesText.value.trim()
      ? (JSON.parse(filterAttributesText.value) as Record<string, string>)
      : {};
    await pubsubApi.createSubscription({
      name: subName.value.trim(),
      topic_name: subTopic.value,
      delivery_type: deliveryType.value,
      push_endpoint: deliveryType.value === "push" ? pushEndpoint.value.trim() : null,
      ack_deadline_seconds: ackDeadline.value,
      max_delivery_attempts: maxAttempts.value,
      dead_letter_topic: dlqTopic.value || null,
      filter_attributes: parsedFilter,
      retry_backoff_seconds: retryBackoffSeconds.value,
      signing_secret: deliveryType.value === "push" && signingSecret.value.trim() ? signingSecret.value.trim() : null,
    });
    emit("notify", `Assinatura '${subName.value.trim()}' criada.`);
    subName.value = "";
    filterAttributesText.value = "";
    signingSecret.value = "";
    emit("refresh");
  } catch (err) {
    emit("notify", (err as Error).message, true);
  } finally {
    busy.value = false;
  }
}

function startEditSubscription(sub: Subscription) {
  editingSubName.value = sub.name;
  editDeliveryType.value = sub.delivery_type;
  editPushEndpoint.value = sub.push_endpoint ?? "/api/demo-subscribers/notificacoes";
  editAckDeadline.value = sub.ack_deadline_seconds;
  editMaxAttempts.value = sub.max_delivery_attempts;
  editDlqTopic.value = sub.dead_letter_topic ?? "";
  editFilterAttributesText.value =
    Object.keys(sub.filter_attributes ?? {}).length > 0
      ? JSON.stringify(sub.filter_attributes)
      : "";
  editRetryBackoffSeconds.value = sub.retry_backoff_seconds ?? 0;
  editSigningSecret.value = "";
}

async function saveEditSubscription() {
  if (!editingSubName.value) return;
  busy.value = true;
  try {
    const parsedFilter = editFilterAttributesText.value.trim()
      ? (JSON.parse(editFilterAttributesText.value) as Record<string, string>)
      : {};
    const payload: Parameters<typeof pubsubApi.updateSubscription>[1] = {
      delivery_type: editDeliveryType.value,
      push_endpoint: editDeliveryType.value === "push" ? editPushEndpoint.value.trim() : null,
      ack_deadline_seconds: editAckDeadline.value,
      max_delivery_attempts: editMaxAttempts.value,
      dead_letter_topic: editDlqTopic.value || null,
      filter_attributes: parsedFilter,
      retry_backoff_seconds: editRetryBackoffSeconds.value,
    };
    if (editSigningSecret.value.trim()) {
      payload.signing_secret = editSigningSecret.value.trim();
    }
    await pubsubApi.updateSubscription(editingSubName.value, payload);
    emit("notify", `Assinatura '${editingSubName.value}' atualizada.`);
    editingSubName.value = null;
    emit("refresh");
  } catch (err) {
    emit("notify", (err as Error).message, true);
  } finally {
    busy.value = false;
  }
}

function requestDeleteSubscription(name: string) {
  pendingDeleteSub.value = name;
}

async function confirmDeleteSubscription() {
  const name = pendingDeleteSub.value;
  if (!name) return;
  pendingDeleteSub.value = null;
  busy.value = true;
  try {
    await pubsubApi.deleteSubscription(name);
    if (activePullSub.value === name) {
      activePullSub.value = "";
    }
    if (editingSubName.value === name) {
      editingSubName.value = null;
    }
    pulledDeliveries.value = pulledDeliveries.value.filter((d) => d.subscription_name !== name);
    emit("notify", `Assinatura '${name}' excluída.`);
    emit("refresh");
  } catch (err) {
    emit("notify", (err as Error).message, true);
  } finally {
    busy.value = false;
  }
}

async function handlePull() {
  if (!activePullSub.value) return;
  busy.value = true;
  try {
    const res = await pubsubApi.pull(activePullSub.value, maxPullMessages.value);
    pulledDeliveries.value = [...res.deliveries, ...pulledDeliveries.value];
    emit("notify", `Pull em '${activePullSub.value}': ${res.deliveries.length} mensagem(ns).`);
    emit("refresh");
  } catch (err) {
    emit("notify", (err as Error).message, true);
  } finally {
    busy.value = false;
  }
}

async function handleAck(delivery: Delivery) {
  if (!delivery.ack_id) return;
  busy.value = true;
  try {
    await pubsubApi.ack(delivery.subscription_name, [delivery.ack_id]);
    pulledDeliveries.value = pulledDeliveries.value.filter(
      (d) => d.ack_id !== delivery.ack_id,
    );
    emit("notify", `ACK confirmado para ${delivery.message.message_id.slice(0, 8)}...`);
    emit("refresh");
  } catch (err) {
    emit("notify", (err as Error).message, true);
  } finally {
    busy.value = false;
  }
}

async function handleNack(delivery: Delivery) {
  if (!delivery.ack_id) return;
  busy.value = true;
  try {
    const res = await pubsubApi.nack(delivery.subscription_name, [delivery.ack_id]);
    pulledDeliveries.value = pulledDeliveries.value.filter(
      (d) => d.ack_id !== delivery.ack_id,
    );
    const msg =
      res.dead_lettered_count > 0
        ? `NACK enviado → movida para DLQ!`
        : `NACK enviado → reenfileirada para retry.`;
    emit("notify", msg);
    emit("refresh");
  } catch (err) {
    emit("notify", (err as Error).message, true);
  } finally {
    busy.value = false;
  }
}

async function toggleFailMode() {
  try {
    const res = await pubsubApi.setDemoConfig(activeDemoSub.value, !demoFailMode.value);
    demoFailMode.value = res.fail_mode;
    emit(
      "notify",
      `Subscriber '${activeDemoSub.value}' modo falha: ${res.fail_mode ? "ATIVADO (500)" : "DESATIVADO (200)"}`,
    );
  } catch (err) {
    emit("notify", (err as Error).message, true);
  }
}

async function simulateDuplicate(log: DemoSubscriberLog) {
  try {
    const res = await pubsubApi.simulateDuplicatePush(
      activeDemoSub.value,
      log.subscription_name,
      {
        message_id: log.message_id,
        topic_name: "pedido-criado",
        payload: log.payload,
        payload_type: "json",
        attributes: {},
        ordering_key: null,
        published_at: log.created_at,
      },
    );
    await refreshDemoSubscriber();
    emit(
      "notify",
      res.duplicate_ignored
        ? `Idempotência OK: entrega duplicada de ${log.message_id.slice(0, 8)} ignorada (efeitos: ${res.side_effect_count}).`
        : `Processado pela primeira vez.`,
    );
  } catch (err) {
    emit("notify", (err as Error).message, true);
  }
}

defineExpose({ refreshDemoSubscriber });
</script>

<template>
  <div class="sub-layout">
    <section class="card">
      <div class="section-header">
        <span class="eyebrow">3. Subscriptions (Assinaturas Pull & Push)</span>
        <h2 class="section-title">Criar & Monitorar Assinaturas</h2>
      </div>

      <form class="sub-form" @submit.prevent="handleCreateSubscription">
        <div>
          <label class="label">Nome</label>
          <input v-model="subName" class="input" placeholder="ex.: estoque" required />
        </div>
        <div>
          <label class="label">Tópico</label>
          <select v-model="subTopic" class="select">
            <option v-for="t in topics" :key="t.name" :value="t.name">{{ t.name }}</option>
          </select>
        </div>
        <div>
          <label class="label">Entrega</label>
          <select v-model="deliveryType" class="select">
            <option value="pull">Pull</option>
            <option value="push">Push (HTTP POST)</option>
          </select>
        </div>
        <div v-if="deliveryType === 'push'">
          <label class="label">Destino Push</label>
          <select v-model="pushPreset" class="select">
            <option value="auto">Demo automático (/api/demo-subscribers/{{ subName.trim() || "nome" }})</option>
            <option value="notificacoes">Demo: notificacoes</option>
            <option value="faturamento">Demo: faturamento</option>
            <option value="custom">URL / Endpoint personalizado</option>
          </select>
        </div>
        <div v-if="deliveryType === 'push'">
          <label class="label">Push Endpoint</label>
          <input v-model="pushEndpoint" class="input mono" />
        </div>
        <div>
          <label class="label">Ack Deadline (s)</label>
          <input v-model.number="ackDeadline" type="number" min="1" max="600" class="input" />
        </div>
        <div>
          <label class="label">Max Tentativas</label>
          <input v-model.number="maxAttempts" type="number" min="1" max="100" class="input" />
        </div>
        <div>
          <label class="label">Dead-Letter Topic</label>
          <select v-model="dlqTopic" class="select">
            <option value="">Nenhum</option>
            <option v-for="t in topics" :key="t.name" :value="t.name">{{ t.name }}</option>
          </select>
        </div>
        <div>
          <label class="label">Backoff Retry (s)</label>
          <input v-model.number="retryBackoffSeconds" type="number" min="0" max="300" class="input" />
        </div>
        <div>
          <label class="label">Filtro Atributos (JSON)</label>
          <input v-model="filterAttributesText" class="input mono" placeholder='{"tier":"vip"}' />
        </div>
        <div v-if="deliveryType === 'push'">
          <label class="label">Signing Secret (HMAC)</label>
          <input v-model="signingSecret" type="password" class="input mono" placeholder="opcional" />
        </div>
        <div class="form-submit">
          <button class="btn btn-secondary" type="submit" :disabled="busy">+ Assinatura</button>
        </div>
      </form>

      <div class="sub-table-wrap">
        <table class="sub-table">
          <thead>
            <tr>
              <th>Assinatura</th>
              <th>Tópico</th>
              <th>Modo</th>
              <th>Pending</th>
              <th>In-Flight</th>
              <th>Acked</th>
              <th>DLQ</th>
              <th>Ações</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="sub in subscriptions" :key="sub.name">
              <td class="mono">{{ sub.name }}</td>
              <td class="mono">{{ sub.topic_name }}</td>
              <td>
                <span class="pill" :class="sub.delivery_type === 'push' ? 'pill-accent' : ''">
                  {{ sub.delivery_type.toUpperCase() }}
                </span>
              </td>
              <td :class="sub.pending_count > 0 ? 'warn-num' : 'muted-num'">{{ sub.pending_count }}</td>
              <td :class="sub.in_flight_count > 0 ? 'warn-num' : 'muted-num'">{{ sub.in_flight_count }}</td>
              <td :class="sub.acked_count > 0 ? 'success-num' : 'muted-num'">{{ sub.acked_count }}</td>
              <td :class="sub.dead_lettered_count > 0 ? 'danger-num' : 'muted-num'">{{ sub.dead_lettered_count }}</td>
              <td>
                <div class="btn-group">
                  <button class="btn btn-tertiary btn-xs" :disabled="busy" @click="startEditSubscription(sub)">
                    Editar
                  </button>
                  <button
                    class="btn btn-tertiary btn-xs btn-danger"
                    :disabled="busy"
                    @click="requestDeleteSubscription(sub.name)"
                  >
                    Excluir
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <form v-if="editingSubName" class="card-elevated edit-sub-panel" @submit.prevent="saveEditSubscription">
        <div class="edit-sub-header">
          <span class="mono">Editando assinatura: <strong>{{ editingSubName }}</strong></span>
          <button type="button" class="btn btn-tertiary btn-xs" @click="editingSubName = null">Fechar</button>
        </div>
        <div class="sub-form">
          <div>
            <label class="label">Entrega</label>
            <select v-model="editDeliveryType" class="select">
              <option value="pull">Pull</option>
              <option value="push">Push (HTTP POST)</option>
            </select>
          </div>
          <div v-if="editDeliveryType === 'push'">
            <label class="label">Destino Push</label>
            <select v-model="editPushPreset" class="select">
              <option value="notificacoes">Demo: notificacoes</option>
              <option value="faturamento">Demo: faturamento</option>
              <option value="custom">URL / Endpoint personalizado</option>
            </select>
          </div>
          <div v-if="editDeliveryType === 'push'">
            <label class="label">Push Endpoint</label>
            <input v-model="editPushEndpoint" class="input mono" />
          </div>
          <div>
            <label class="label">Ack Deadline (s)</label>
            <input v-model.number="editAckDeadline" type="number" min="1" max="600" class="input" />
          </div>
          <div>
            <label class="label">Max Tentativas</label>
            <input v-model.number="editMaxAttempts" type="number" min="1" max="100" class="input" />
          </div>
          <div>
            <label class="label">Dead-Letter Topic</label>
            <select v-model="editDlqTopic" class="select">
              <option value="">Nenhum</option>
              <option v-for="t in topics" :key="t.name" :value="t.name">{{ t.name }}</option>
            </select>
          </div>
          <div>
            <label class="label">Backoff Retry (s)</label>
            <input v-model.number="editRetryBackoffSeconds" type="number" min="0" max="300" class="input" />
          </div>
          <div>
            <label class="label">Filtro Atributos (JSON)</label>
            <input v-model="editFilterAttributesText" class="input mono" placeholder='{"tier":"vip"}' />
          </div>
          <div v-if="editDeliveryType === 'push'">
            <label class="label">Novo Signing Secret</label>
            <input v-model="editSigningSecret" type="password" class="input mono" placeholder="manter atual" />
          </div>
          <div class="form-submit">
            <button class="btn btn-primary" type="submit" :disabled="busy">Salvar Alterações</button>
          </div>
        </div>
      </form>
    </section>

    <div class="workers-grid">
      <section class="card">
        <div class="section-header row-between">
          <div>
            <span class="eyebrow">4A. Subscriber Pull Worker</span>
            <h2 class="section-title">Consumir & Confirmar (ACK / NACK)</h2>
          </div>
          <button
            type="button"
            class="btn btn-tertiary btn-xs"
            @click="showPullCode = !showPullCode"
          >
            {{ showPullCode ? "Ocultar Código" : "Ver Código" }}
          </button>
        </div>

        <div class="pull-controls">
          <select v-model="activePullSub" class="select">
            <option v-for="s in pullSubscriptions" :key="s.name" :value="s.name">
              {{ s.name }} ({{ s.pending_count }} pending)
            </option>
          </select>
          <input
            v-model.number="maxPullMessages"
            type="number"
            min="1"
            max="50"
            class="input batch-input"
            title="max_messages"
          />
          <button
            class="btn btn-primary"
            :disabled="busy || !activePullSub"
            @click="handlePull"
          >
            Pull Mensagens
          </button>
        </div>

        <div class="delivery-list">
          <div v-for="d in pulledDeliveries" :key="d.ack_id ?? d.delivery_id" class="card-elevated">
            <div class="delivery-head">
              <span class="mono">{{ d.subscription_name }} · tentativa #{{ d.delivery_attempts }}</span>
              <span v-if="d.message.ordering_key" class="pill pill-accent mono">
                key: {{ d.message.ordering_key }}
              </span>
            </div>
            <pre class="payload-box">{{ JSON.stringify(d.message.payload, null, 2) }}</pre>
            <div class="delivery-actions">
              <span class="meta-id mono">msg: {{ d.message.message_id.slice(0, 8) }}</span>
              <div class="btn-group">
                <button class="btn btn-secondary" @click="handleNack(d)">NACK (Retry)</button>
                <button class="btn btn-primary" @click="handleAck(d)">ACK</button>
              </div>
            </div>
          </div>
          <div v-if="pulledDeliveries.length === 0" class="empty-state">
            Nenhuma mensagem em processamento (in-flight). Clique em "Pull Mensagens".
          </div>
        </div>

        <div v-if="showPullCode" class="code-preview">
          <div class="code-toolbar">
            <div class="code-tabs">
              <button
                type="button"
                class="btn btn-xs"
                :class="pullCodeLang === 'python' ? 'btn-primary' : 'btn-tertiary'"
                @click="pullCodeLang = 'python'"
              >
                Python (httpx)
              </button>
              <button
                type="button"
                class="btn btn-xs"
                :class="pullCodeLang === 'typescript' ? 'btn-primary' : 'btn-tertiary'"
                @click="pullCodeLang = 'typescript'"
              >
                TypeScript
              </button>
              <button
                type="button"
                class="btn btn-xs"
                :class="pullCodeLang === 'curl' ? 'btn-primary' : 'btn-tertiary'"
                @click="pullCodeLang = 'curl'"
              >
                cURL
              </button>
            </div>
            <button type="button" class="btn btn-tertiary btn-xs" @click="copySnippet(pullCodeSnippet)">
              Copiar
            </button>
          </div>
          <pre class="code-box mono">{{ pullCodeSnippet }}</pre>
        </div>
      </section>

      <section class="card">
        <div class="section-header row-between">
          <div>
            <span class="eyebrow">4B. Push Subscriber & Idempotência</span>
            <h2 class="section-title">Logs de Entrega & Deduplicação</h2>
          </div>
          <div class="btn-group">
            <button
              type="button"
              class="btn btn-tertiary btn-xs"
              @click="showPushCode = !showPushCode"
            >
              {{ showPushCode ? "Ocultar Código" : "Ver Código" }}
            </button>
            <select v-model="activeDemoSub" class="select demo-select" :disabled="demoSubscribers.length === 0">
              <option v-for="item in demoSubscribers" :key="item.name" :value="item.name">
                {{ item.name }} (sub: {{ item.subscriptionName }})
              </option>
            </select>
            <button
              class="btn"
              :class="demoFailMode ? 'btn-primary' : 'btn-secondary'"
              :disabled="!activeDemoSub"
              @click="toggleFailMode"
            >
              {{ demoFailMode ? "Simulando Erro 500" : "Simular Erro 500" }}
            </button>
            <button
              v-if="demoLogs.length > 0"
              type="button"
              class="btn btn-tertiary btn-xs"
              @click="handleClearDemoLogs"
            >
              Limpar Logs
            </button>
          </div>
        </div>

        <div class="delivery-list">
          <div v-if="demoSubscribers.length === 0" class="empty-state">
            Nenhuma assinatura Push vinculada a um Demo Subscriber. Crie uma assinatura Push acima ou clique em "Seed Cenário Demo".
          </div>
          <div
            v-for="log in demoLogs"
            :key="log.id"
            class="compact-row clickable"
            @click="inspectingDemoLog = log"
          >
            <div class="row-left">
              <span class="mono row-title">{{ log.subscription_name }} · {{ log.message_id.slice(0, 8) }}</span>
              <span class="row-sub mono">{{ JSON.stringify(log.payload) }}</span>
            </div>
            <div class="row-right" @click.stop>
              <span
                class="pill"
                :class="log.status_code >= 400 ? 'pill-error' : log.duplicate_ignored ? 'pill-accent' : 'pill-success'"
              >
                {{
                  log.status_code >= 400
                    ? `HTTP ${log.status_code}`
                    : log.duplicate_ignored
                      ? "DUPLICATA IGNORADA"
                      : "PROCESSADO (200)"
                }}
              </span>
              <span v-if="log.signature_valid === true" class="pill pill-success">HMAC OK</span>
              <span v-else-if="log.signature_valid === false" class="pill pill-error">HMAC INVÁLIDO</span>
              <button
                class="btn btn-tertiary btn-xs"
                @click="inspectingDemoLog = log"
              >
                Ver
              </button>
              <button
                v-if="log.status_code < 400 && !log.duplicate_ignored"
                class="btn btn-tertiary btn-xs"
                title="Reenviar mesmo message_id para testar idempotência"
                @click="simulateDuplicate(log)"
              >
                Duplicata
              </button>
            </div>
          </div>
          <div v-if="demoSubscribers.length > 0 && demoLogs.length === 0" class="empty-state">
            Nenhuma entrega Push recebida por '{{ activeDemoSub }}' ainda.
          </div>
        </div>

        <div v-if="showPushCode" class="code-preview">
          <div class="code-toolbar">
            <div class="code-tabs">
              <button
                type="button"
                class="btn btn-xs"
                :class="pushCodeLang === 'python' ? 'btn-primary' : 'btn-tertiary'"
                @click="pushCodeLang = 'python'"
              >
                Python (FastAPI)
              </button>
              <button
                type="button"
                class="btn btn-xs"
                :class="pushCodeLang === 'typescript' ? 'btn-primary' : 'btn-tertiary'"
                @click="pushCodeLang = 'typescript'"
              >
                TypeScript (Express)
              </button>
              <button
                type="button"
                class="btn btn-xs"
                :class="pushCodeLang === 'payload' ? 'btn-primary' : 'btn-tertiary'"
                @click="pushCodeLang = 'payload'"
              >
                Payload POST
              </button>
            </div>
            <button type="button" class="btn btn-tertiary btn-xs" @click="copySnippet(pushCodeSnippet)">
              Copiar
            </button>
          </div>
          <pre class="code-box mono">{{ pushCodeSnippet }}</pre>
        </div>
      </section>
    </div>

    <ConfirmModal
      :open="pendingDeleteSub !== null"
      title="Excluir assinatura"
      :message="`Tem certeza que deseja excluir a assinatura '${pendingDeleteSub}'?`"
      confirm-label="Excluir assinatura"
      :danger="true"
      @confirm="confirmDeleteSubscription"
      @cancel="pendingDeleteSub = null"
    />

    <DetailModal
      :open="inspectingDemoLog !== null"
      eyebrow="Push Subscriber & Idempotência"
      :title="`Entrega ${inspectingDemoLog?.message_id.slice(0, 8) ?? ''}`"
      @close="inspectingDemoLog = null"
    >
      <template v-if="inspectingDemoLog">
        <div class="detail-meta-grid">
          <div>
            <span class="label">Message ID</span>
            <div class="mono">{{ inspectingDemoLog.message_id }}</div>
          </div>
          <div>
            <span class="label">Subscriber / Assinatura</span>
            <div class="mono">{{ inspectingDemoLog.subscriber_name }} ({{ inspectingDemoLog.subscription_name }})</div>
          </div>
          <div>
            <span class="label">Status</span>
            <div class="mono">
              HTTP {{ inspectingDemoLog.status_code }}
              {{ inspectingDemoLog.duplicate_ignored ? "(Duplicata ignorada)" : "" }}
            </div>
          </div>
          <div>
            <span class="label">Assinatura HMAC</span>
            <div class="mono">
              {{
                inspectingDemoLog.signature_valid === true
                  ? "Válida"
                  : inspectingDemoLog.signature_valid === false
                    ? "Inválida"
                    : "Não configurada"
              }}
            </div>
          </div>
        </div>
        <div>
          <span class="label">Payload Recebido</span>
          <pre class="payload-box">{{ JSON.stringify(inspectingDemoLog.payload, null, 2) }}</pre>
        </div>
      </template>
      <template v-if="inspectingDemoLog && inspectingDemoLog.status_code < 400 && !inspectingDemoLog.duplicate_ignored" #actions>
        <button
          class="btn btn-primary"
          @click="simulateDuplicate(inspectingDemoLog); inspectingDemoLog = null"
        >
          Reenviar Duplicata (Testar Idempotência)
        </button>
      </template>
    </DetailModal>
  </div>
</template>

<style scoped>
.sub-layout {
  display: flex;
  flex-direction: column;
  gap: 16px;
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

.section-title {
  margin: 4px 0 0;
  font-size: 20px;
  font-weight: 700;
}

.sub-form {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 10px;
  align-items: end;
  margin-bottom: 16px;
}

.form-submit {
  display: flex;
  justify-content: flex-end;
}

.sub-table-wrap {
  overflow-x: auto;
}

.sub-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.sub-table th,
.sub-table td {
  text-align: left;
  padding: 10px 12px;
  border-bottom: 1px solid var(--color-neutral-20);
}

.sub-table th {
  color: var(--color-neutral-80);
  font-family: var(--font-ui);
  font-weight: 600;
  font-size: 12px;
}

.success-num {
  color: var(--color-primary-90);
  font-weight: 600;
}

.warn-num {
  color: var(--color-secondary);
  font-weight: 600;
}

.danger-num {
  color: var(--color-error);
  font-weight: 600;
}

.muted-num {
  color: var(--color-neutral-40);
}

.workers-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}

@media (max-width: 960px) {
  .workers-grid {
    grid-template-columns: 1fr;
  }
}

.pull-controls {
  display: grid;
  grid-template-columns: 1fr 76px auto;
  gap: 8px;
  margin-bottom: 14px;
}

@media (max-width: 640px) {
  .pull-controls {
    grid-template-columns: 1fr;
  }
}

.delivery-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  max-height: 320px;
  overflow-y: auto;
}

.delivery-head,
.delivery-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.payload-box {
  margin: 10px 0;
  padding: 12px;
  background-color: var(--color-surface);
  border: 1px solid var(--color-neutral-20);
  border-radius: var(--rounded-sm);
  color: var(--color-neutral);
  overflow-x: auto;
}

.meta-id {
  font-size: 12px;
  color: var(--color-neutral-80);
}

.btn-group {
  display: flex;
  gap: 8px;
}

.demo-select {
  width: auto;
  min-width: 140px;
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
  flex: 1;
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

.row-right {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  flex-shrink: 0;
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

.btn-xs {
  padding: 5px 12px;
  font-size: 12px;
}

.btn-danger:hover:not(:disabled) {
  color: var(--color-error);
  border-color: var(--color-error);
  background-color: var(--color-error-bg);
}

.edit-sub-panel {
  margin-top: 14px;
}

.edit-sub-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}

.empty-state {
  padding: 20px;
  text-align: center;
  color: var(--color-neutral-80);
  background-color: var(--color-surface-subtle);
  border-radius: var(--rounded-md);
}

.code-preview {
  margin-top: 16px;
  padding: 12px;
  background-color: var(--color-surface-subtle);
  border: 1px solid var(--color-neutral-20);
  border-radius: var(--rounded-md);
}

.code-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}

.code-tabs {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.code-box {
  margin: 0;
  padding: 12px;
  background-color: var(--color-surface);
  border: 1px solid var(--color-neutral-20);
  border-radius: var(--rounded-sm);
  color: var(--color-neutral);
  overflow-x: auto;
  line-height: 1.45;
}
</style>
