<script setup lang="ts">
import type { Subscription, Topic } from "../types/pubsub";

const props = defineProps<{
  modelValue: string[];
  topics: Topic[];
  subscriptions: Subscription[];
}>();

const emit = defineEmits<{
  (e: "update:modelValue", scopes: string[]): void;
}>();

function toggleScope(scope: string) {
  if (scope === "admin") {
    emit("update:modelValue", props.modelValue.includes("admin") ? [] : ["admin"]);
    return;
  }
  const withoutAdmin = props.modelValue.filter((s) => s !== "admin");
  if (withoutAdmin.includes(scope)) {
    emit(
      "update:modelValue",
      withoutAdmin.filter((s) => s !== scope),
    );
  } else {
    emit("update:modelValue", [...withoutAdmin, scope]);
  }
}
</script>

<template>
  <div class="scopes-builder">
    <label class="scope-check">
      <input
        type="checkbox"
        :checked="modelValue.includes('admin')"
        @change="toggleScope('admin')"
      />
      <span><strong>Admin</strong> (acesso total: tópicos, assinaturas, DLQ e usuários/clients atuais e futuros)</span>
    </label>

    <template v-if="!modelValue.includes('admin')">
      <div class="scopes-group">
        <div class="label">Permissões Globais (incluem tópicos/assinaturas futuros)</div>
        <div class="scopes-checks-grid">
          <label class="scope-check">
            <input
              type="checkbox"
              :checked="modelValue.includes('topic:write:*')"
              @change="toggleScope('topic:write:*')"
            />
            <span>Criar/Editar/Excluir Tópicos</span>
          </label>
          <label class="scope-check">
            <input
              type="checkbox"
              :checked="modelValue.includes('topic:publish:*')"
              @change="toggleScope('topic:publish:*')"
            />
            <span>Publicar em todos os Tópicos</span>
          </label>
          <label class="scope-check">
            <input
              type="checkbox"
              :checked="modelValue.includes('sub:write:*')"
              @change="toggleScope('sub:write:*')"
            />
            <span>Criar/Editar/Excluir Assinaturas</span>
          </label>
          <label class="scope-check">
            <input
              type="checkbox"
              :checked="modelValue.includes('sub:consume:*')"
              @change="toggleScope('sub:consume:*')"
            />
            <span>Consumir todas as Assinaturas</span>
          </label>
          <label class="scope-check">
            <input
              type="checkbox"
              :checked="modelValue.includes('dlq:manage:*')"
              @change="toggleScope('dlq:manage:*')"
            />
            <span>Gerenciar DLQ (Replay/Descartar)</span>
          </label>
        </div>
      </div>

      <div v-if="topics.length > 0" class="scopes-group">
        <div class="label">Por Tópico</div>
        <div v-for="t in topics" :key="t.name" class="scope-resource-row">
          <span class="mono">{{ t.name }}</span>
          <div class="scope-resource-checks">
            <label class="scope-check">
              <input
                type="checkbox"
                :checked="modelValue.includes(`topic:publish:${t.name}`)"
                @change="toggleScope(`topic:publish:${t.name}`)"
              />
              <span>Publicar</span>
            </label>
            <label class="scope-check">
              <input
                type="checkbox"
                :checked="modelValue.includes(`topic:read:${t.name}`)"
                @change="toggleScope(`topic:read:${t.name}`)"
              />
              <span>Ler</span>
            </label>
            <label class="scope-check">
              <input
                type="checkbox"
                :checked="modelValue.includes(`topic:write:${t.name}`)"
                @change="toggleScope(`topic:write:${t.name}`)"
              />
              <span>Editar/Excluir</span>
            </label>
          </div>
        </div>
      </div>

      <div v-if="subscriptions.length > 0" class="scopes-group">
        <div class="label">Por Assinatura</div>
        <div v-for="s in subscriptions" :key="s.name" class="scope-resource-row">
          <span class="mono">{{ s.name }} <small>({{ s.topic_name }})</small></span>
          <div class="scope-resource-checks">
            <label class="scope-check">
              <input
                type="checkbox"
                :checked="modelValue.includes(`sub:consume:${s.name}`)"
                @change="toggleScope(`sub:consume:${s.name}`)"
              />
              <span>Assinar/Consumir</span>
            </label>
            <label class="scope-check">
              <input
                type="checkbox"
                :checked="modelValue.includes(`sub:write:${s.name}`)"
                @change="toggleScope(`sub:write:${s.name}`)"
              />
              <span>Editar/Excluir</span>
            </label>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.scopes-builder {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 12px;
  background-color: var(--color-surface-subtle);
  border: 1px solid var(--color-neutral-20);
  border-radius: var(--rounded-md);
}

.scopes-group {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding-top: 8px;
  border-top: 1px solid var(--color-neutral-20);
}

.scopes-checks-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: 6px;
}

.scope-check {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: var(--color-neutral);
  cursor: pointer;
}

.scope-resource-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 6px 10px;
  background-color: var(--color-surface);
  border: 1px solid var(--color-neutral-20);
  border-radius: var(--rounded-sm);
}

.scope-resource-checks {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
}
</style>
