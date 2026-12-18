<script setup lang="ts">
import { ref, watch } from "vue";
import { getStoredApiKey, pubsubApi, setStoredApiKey } from "../api/pubsub";
import type { ApiClient, ApiClientCreated, ApiUser, AuthMe, Subscription, Topic } from "../types/pubsub";
import DetailModal from "./DetailModal.vue";
import ScopeBuilder from "./ScopeBuilder.vue";

const props = defineProps<{
  open: boolean;
  authMe: AuthMe | null;
  topics: Topic[];
  subscriptions: Subscription[];
}>();

const emit = defineEmits<{
  (e: "close"): void;
  (e: "auth-changed"): void;
  (e: "notify", msg: string, isError?: boolean): void;
}>();

const authModalTab = ref<"token" | "users" | "clients">("token");
const apiKeyInput = ref(getStoredApiKey());
const loginUsername = ref("");
const loginPassword = ref("");
const clientIdInput = ref("");
const clientSecretInput = ref("");

const newUserUsername = ref("");
const newUserDisplayName = ref("");
const newUserPassword = ref("");
const editingUsername = ref<string | null>(null);
const apiUsers = ref<ApiUser[]>([]);

const newClientId = ref("");
const newClientName = ref("");
const editingClientId = ref<string | null>(null);
const apiClients = ref<ApiClient[]>([]);
const createdClientSecret = ref<ApiClientCreated | null>(null);

const selectedScopes = ref<string[]>(["admin"]);

async function loadUsers() {
  try {
    apiUsers.value = await pubsubApi.listUsers();
  } catch {
    apiUsers.value = [];
  }
}

async function loadClients() {
  try {
    apiClients.value = await pubsubApi.listClients();
  } catch {
    apiClients.value = [];
  }
}

watch(
  () => props.open,
  async (isOpen) => {
    if (isOpen) {
      apiKeyInput.value = getStoredApiKey();
      createdClientSecret.value = null;
      editingClientId.value = null;
      editingUsername.value = null;
      selectedScopes.value = ["admin"];
      await Promise.all([loadUsers(), loadClients()]);
    }
  },
);

async function handleUserLogin() {
  if (!loginUsername.value.trim() || !loginPassword.value) return;
  try {
    const res = await pubsubApi.loginUser(loginUsername.value.trim(), loginPassword.value);
    apiKeyInput.value = res.access_token;
    setStoredApiKey(res.access_token);
    const user = loginUsername.value.trim();
    loginPassword.value = "";
    emit("close");
    emit("auth-changed");
    emit("notify", `Bem-vindo, ${user}!`);
  } catch (err) {
    emit("notify", (err as Error).message, true);
  }
}

function handleLogout() {
  apiKeyInput.value = "";
  setStoredApiKey("");
  emit("close");
  emit("auth-changed");
  emit("notify", "Sessão encerrada.");
}

function saveApiKey() {
  setStoredApiKey(apiKeyInput.value);
  emit("close");
  emit("auth-changed");
  emit("notify", getStoredApiKey() ? "Credencial salva." : "Credencial removida.");
}

async function handleIssueToken() {
  if (!clientIdInput.value.trim() || !clientSecretInput.value.trim()) return;
  try {
    const res = await pubsubApi.issueToken(clientIdInput.value.trim(), clientSecretInput.value.trim());
    apiKeyInput.value = res.access_token;
    setStoredApiKey(res.access_token);
    clientSecretInput.value = "";
    emit("close");
    emit("auth-changed");
    emit("notify", "Bearer token gerado e salvo com sucesso.");
  } catch (err) {
    emit("notify", (err as Error).message, true);
  }
}

async function handleCreateUser() {
  if (!newUserUsername.value.trim() || !newUserDisplayName.value.trim() || !newUserPassword.value) {
    return;
  }
  try {
    const scopes = selectedScopes.value.length > 0 ? selectedScopes.value : ["admin"];
    const created = await pubsubApi.createUser({
      username: newUserUsername.value.trim(),
      display_name: newUserDisplayName.value.trim(),
      password: newUserPassword.value,
      scopes,
    });
    newUserUsername.value = "";
    newUserDisplayName.value = "";
    newUserPassword.value = "";
    selectedScopes.value = ["admin"];
    await loadUsers();
    emit("auth-changed");
    emit("notify", `Usuário '${created.username}' criado.`);
  } catch (err) {
    emit("notify", (err as Error).message, true);
  }
}

function startEditUserScopes(user: ApiUser) {
  editingUsername.value = user.username;
  selectedScopes.value = [...user.scopes];
}

function cancelEditUserScopes() {
  editingUsername.value = null;
  selectedScopes.value = ["admin"];
}

async function saveUserScopes() {
  if (!editingUsername.value) return;
  const scopes = selectedScopes.value.length > 0 ? selectedScopes.value : ["admin"];
  try {
    await pubsubApi.updateUser(editingUsername.value, scopes);
    emit("notify", `Escopos de '${editingUsername.value}' atualizados. Faça login novamente para aplicar.`);
    editingUsername.value = null;
    selectedScopes.value = ["admin"];
    await loadUsers();
  } catch (err) {
    emit("notify", (err as Error).message, true);
  }
}

async function handleDeleteUser(username: string) {
  try {
    await pubsubApi.deleteUser(username);
    await loadUsers();
    emit("auth-changed");
    emit("notify", `Usuário '${username}' removido.`);
  } catch (err) {
    emit("notify", (err as Error).message, true);
  }
}

async function handleCreateClient() {
  if (!newClientId.value.trim() || !newClientName.value.trim()) return;
  try {
    const scopes = selectedScopes.value.length > 0 ? selectedScopes.value : ["admin"];
    const created = await pubsubApi.createClient(
      newClientId.value.trim(),
      newClientName.value.trim(),
      scopes,
    );
    createdClientSecret.value = created;
    newClientId.value = "";
    newClientName.value = "";
    selectedScopes.value = ["admin"];
    await loadClients();
    emit("auth-changed");
    emit("notify", `Client '${created.client_id}' criado! Copie o client_secret.`);
  } catch (err) {
    emit("notify", (err as Error).message, true);
  }
}

function startEditClientScopes(client: ApiClient) {
  editingClientId.value = client.client_id;
  selectedScopes.value = [...client.scopes];
}

function cancelEditClientScopes() {
  editingClientId.value = null;
  selectedScopes.value = ["admin"];
}

async function saveClientScopes() {
  if (!editingClientId.value) return;
  const scopes = selectedScopes.value.length > 0 ? selectedScopes.value : ["admin"];
  try {
    await pubsubApi.updateClient(editingClientId.value, scopes);
    emit("notify", `Escopos de '${editingClientId.value}' atualizados. Gere um novo token para aplicar.`);
    editingClientId.value = null;
    selectedScopes.value = ["admin"];
    await loadClients();
  } catch (err) {
    emit("notify", (err as Error).message, true);
  }
}

async function handleDeleteClient(clientId: string) {
  try {
    await pubsubApi.deleteClient(clientId);
    await loadClients();
    emit("auth-changed");
    emit("notify", `Client '${clientId}' revogado.`);
  } catch (err) {
    emit("notify", (err as Error).message, true);
  }
}
</script>

<template>
  <DetailModal
    :open="open"
    eyebrow="Segurança da API"
    title="Login, Usuários & Clients M2M"
    @close="emit('close')"
  >
    <div class="auth-tabs">
      <button
        type="button"
        class="btn btn-xs"
        :class="authModalTab === 'token' ? 'btn-primary' : 'btn-tertiary'"
        @click="authModalTab = 'token'"
      >
        Entrar
      </button>
      <button
        type="button"
        class="btn btn-xs"
        :class="authModalTab === 'users' ? 'btn-primary' : 'btn-tertiary'"
        @click="authModalTab = 'users'; editingClientId = null; loadUsers()"
      >
        Usuários ({{ apiUsers.length }})
      </button>
      <button
        type="button"
        class="btn btn-xs"
        :class="authModalTab === 'clients' ? 'btn-primary' : 'btn-tertiary'"
        @click="authModalTab = 'clients'; editingUsername = null; loadClients()"
      >
        Clients M2M ({{ apiClients.length }})
      </button>
    </div>

    <template v-if="authModalTab === 'token'">
      <div v-if="authMe?.sub" class="card-elevated edit-scopes-bar">
        <span class="mono">Conectado como: <strong>{{ authMe.sub }}</strong> ({{ authMe.subject_type }})</span>
        <button type="button" class="btn btn-tertiary btn-xs" @click="handleLogout">Sair</button>
      </div>

      <form class="auth-section" @submit.prevent="handleUserLogin">
        <span class="label">Login com Usuário e Senha</span>
        <div class="auth-grid">
          <input v-model="loginUsername" class="input mono" placeholder="username" required />
          <input v-model="loginPassword" type="password" class="input" placeholder="senha" required />
          <button type="submit" class="btn btn-primary btn-xs">Entrar</button>
        </div>
      </form>

      <div class="auth-divider" />
      <div class="auth-section">
        <span class="label">Ou gerar Bearer Token via Client Credentials (M2M)</span>
        <div class="auth-grid">
          <input v-model="clientIdInput" class="input mono" placeholder="client_id" />
          <input
            v-model="clientSecretInput"
            type="password"
            class="input mono"
            placeholder="client_secret"
          />
          <button type="button" class="btn btn-secondary btn-xs" @click="handleIssueToken">Gerar Token</button>
        </div>
      </div>

      <div class="auth-divider" />
      <div class="auth-section">
        <label class="label">Ou informar PUBSUB_API_KEY / Bearer Token direto</label>
        <div class="auth-grid">
          <input
            v-model="apiKeyInput"
            type="password"
            class="input mono"
            placeholder="Cole a chave ou deixe vazio"
            @keydown.enter="saveApiKey"
          />
          <button type="button" class="btn btn-tertiary btn-xs" @click="saveApiKey">Salvar Chave</button>
        </div>
      </div>
    </template>

    <template v-else-if="authModalTab === 'users'">
      <p class="auth-hint">
        Cadastre usuários com senha e permissões granulares por tópico e assinatura.
      </p>
      <form v-if="!editingUsername" class="auth-section" @submit.prevent="handleCreateUser">
        <div class="user-create-grid">
          <input v-model="newUserUsername" class="input mono" placeholder="username (ex.: kleber)" required />
          <input v-model="newUserDisplayName" class="input" placeholder="Nome completo" required />
          <input v-model="newUserPassword" type="password" class="input" placeholder="Senha (mín. 4)" required />
          <button type="submit" class="btn btn-secondary btn-xs">+ Criar Usuário</button>
        </div>
      </form>
      <div v-else class="card-elevated edit-scopes-bar">
        <span class="mono">Editando permissões de: <strong>{{ editingUsername }}</strong></span>
        <div class="btn-group">
          <button type="button" class="btn btn-tertiary btn-xs" @click="cancelEditUserScopes">Cancelar</button>
          <button type="button" class="btn btn-primary btn-xs" @click="saveUserScopes">Salvar Escopos</button>
        </div>
      </div>

      <ScopeBuilder v-model="selectedScopes" :topics="topics" :subscriptions="subscriptions" />

      <div class="clients-list">
        <div v-for="u in apiUsers" :key="u.username" class="client-row">
          <div>
            <div class="mono"><strong>{{ u.username }}</strong> · {{ u.display_name }}</div>
            <div class="scopes-tags">
              <span v-for="sc in u.scopes" :key="sc" class="pill pill-accent mono">{{ sc }}</span>
            </div>
          </div>
          <div class="btn-group">
            <button type="button" class="btn btn-tertiary btn-xs" @click="startEditUserScopes(u)">Escopos</button>
            <button type="button" class="btn btn-tertiary btn-xs" @click="handleDeleteUser(u.username)">Excluir</button>
          </div>
        </div>
        <div v-if="apiUsers.length === 0" class="auth-hint">Nenhum usuário cadastrado.</div>
      </div>
    </template>

    <template v-else>
      <p class="auth-hint">
        Ao cadastrar ao menos um Client, a API passa a exigir autenticação automaticamente.
      </p>
      <form v-if="!editingClientId" class="auth-section" @submit.prevent="handleCreateClient">
        <div class="auth-grid">
          <input v-model="newClientId" class="input mono" placeholder="client_id (ex.: checkout-svc)" required />
          <input v-model="newClientName" class="input" placeholder="Nome (ex.: Checkout)" required />
          <button type="submit" class="btn btn-secondary btn-xs">+ Criar Client</button>
        </div>
      </form>
      <div v-else class="card-elevated edit-scopes-bar">
        <span class="mono">Editando permissões de: <strong>{{ editingClientId }}</strong></span>
        <div class="btn-group">
          <button type="button" class="btn btn-tertiary btn-xs" @click="cancelEditClientScopes">Cancelar</button>
          <button type="button" class="btn btn-primary btn-xs" @click="saveClientScopes">Salvar Escopos</button>
        </div>
      </div>

      <ScopeBuilder v-model="selectedScopes" :topics="topics" :subscriptions="subscriptions" />

      <div v-if="createdClientSecret" class="card-elevated">
        <div class="label">Client Secret gerado (copie agora — exibido apenas uma vez):</div>
        <div class="mono secret-box">{{ createdClientSecret.client_secret }}</div>
      </div>

      <div class="clients-list">
        <div v-for="c in apiClients" :key="c.client_id" class="client-row">
          <div>
            <div class="mono"><strong>{{ c.client_id }}</strong> · {{ c.name }}</div>
            <div class="scopes-tags">
              <span v-for="sc in c.scopes" :key="sc" class="pill pill-accent mono">{{ sc }}</span>
            </div>
          </div>
          <div class="btn-group">
            <button type="button" class="btn btn-tertiary btn-xs" @click="startEditClientScopes(c)">Escopos</button>
            <button type="button" class="btn btn-tertiary btn-xs" @click="handleDeleteClient(c.client_id)">Revogar</button>
          </div>
        </div>
        <div v-if="apiClients.length === 0" class="auth-hint">Nenhum client cadastrado.</div>
      </div>
    </template>
  </DetailModal>
</template>

<style scoped>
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
  gap: 8px;
}

.user-create-grid {
  display: grid;
  grid-template-columns: 1fr 1fr 1fr auto;
  gap: 8px;
}

@media (max-width: 640px) {
  .user-create-grid {
    grid-template-columns: 1fr;
  }
}

.auth-grid {
  display: grid;
  grid-template-columns: 1fr 1fr auto;
  gap: 8px;
}

@media (max-width: 560px) {
  .auth-grid {
    grid-template-columns: 1fr;
  }
}

.auth-divider {
  border-top: 1px solid var(--color-neutral-20);
}

.secret-box {
  word-break: break-all;
  padding: 8px;
  background-color: var(--color-surface);
  border: 1px solid var(--color-neutral-20);
  border-radius: var(--rounded-sm);
}

.clients-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 200px;
  overflow-y: auto;
}

.client-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 12px;
  background-color: var(--color-surface-subtle);
  border: 1px solid var(--color-neutral-20);
  border-radius: var(--rounded-md);
}

.scopes-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 4px;
}

.edit-scopes-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.btn-group {
  display: flex;
  gap: 6px;
}

.btn-xs {
  padding: 5px 10px;
  font-size: 12px;
}
</style>
