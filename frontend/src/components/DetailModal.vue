<script setup lang="ts">
import { onMounted, onUnmounted } from "vue";

const props = defineProps<{
  open: boolean;
  eyebrow?: string;
  title: string;
}>();

const emit = defineEmits<{
  (e: "close"): void;
}>();

function onKeyDown(e: KeyboardEvent) {
  if (props.open && e.key === "Escape") {
    emit("close");
  }
}

onMounted(() => window.addEventListener("keydown", onKeyDown));
onUnmounted(() => window.removeEventListener("keydown", onKeyDown));
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="modal-backdrop" @click.self="emit('close')">
      <div class="modal-card" role="dialog" aria-modal="true" :aria-label="title">
        <div class="modal-header">
          <div>
            <span v-if="eyebrow" class="eyebrow">{{ eyebrow }}</span>
            <h3 class="modal-title">{{ title }}</h3>
          </div>
          <button type="button" class="btn btn-tertiary btn-xs" @click="emit('close')">
            Fechar
          </button>
        </div>
        <div class="modal-content">
          <slot />
        </div>
        <div v-if="$slots.actions" class="modal-actions">
          <slot name="actions" />
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 100;
  background-color: rgba(13, 21, 28, 0.72);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
}

.modal-card {
  width: 100%;
  max-width: 640px;
  max-height: 85vh;
  display: flex;
  flex-direction: column;
  background-color: var(--color-surface);
  color: var(--color-neutral);
  border: 1px solid var(--color-neutral-20);
  border-radius: var(--rounded-lg);
  padding: 24px;
}

.modal-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
}

.modal-title {
  margin: 4px 0 0;
  font-size: 20px;
  font-weight: 700;
  color: var(--color-neutral);
}

.modal-content {
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.modal-actions {
  margin-top: 20px;
  padding-top: 14px;
  border-top: 1px solid var(--color-neutral-20);
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}

.btn-xs {
  padding: 5px 12px;
  font-size: 12px;
}
</style>
