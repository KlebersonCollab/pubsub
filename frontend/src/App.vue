<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { getStoredApiKey, pubsubApi, setStoredApiKey } from "./api/pubsub";
import AuthModal from "./components/AuthModal.vue";
import DeadLetterPanel from "./components/DeadLetterPanel.vue";
import ObservabilityPanel from "./components/ObservabilityPanel.vue";
import SubscriptionInspector from "./components/SubscriptionInspector.vue";
import TopicPublisher from "./components/TopicPublisher.vue";
import type { AuditEvent, AuthMe, Delivery, PubSubMessage, Subscription, Topic } from "./types/pubsub";

const topics = ref<Topic[]>([]);
const subscriptions = ref<Subscription[]>([]);
const deliveries = ref<Delivery[]>([]);
const auditEvents = ref<AuditEvent[]>([]);
const dlqMessages = ref<PubSubMessage[]>([]);
const metricsText = ref("");
const activeTab = ref<"all" | "publish" | "subscriptions" | "dlq" | "observability">("all");
const sseConnected = ref(false);
const theme = ref<"light" | "dark">("light");
const authRequired = ref(false);
const authChecking = ref(true);
const authMe = ref<AuthMe | null>(null);
const loginTab = ref<"user" | "client" | "key">("user");

const isLocked = computed(
  () => authRequired.value && (!authMe.value?.authenticated || authMe.value.subject_type === "anonymous"),
);

const showAuthModal = ref(false);
const apiKeyInput = ref(getStoredApiKey());
const loginUsername = ref("");
const loginPassword = ref("");
const clientIdInput = ref("");
const clientSecretInput = ref("");
const toast = ref<{ text: string; isError: boolean } | null>(null);
const subInspectorRef = ref<InstanceType<typeof SubscriptionInspector> | null>(null);

let timer: number | undefined;
let eventSource: EventSource | null = null;

function applyTheme(next: "light" | "dark") {
  theme.value = next;
  document.documentElement.setAttribute("data-theme", next);
  window.localStorage.setItem("pubsub-theme", next);
}

function toggleTheme() {
  applyTheme(theme.value === "light" ? "dark" : "light");
}

function showToast(text: string, isError = false) {
  toast.value = { text, isError };
  window.setTimeout(() => {
    if (toast.value?.text === text) {
      toast.value = null;
    }
  }, 4500);
}

async function refreshAll() {
  try {
    const [tList, sList, dRes, aRes, mText] = await Promise.all([
      pubsubApi.listTopics(),
      pubsubApi.listSubscriptions(),
      pubsubApi.listDeliveries(),
      pubsubApi.listAuditEvents(),
      pubsubApi.getMetricsText(),
    ]);
    topics.value = tList;
    subscriptions.value = sList;
    deliveries.value = dRes.deliveries;
    auditEvents.value = aRes.events;
    metricsText.value = mText;

    const dlqTopicNames = new Set<string>();
    for (const sub of sList) {
      if (sub.dead_letter_topic) {
        dlqTopicNames.add(sub.dead_letter_topic);
      }
    }
    for (const topic of tList) {
      if (topic.name.toLowerCase().includes("dlq")) {
        dlqTopicNames.add(topic.name);
      }
    }
    if (dlqTopicNames.size > 0) {
      const lists = await Promise.all(
        Array.from(dlqTopicNames).map((name) => pubsubApi.listTopicMessages(name)),
      );
      dlqMessages.value = lists
        .flat()
        .sort((a, b) => b.published_at.localeCompare(a.published_at));
    } else {
      dlqMessages.value = [];
    }
    await subInspectorRef.value?.refreshDemoSubscriber();
  } catch (err) {
    const msg = (err as Error).message;
    if (msg.includes("API key") || msg.includes("401")) {
      authMe.value = null;
      if (eventSource) {
        eventSource.close();
        eventSource = null;
      }
    }
    showToast(`Falha ao conectar ao broker: ${msg}`, true);
  }
}

async function loadAuthContext() {
  try {
    const status = await pubsubApi.getAuthStatus();
    authRequired.value = status.auth_required;
    if (status.auth_required && !getStoredApiKey()) {
      authMe.value = null;
      return;
    }
    authMe.value = await pubsubApi.getAuthMe();
  } catch {
    authMe.value = null;
  }
}

async function handleAuthChanged() {
  await loadAuthContext();
  if (!isLocked.value) {
    startSse();
    await refreshAll();
  } else if (eventSource) {
    eventSource.close();
    eventSource = null;
  }
}

async function handleUserLogin() {
  if (!loginUsername.value.trim() || !loginPassword.value) return;
  try {
    const res = await pubsubApi.loginUser(loginUsername.value.trim(), loginPassword.value);
    apiKeyInput.value = res.access_token;
    setStoredApiKey(res.access_token);
    const user = loginUsername.value.trim();
    loginPassword.value = "";
    await handleAuthChanged();
    showToast(`Bem-vindo, ${user}!`);
  } catch (err) {
    showToast((err as Error).message, true);
  }
}

async function handleIssueToken() {
  if (!clientIdInput.value.trim() || !clientSecretInput.value.trim()) return;
  try {
    const res = await pubsubApi.issueToken(clientIdInput.value.trim(), clientSecretInput.value.trim());
    apiKeyInput.value = res.access_token;
    setStoredApiKey(res.access_token);
    clientSecretInput.value = "";
    await handleAuthChanged();
    showToast("Bearer token gerado e salvo com sucesso.");
  } catch (err) {
    showToast((err as Error).message, true);
  }
}

async function saveApiKey() {
  setStoredApiKey(apiKeyInput.value);
  await handleAuthChanged();
  showToast(getStoredApiKey() ? "Credencial salva." : "Credencial removida.");
}

async function handleSeedScenario() {
  try {
    await pubsubApi.seedDemo();
    showToast("Cenário 'pedido-criado' (estoque, notificacoes, faturamento + pedido-dlq) criado!");
    await refreshAll();
  } catch (err) {
    showToast((err as Error).message, true);
  }
}

async function handleTick() {
  try {
    const res = await pubsubApi.tickBroker();
    showToast(
      `Tick: ${res.push_acked} push ACK, ${res.reclaimed_count} expiradas, ${res.dead_lettered_count} DLQ.`,
    );
    await refreshAll();
  } catch (err) {
    showToast((err as Error).message, true);
  }
}

function startSse() {
  if (eventSource) {
    eventSource.close();
    eventSource = null;
  }
  const key = getStoredApiKey();
  const streamUrl = key ? `/api/events/stream?api_key=${encodeURIComponent(key)}` : "/api/events/stream";
  eventSource = new EventSource(streamUrl);
  eventSource.addEventListener("connected", () => {
    sseConnected.value = true;
  });
  eventSource.addEventListener("update", () => {
    void refreshAll();
  });
  eventSource.onerror = () => {
    sseConnected.value = false;
  };
}

onMounted(async () => {
  const saved = window.localStorage.getItem("pubsub-theme");
  if (saved === "light" || saved === "dark") {
    applyTheme(saved);
  } else if (window.matchMedia("(prefers-color-scheme: dark)").matches) {
    applyTheme("dark");
  } else {
    applyTheme("light");
  }
  await loadAuthContext();
  authChecking.value = false;
  if (!isLocked.value) {
    await refreshAll();
    startSse();
  }
  timer = window.setInterval(() => {
    if (!sseConnected.value && !isLocked.value) {
      void refreshAll();
    }
  }, 3000);
});

onUnmounted(() => {
  if (timer !== undefined) {
    window.clearInterval(timer);
  }
  if (eventSource) {
    eventSource.close();
    eventSource = null;
  }
});
</script>

<template>
  <div class="app-shell">
    <header v-if="!authChecking && !isLocked" class="top-nav">
      <div class="nav-inner">
        <div class="brand">
          <span class="brand-mark" />
          <span class="brand-name">Pub/Sub Broker</span>
        </div>
        <div class="nav-actions">
          <span class="pill" :class="sseConnected ? 'pill-success' : ''">
            {{ sseConnected ? "SSE Live" : "Sync" }}
          </span>
          <button
            class="btn btn-tertiary btn-theme"
            type="button"
            title="Configurar Login, Usuários, API Key ou Clients"
            @click="showAuthModal = true"
          >
            {{ authMe?.sub ? `Auth: ${authMe.sub}` : authRequired ? "Auth (Ativa)" : "Auth" }}
          </button>
          <button
            class="btn btn-tertiary btn-theme"
            type="button"
            :title="theme === 'light' ? 'Ativar tema escuro' : 'Ativar tema claro'"
            :aria-label="theme === 'light' ? 'Ativar tema escuro' : 'Ativar tema claro'"
            @click="toggleTheme"
          >
            <svg
              v-if="theme === 'light'"
              width="16"
              height="16"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="2"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" />
            </svg>
            <svg
              v-else
              width="16"
              height="16"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="2"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <circle cx="12" cy="12" r="4" />
              <path d="M12 2v2" />
              <path d="M12 20v2" />
              <path d="m4.93 4.93 1.41 1.41" />
              <path d="m17.66 17.66 1.41 1.41" />
              <path d="M2 12h2" />
              <path d="M20 12h2" />
              <path d="m6.34 17.66-1.41 1.41" />
              <path d="m19.07 4.93-1.41 1.41" />
            </svg>
            <span>{{ theme === "light" ? "Escuro" : "Claro" }}</span>
          </button>
        </div>
      </div>
    </header>

    <main v-if="authChecking" class="login-screen">
      <div class="card login-card">
        <span class="eyebrow">Pub/Sub Broker</span>
        <h1 class="login-title">Verificando sessão...</h1>
      </div>
    </main>

    <main v-else-if="isLocked" class="login-screen">
      <div class="card login-card">
        <div class="login-head">
          <div class="brand">
            <span class="brand-mark" />
            <span class="brand-name">Pub/Sub Broker</span>
          </div>
          <span class="eyebrow">Acesso Protegido</span>
          <h1 class="login-title">Entrar no Control Plane</h1>
          <p class="auth-hint">
            Usuário inicial padrão: <code class="mono">admin</code> · senha: <code class="mono">admin123</code>
          </p>
        </div>

        <div class="auth-tabs">
          <button
            type="button"
            class="btn btn-xs"
            :class="loginTab === 'user' ? 'btn-primary' : 'btn-tertiary'"
            @click="loginTab = 'user'"
          >
            Usuário &amp; Senha
          </button>
          <button
            type="button"
            class="btn btn-xs"
            :class="loginTab === 'client' ? 'btn-primary' : 'btn-tertiary'"
            @click="loginTab = 'client'"
          >
            Client ID &amp; Secret
          </button>
          <button
            type="button"
            class="btn btn-xs"
            :class="loginTab === 'key' ? 'btn-primary' : 'btn-tertiary'"
            @click="loginTab = 'key'"
          >
            API Key / Token
          </button>
        </div>

        <form v-if="loginTab === 'user'" class="auth-section" @submit.prevent="handleUserLogin">
          <div>
            <label class="label">Usuário</label>
            <input v-model="loginUsername" class="input mono" placeholder="admin" required />
          </div>
          <div>
            <label class="label">Senha</label>
            <input v-model="loginPassword" type="password" class="input" placeholder="••••••••" required />
          </div>
          <button type="submit" class="btn btn-primary">Entrar</button>
        </form>

        <form v-else-if="loginTab === 'client'" class="auth-section" @submit.prevent="handleIssueToken">
          <div>
            <label class="label">client_id</label>
            <input v-model="clientIdInput" class="input mono" placeholder="checkout-svc" required />
          </div>
          <div>
            <label class="label">client_secret</label>
            <input v-model="clientSecretInput" type="password" class="input mono" required />
          </div>
          <button type="submit" class="btn btn-primary">Gerar Token e Entrar</button>
        </form>

        <form v-else class="auth-section" @submit.prevent="saveApiKey">
          <div>
            <label class="label">PUBSUB_API_KEY ou Bearer Token</label>
            <input v-model="apiKeyInput" type="password" class="input mono" required />
          </div>
          <button type="submit" class="btn btn-primary">Entrar com Chave</button>
        </form>
      </div>
    </main>

    <main v-else class="main-container">
      <section class="hero-strip">
        <div class="hero-copy">
          <span class="hero-kicker">Arquitetura Event-Driven</span>
          <h1 class="hero-title">Mensageria Assíncrona Pub/Sub</h1>
          <p class="hero-sub">
            Fan-out independente, entrega Pull &amp; Push, ACK/NACK com Ack Deadline,
            Dead-Letter Topics (DLQ), Ordering Keys e Idempotência.
          </p>
          <div class="hero-actions">
            <button class="btn btn-hero" @click="handleSeedScenario">
              Seed Cenário Demo
            </button>
            <button class="btn btn-secondary" @click="handleTick">Executar Tick</button>
          </div>
        </div>
        <div class="stats-row">
          <div class="stat-tile">
            <span class="stat-label">Tópicos</span>
            <strong class="stat-val">{{ topics.length }}</strong>
          </div>
          <div class="stat-tile">
            <span class="stat-label">Assinaturas</span>
            <strong class="stat-val">{{ subscriptions.length }}</strong>
          </div>
          <div class="stat-tile">
            <span class="stat-label">Entregas</span>
            <strong class="stat-val">{{ deliveries.length }}</strong>
          </div>
          <div class="stat-tile">
            <span class="stat-label">DLQ</span>
            <strong class="stat-val" :class="{ 'stat-alert': dlqMessages.length > 0 }">
              {{ dlqMessages.length }}
            </strong>
          </div>
        </div>
      </section>

      <nav class="tab-bar" aria-label="Seções do Broker">
        <button
          type="button"
          class="tab-pill"
          :class="{ 'tab-active': activeTab === 'all' }"
          @click="activeTab = 'all'"
        >
          Visão Completa
        </button>
        <button
          type="button"
          class="tab-pill"
          :class="{ 'tab-active': activeTab === 'publish' }"
          @click="activeTab = 'publish'"
        >
          Tópicos &amp; Publisher ({{ topics.length }})
        </button>
        <button
          type="button"
          class="tab-pill"
          :class="{ 'tab-active': activeTab === 'subscriptions' }"
          @click="activeTab = 'subscriptions'"
        >
          Assinaturas &amp; Workers ({{ subscriptions.length }})
        </button>
        <button
          type="button"
          class="tab-pill"
          :class="{ 'tab-active': activeTab === 'dlq' }"
          @click="activeTab = 'dlq'"
        >
          DLQ &amp; Auditoria ({{ dlqMessages.length }})
        </button>
        <button
          type="button"
          class="tab-pill"
          :class="{ 'tab-active': activeTab === 'observability' }"
          @click="activeTab = 'observability'"
        >
          Observabilidade
        </button>
      </nav>

      <TopicPublisher
        v-show="activeTab === 'all' || activeTab === 'publish'"
        :topics="topics"
        :subscriptions="subscriptions"
        @refresh="refreshAll"
        @notify="showToast"
      />

      <SubscriptionInspector
        v-show="activeTab === 'all' || activeTab === 'subscriptions'"
        ref="subInspectorRef"
        :topics="topics"
        :subscriptions="subscriptions"
        @refresh="refreshAll"
        @notify="showToast"
      />

      <DeadLetterPanel
        v-show="activeTab === 'all' || activeTab === 'dlq'"
        :deliveries="deliveries"
        :audit-events="auditEvents"
        :dlq-messages="dlqMessages"
        @refresh="refreshAll"
        @notify="showToast"
      />

      <ObservabilityPanel
        v-show="activeTab === 'all' || activeTab === 'observability'"
        :metrics-text="metricsText"
        @notify="showToast"
      />
    </main>

    <Teleport to="body">
      <div v-if="toast" class="toast-floating" :class="{ 'toast-error': toast.isError }" role="status">
        <span>{{ toast.text }}</span>
        <button type="button" class="toast-close" aria-label="Fechar aviso" @click="toast = null">×</button>
      </div>
    </Teleport>

    <AuthModal
      :open="showAuthModal"
      :auth-me="authMe"
      :topics="topics"
      :subscriptions="subscriptions"
      @close="showAuthModal = false"
      @auth-changed="handleAuthChanged"
      @notify="showToast"
    />
  </div>
</template>

<style scoped>
.app-shell {
  min-height: 100vh;
  background-color: var(--color-surface);
}

.top-nav {
  position: sticky;
  top: 0;
  z-index: 20;
  min-height: 68px;
  background-color: var(--color-surface);
  border-bottom: 1px solid var(--color-neutral-20);
}

.nav-inner {
  width: 100%;
  min-height: 68px;
  margin: 0;
  padding: 10px clamp(16px, 2.5vw, 36px);
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 16px;
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
}

.brand-mark {
  width: 16px;
  height: 16px;
  border-radius: var(--rounded-sm);
  background-color: var(--color-primary);
  border: 3px solid var(--color-secondary);
}

.brand-name {
  font-family: var(--font-display);
  font-weight: 700;
  font-size: 17px;
  color: var(--color-neutral);
}

.nav-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.btn-theme {
  padding: 8px 14px;
  font-size: 13px;
}

.btn-xs {
  padding: 5px 10px;
  font-size: 12px;
}

.main-container {
  width: 100%;
  margin: 0;
  padding: 24px clamp(16px, 2.5vw, 36px) 40px;
  display: flex;
  flex-direction: column;
  gap: 24px;
}

.hero-strip {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 24px;
  flex-wrap: wrap;
  padding: clamp(20px, 3vw, 36px);
  background-color: var(--color-primary);
  color: var(--color-on-surface);
  border-radius: var(--rounded-lg);
}

.hero-kicker {
  display: inline-block;
  font-family: var(--font-ui);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: #fff0e8;
  margin-bottom: 8px;
}

.hero-title {
  margin: 0;
  font-size: clamp(24px, 3vw, 36px);
  font-weight: 700;
  line-height: 1.15;
  color: var(--color-on-surface);
}

.hero-sub {
  margin: 10px 0 0;
  color: #fff0e8;
  max-width: 720px;
  font-size: 15.5px;
  line-height: 24px;
}

.hero-actions {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 20px;
}

.stats-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(100px, 1fr));
  gap: 12px;
}

@media (max-width: 640px) {
  .stats-row {
    width: 100%;
    grid-template-columns: repeat(2, 1fr);
  }
}

.stat-tile {
  background-color: var(--color-surface);
  color: var(--color-neutral);
  border-radius: var(--rounded-md);
  padding: 12px 18px;
  min-width: 104px;
  display: flex;
  flex-direction: column;
}

.stat-label {
  font-family: var(--font-ui);
  font-size: 12px;
  font-weight: 600;
  color: var(--color-neutral-80);
}

.stat-val {
  font-family: var(--font-display);
  font-size: 24px;
  font-weight: 700;
  color: var(--color-neutral);
}

.stat-alert {
  color: var(--color-error);
}

.tab-bar {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.tab-pill {
  font-family: var(--font-ui);
  font-size: 13.5px;
  font-weight: 500;
  padding: 8px 18px;
  border-radius: var(--rounded-full);
  border: 1px solid var(--color-neutral-20);
  background-color: var(--color-surface);
  color: var(--color-neutral-80);
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease, border-color 0.15s ease;
}

.tab-pill:hover {
  border-color: var(--color-primary-60);
  color: var(--color-neutral);
}

.tab-active {
  background-color: var(--color-primary-10);
  border-color: var(--color-primary);
  color: var(--color-primary);
  font-weight: 600;
}

.toast-floating {
  position: fixed;
  right: 24px;
  bottom: 24px;
  z-index: 90;
  max-width: 420px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 16px;
  border-radius: var(--rounded-md);
  background-color: var(--color-primary-10);
  border: 1px solid var(--color-primary);
  color: var(--color-neutral);
  font-family: var(--font-ui);
  font-size: 13.5px;
  font-weight: 500;
}

.toast-close {
  background: transparent;
  border: none;
  color: inherit;
  font-size: 18px;
  line-height: 1;
  cursor: pointer;
  padding: 0 2px;
}

.toast-error {
  background-color: var(--color-error-bg);
  border-color: var(--color-error);
  color: var(--color-error);
}

.login-screen {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
}

.login-card {
  width: 100%;
  max-width: 440px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.login-head {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.login-title {
  margin: 0;
  font-size: 24px;
  font-weight: 700;
}

.auth-hint {
  margin: 0;
  font-size: 13.5px;
  color: var(--color-neutral-80);
}

.auth-tabs {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.auth-section {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
</style>
