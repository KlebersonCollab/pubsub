<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { getStoredApiKey, pubsubApi } from "../api/pubsub";
import type { PayloadType, PublishResponse, Subscription, Topic } from "../types/pubsub";
import ConfirmModal from "./ConfirmModal.vue";

const props = defineProps<{
  topics: Topic[];
  subscriptions: Subscription[];
}>();

function subscriptionsForTopic(topicName: string): Subscription[] {
  return props.subscriptions.filter((s) => s.topic_name === topicName);
}

const emit = defineEmits<{
  (e: "refresh"): void;
  (e: "notify", msg: string, isError?: boolean): void;
}>();

const newTopicName = ref("");
const newTopicDesc = ref("");
const selectedTopic = ref("");
const payloadType = ref<PayloadType>("json");
const payloadText = ref('{\n  "pedido_id": "PED-1042",\n  "cliente": "Ana",\n  "valor": 249.9\n}');
const attributesText = ref('{"origin": "checkout", "version": "1"}');
const orderingKey = ref("");
const lastPublish = ref<PublishResponse | null>(null);
const busy = ref(false);
const editingTopicName = ref<string | null>(null);
const editingTopicDesc = ref("");
const pendingDeleteTopic = ref<string | null>(null);
const showCode = ref(false);
const codeLang = ref<"python" | "typescript" | "curl">("python");

const requestBodyPreview = computed(() => {
  let payload: unknown = payloadText.value;
  if (payloadType.value === "json") {
    try {
      payload = JSON.parse(payloadText.value);
    } catch {
      payload = payloadText.value;
    }
  } else if (payloadType.value === "binary") {
    try {
      payload = btoa(unescape(encodeURIComponent(payloadText.value)));
    } catch {
      payload = payloadText.value;
    }
  }

  let attributes: Record<string, string> = {};
  if (attributesText.value.trim()) {
    try {
      attributes = JSON.parse(attributesText.value) as Record<string, string>;
    } catch {
      attributes = {};
    }
  }

  return {
    payload,
    payload_type: payloadType.value,
    attributes,
    ordering_key: orderingKey.value.trim() || null,
  };
});

const codeSnippet = computed(() => {
  const topic = selectedTopic.value || "pedido-criado";
  const endpoint = `/api/topics/${encodeURIComponent(topic)}/publish`;
  const jsonBody = JSON.stringify(requestBodyPreview.value, null, 2);
  const token = getStoredApiKey() || "<SEU_BEARER_TOKEN>";

  if (codeLang.value === "curl") {
    return `curl -X POST "http://127.0.0.1:8000${endpoint}" \\\n  -H "Authorization: Bearer ${token}" \\\n  -H "Content-Type: application/json" \\\n  -d '${jsonBody}'`;
  }
  if (codeLang.value === "python") {
    return `import httpx\n\nTOKEN = "${token}"\npayload = ${jsonBody.replace(/null/g, "None").replace(/true/g, "True").replace(/false/g, "False")}\n\nwith httpx.Client(\n    base_url="http://127.0.0.1:8000",\n    headers={"Authorization": f"Bearer {TOKEN}"},\n) as client:\n    resp = client.post("${endpoint}", json=payload)\n    print(resp.status_code, resp.json())`;
  }
  return `const TOKEN = "${token}";\n\nconst res = await fetch("${endpoint}", {\n  method: "POST",\n  headers: {\n    "Authorization": \`Bearer \${TOKEN}\`,\n    "Content-Type": "application/json",\n  },\n  body: JSON.stringify(${jsonBody}),\n});\nconst data = await res.json();`;
});

async function copyCode() {
  try {
    await navigator.clipboard.writeText(codeSnippet.value);
    emit("notify", "Código copiado para a área de transferência.");
  } catch {
    emit("notify", "Não foi possível copiar automaticamente.", true);
  }
}

watch(
  () => props.topics,
  (list) => {
    if (!selectedTopic.value && list.length > 0) {
      const preferred = list.find((t) => !t.name.endsWith("-dlq")) ?? list[0];
      selectedTopic.value = preferred.name;
    }
  },
  { immediate: true },
);

async function handleCreateTopic() {
  if (!newTopicName.value.trim()) return;
  busy.value = true;
  try {
    await pubsubApi.createTopic(newTopicName.value.trim(), newTopicDesc.value.trim());
    selectedTopic.value = newTopicName.value.trim();
    newTopicName.value = "";
    newTopicDesc.value = "";
    emit("notify", `Tópico '${selectedTopic.value}' criado.`);
    emit("refresh");
  } catch (err) {
    emit("notify", (err as Error).message, true);
  } finally {
    busy.value = false;
  }
}

function startEditTopic(topic: Topic) {
  editingTopicName.value = topic.name;
  editingTopicDesc.value = topic.description;
}

async function saveEditTopic(topicName: string) {
  busy.value = true;
  try {
    await pubsubApi.updateTopic(topicName, editingTopicDesc.value.trim());
    editingTopicName.value = null;
    emit("notify", `Tópico '${topicName}' atualizado.`);
    emit("refresh");
  } catch (err) {
    emit("notify", (err as Error).message, true);
  } finally {
    busy.value = false;
  }
}

function requestDeleteTopic(topicName: string) {
  pendingDeleteTopic.value = topicName;
}

async function confirmDeleteTopic() {
  const topicName = pendingDeleteTopic.value;
  if (!topicName) return;
  pendingDeleteTopic.value = null;
  busy.value = true;
  try {
    await pubsubApi.deleteTopic(topicName);
    if (selectedTopic.value === topicName) {
      selectedTopic.value = "";
    }
    emit("notify", `Tópico '${topicName}' excluído.`);
    emit("refresh");
  } catch (err) {
    emit("notify", (err as Error).message, true);
  } finally {
    busy.value = false;
  }
}

async function handlePublish() {
  if (!selectedTopic.value) return;
  busy.value = true;
  try {
    let parsedPayload: unknown = payloadText.value;
    if (payloadType.value === "json") {
      parsedPayload = JSON.parse(payloadText.value);
    } else if (payloadType.value === "binary") {
      parsedPayload = btoa(unescape(encodeURIComponent(payloadText.value)));
    }
    const parsedAttrs = attributesText.value.trim()
      ? (JSON.parse(attributesText.value) as Record<string, string>)
      : {};
    lastPublish.value = await pubsubApi.publish(
      selectedTopic.value,
      parsedPayload,
      payloadType.value,
      parsedAttrs,
      orderingKey.value.trim() || null,
    );
    emit(
      "notify",
      `Publicado ${lastPublish.value.message_id.slice(0, 8)}... → ${lastPublish.value.fanout_count} assinatura(s).`,
    );
    emit("refresh");
  } catch (err) {
    emit("notify", (err as Error).message, true);
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div class="publisher-grid">
    <section class="card">
      <div class="section-header">
        <div>
          <span class="eyebrow">1. Tópicos (Quadro de Avisos)</span>
          <h2 class="section-title">Criar & Gerenciar Tópicos</h2>
        </div>
      </div>

      <form class="inline-form" @submit.prevent="handleCreateTopic">
        <input
          v-model="newTopicName"
          class="input"
          placeholder="ex.: pedido-criado"
          required
        />
        <input
          v-model="newTopicDesc"
          class="input"
          placeholder="Descrição opcional"
        />
        <button class="btn btn-secondary" type="submit" :disabled="busy">
          + Tópico
        </button>
      </form>

      <div class="topic-list">
        <div v-for="topic in topics" :key="topic.name" class="topic-row">
          <div class="topic-info">
            <div class="topic-name mono">{{ topic.name }}</div>
            <div v-if="editingTopicName === topic.name" class="edit-inline">
              <input v-model="editingTopicDesc" class="input" placeholder="Descrição" />
              <button class="btn btn-primary btn-xs" :disabled="busy" @click="saveEditTopic(topic.name)">
                Salvar
              </button>
              <button class="btn btn-tertiary btn-xs" @click="editingTopicName = null">
                Cancelar
              </button>
            </div>
            <div v-else class="topic-desc">{{ topic.description || "Sem descrição" }}</div>
            <div v-if="subscriptionsForTopic(topic.name).length > 0" class="topic-subs-tags">
              <span
                v-for="sub in subscriptionsForTopic(topic.name)"
                :key="sub.name"
                class="pill mono"
                :class="sub.delivery_type === 'push' ? 'pill-accent' : 'pill-success'"
              >
                {{ sub.name }} ({{ sub.delivery_type.toUpperCase() }})
              </span>
            </div>
          </div>
          <div class="topic-meta">
            <span class="pill">{{ topic.subscription_count }} subs</span>
            <span class="pill pill-accent">{{ topic.message_count }} msgs</span>
            <button class="btn btn-tertiary btn-xs" :disabled="busy" @click="startEditTopic(topic)">
              Editar
            </button>
            <button class="btn btn-tertiary btn-xs btn-danger" :disabled="busy" @click="requestDeleteTopic(topic.name)">
              Excluir
            </button>
          </div>
        </div>
        <div v-if="topics.length === 0" class="empty-state">
          Nenhum tópico criado. Use "Seed Cenário Demo" no topo ou crie um tópico acima.
        </div>
      </div>
    </section>

    <section class="card">
      <div class="section-header row-between">
        <div>
          <span class="eyebrow">2. Publisher (Publicador)</span>
          <h2 class="section-title">Publicar Evento no Tópico</h2>
        </div>
        <button
          class="btn btn-tertiary btn-xs"
          type="button"
          @click="showCode = !showCode"
        >
          {{ showCode ? "Ocultar Código" : "Ver Código" }}
        </button>
      </div>

      <div class="form-grid">
        <div>
          <label class="label">Tópico de Destino</label>
          <select v-model="selectedTopic" class="select">
            <option v-for="t in topics" :key="t.name" :value="t.name">{{ t.name }}</option>
          </select>
        </div>
        <div>
          <label class="label">Tipo de Payload</label>
          <select v-model="payloadType" class="select">
            <option value="json">JSON</option>
            <option value="text">Texto</option>
            <option value="binary">Binário (Base64)</option>
          </select>
        </div>
        <div>
          <label class="label">Ordering Key (opcional — FIFO por chave)</label>
          <input
            v-model="orderingKey"
            class="input mono"
            placeholder="ex.: cliente-42"
          />
        </div>
      </div>

      <div class="field-block">
        <label class="label">Payload</label>
        <textarea v-model="payloadText" class="textarea" rows="4" />
      </div>

      <div class="field-block">
        <label class="label">Atributos (Metadados JSON)</label>
        <input v-model="attributesText" class="input mono" />
      </div>

      <div class="publish-actions">
        <button
          class="btn btn-primary"
          :disabled="busy || !selectedTopic"
          @click="handlePublish"
        >
          Publicar Mensagem (Fan-out)
        </button>
        <span v-if="lastPublish" class="pill pill-success mono">
          ID: {{ lastPublish.message_id.slice(0, 8) }} · Fan-out: {{ lastPublish.fanout_count }}
        </span>
      </div>

      <div v-if="showCode" class="code-preview">
        <div class="code-toolbar">
          <div class="code-tabs">
            <button
              type="button"
              class="btn btn-xs"
              :class="codeLang === 'curl' ? 'btn-primary' : 'btn-tertiary'"
              @click="codeLang = 'curl'"
            >
              cURL
            </button>
            <button
              type="button"
              class="btn btn-xs"
              :class="codeLang === 'python' ? 'btn-primary' : 'btn-tertiary'"
              @click="codeLang = 'python'"
            >
              Python (httpx)
            </button>
            <button
              type="button"
              class="btn btn-xs"
              :class="codeLang === 'typescript' ? 'btn-primary' : 'btn-tertiary'"
              @click="codeLang = 'typescript'"
            >
              TypeScript (fetch)
            </button>
          </div>
          <button type="button" class="btn btn-tertiary btn-xs" @click="copyCode">
            Copiar
          </button>
        </div>
        <pre class="code-box mono">{{ codeSnippet }}</pre>
      </div>
    </section>

    <ConfirmModal
      :open="pendingDeleteTopic !== null"
      title="Excluir tópico"
      :message="`Tem certeza que deseja excluir o tópico '${pendingDeleteTopic}' junto com suas assinaturas e mensagens?`"
      confirm-label="Excluir tópico"
      :danger="true"
      @confirm="confirmDeleteTopic"
      @cancel="pendingDeleteTopic = null"
    />
  </div>
</template>

<style scoped>
.publisher-grid {
  display: grid;
  grid-template-columns: 1fr 1.2fr;
  gap: 16px;
}

@media (max-width: 960px) {
  .publisher-grid {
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

.section-title {
  margin: 4px 0 0;
  font-size: 20px;
  font-weight: 700;
}

.inline-form {
  display: grid;
  grid-template-columns: 1fr 1fr auto;
  gap: 8px;
  margin-bottom: 16px;
}

@media (max-width: 640px) {
  .inline-form {
    grid-template-columns: 1fr;
  }
}

.topic-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 280px;
  overflow-y: auto;
}

.topic-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  padding: 12px 14px;
  background-color: var(--color-surface-subtle);
  border: 1px solid var(--color-neutral-20);
  border-radius: var(--rounded-md);
}

.topic-name {
  font-weight: 600;
  color: var(--color-neutral);
}

.topic-desc {
  font-size: 13px;
  color: var(--color-neutral-80);
}

.topic-subs-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}

.topic-info {
  flex: 1;
  min-width: 0;
}

.edit-inline {
  display: flex;
  gap: 6px;
  margin-top: 6px;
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

.topic-meta {
  display: flex;
  gap: 6px;
  flex-shrink: 0;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
  margin-bottom: 12px;
}

@media (max-width: 720px) {
  .form-grid {
    grid-template-columns: 1fr;
  }
}

.field-block {
  margin-bottom: 12px;
}

.publish-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.btn-group {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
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

.empty-state {
  padding: 20px;
  text-align: center;
  color: var(--color-neutral-80);
  background-color: var(--color-surface-subtle);
  border-radius: var(--rounded-md);
}
</style>
