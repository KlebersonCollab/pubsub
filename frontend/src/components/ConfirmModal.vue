<script setup lang="ts">
import { onMounted, onUnmounted } from "vue";

const props = defineProps<{
  open: boolean;
  title: string;
  message: string;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
}>();

const emit = defineEmits<{
  (e: "confirm"): void;
  (e: "cancel"): void;
}>();

function onKeyDown(e: KeyboardEvent) {
  if (props.open && e.key === "Escape") {
    emit("cancel");
  }
}

onMounted(() => window.addEventListener("keydown", onKeyDown));
onUnmounted(() => window.removeEventListener("keydown", onKeyDown));
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="modal-backdrop" @click.self="emit('cancel')">
      <div class="modal-card" role="dialog" aria-modal="true" :aria-label="title">
        <div class="modal-header">
          <span class="eyebrow">{{ danger ? "Confirmação" : "Atenção" }}</span>
          <h3 class="modal-title">{{ title }}</h3>
        </div>
        <p class="modal-body">{{ message }}</p>
        <div class="modal-actions">
          <button type="button" class="btn btn-tertiary" @click="emit('cancel')">
            {{ cancelLabel ?? "Cancelar" }}
          </button>
          <button
            type="button"
            class="btn"
            :class="danger ? 'btn-danger-solid' : 'btn-primary'"
            @click="emit('confirm')"
          >
            {{ confirmLabel ?? "Confirmar" }}
          </button>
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
  max-width: 440px;
  background-color: var(--color-surface);
  color: var(--color-neutral);
  border: 1px solid var(--color-neutral-20);
  border-radius: var(--rounded-lg);
  padding: 24px;
}

.modal-header {
  margin-bottom: 10px;
}

.modal-title {
  margin: 4px 0 0;
  font-size: 20px;
  font-weight: 700;
  color: var(--color-neutral);
}

.modal-body {
  margin: 0 0 24px;
  font-size: 14.5px;
  line-height: 22px;
  color: var(--color-neutral-80);
}

.modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}

.btn-danger-solid {
  background-color: var(--color-error);
  color: var(--color-on-surface);
}

.btn-danger-solid:hover {
  opacity: 0.9;
}
</style>
