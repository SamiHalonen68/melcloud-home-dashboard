<script setup>
// +/- stepper. Sends the value only after 1.5 s without presses, so MELCloud doesn't
// get a command for every tap. After sending it shows "odottaa vahvistusta" (waiting for
// confirmation) until MELCloud reports the new value (max 90 s).
import { ref, watch, onUnmounted } from 'vue'

const props = defineProps({
  value: { type: Number, default: null },     // set point reported by the server
  step: { type: Number, default: 0.5 },
  min: { type: Number, required: true },
  max: { type: Number, required: true },
  digits: { type: Number, default: 1 },
  disabled: Boolean,
})
const emit = defineEmits(['commit'])

const local = ref(props.value)
const state = ref('idle')        // idle | editing | confirming
let editTimer = null
let confirmTimer = null

watch(() => props.value, (v) => {
  if (state.value === 'idle') local.value = v
  else if (state.value === 'confirming' && v != null && Math.abs(v - local.value) < 0.01) {
    clearTimeout(confirmTimer)
    state.value = 'idle'
  }
})

function bump(dir) {
  const base = local.value ?? props.min
  const next = Math.min(props.max, Math.max(props.min, Math.round((base + dir * props.step) / props.step) * props.step))
  local.value = next
  state.value = 'editing'
  clearTimeout(editTimer)
  clearTimeout(confirmTimer)
  editTimer = setTimeout(() => {
    state.value = 'confirming'
    emit('commit', next)
    confirmTimer = setTimeout(() => {   // if no confirmation arrives, fall back to the server's value
      state.value = 'idle'
      local.value = props.value
    }, 90000)
  }, 1500)
}

// Called by the parent if the command failed
function reset() {
  clearTimeout(editTimer)
  clearTimeout(confirmTimer)
  state.value = 'idle'
  local.value = props.value
}
defineExpose({ reset })

onUnmounted(() => { clearTimeout(editTimer); clearTimeout(confirmTimer) })

const LABELS = { idle: 'tavoite', editing: 'säädetään…', confirming: 'odottaa vahvistusta…' }
</script>

<template>
  <div class="row">
    <button class="icon" :disabled="disabled || local <= min" aria-label="Laske" @click="bump(-1)">−</button>
    <div class="tabular" style="min-width: 6.5rem; text-align: center">
      <div style="font-size: 1.5rem">{{ local == null ? '–' : local.toFixed(digits) }} °C</div>
      <div class="small" :style="{ color: state === 'idle' ? 'var(--muted)' : 'var(--accent)' }">
        {{ LABELS[state] }}
      </div>
    </div>
    <button class="icon" :disabled="disabled || local >= max" aria-label="Nosta" @click="bump(1)">+</button>
  </div>
</template>
