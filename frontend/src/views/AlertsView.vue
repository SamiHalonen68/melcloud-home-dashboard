<script setup>
import { ref, onMounted, watch } from 'vue'
import { api, bus, fmtTime } from '../api.js'

const activeOnly = ref(false)
const alerts = ref([])
const error = ref('')

const SEV = { info: 'Info', warning: 'Varoitus', critical: 'Kriittinen' }

async function load() {
  try {
    alerts.value = await api(`/alerts?active=${activeOnly.value}&limit=200`)
    error.value = ''
  } catch (e) {
    error.value = e.message
  }
}

async function ackAll() {
  await api('/alerts/ack', { method: 'POST', body: {} })
  await load()
  bus.alertsChanged++
}

onMounted(load)
watch(activeOnly, load)
</script>

<template>
  <div class="row between wrap" style="margin-bottom: 1rem">
    <h1>Hälytykset</h1>
    <div class="row">
      <label class="check"><input v-model="activeOnly" type="checkbox" /> Vain aktiiviset</label>
      <button :disabled="!alerts.some((a) => !a.acknowledged)" @click="ackAll">Kuittaa kaikki</button>
    </div>
  </div>
  <div v-if="error" class="banner">{{ error }}</div>
  <p v-if="!alerts.length" class="muted">Ei hälytyksiä.</p>

  <div v-for="a in alerts" :key="a.id" class="card" style="margin-bottom: .6rem"
       :style="{ opacity: a.acknowledged ? 0.65 : 1 }">
    <div class="row between wrap">
      <div class="row wrap">
        <span class="pill" :class="`sev-${a.severity}`">{{ SEV[a.severity] ?? a.severity }}</span>
        <b>{{ a.rule_name }}</b>
        <span v-if="a.active" class="pill sev-critical">aktiivinen</span>
        <span v-else-if="a.stateful && a.ts_resolved" class="pill" style="color: var(--ok)">ohi {{ fmtTime(a.ts_resolved) }}</span>
      </div>
      <span class="small muted">{{ fmtTime(a.ts_triggered) }}</span>
    </div>
    <div style="margin-top: .35rem">{{ a.message }}</div>
  </div>
</template>
