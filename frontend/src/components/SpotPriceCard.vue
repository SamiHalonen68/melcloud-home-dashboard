<script setup>
// Day-ahead spot prices for today and tomorrow (GET /api/spot/prices), c/kWh incl. VAT.
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { api, fmtTime } from '../api.js'
import PriceChart from './PriceChart.vue'

const SOURCES = { entsoe: 'ENTSO-E', elering: 'Elering (Nord Pool)' }

const data = ref(null)
const error = ref('')
const selected = ref(0)          // 0 = today, 1 = tomorrow
const now = ref(Date.now())

const hm = new Intl.DateTimeFormat('fi-FI', { timeZone: 'Europe/Helsinki', hour: '2-digit', minute: '2-digit' })
const fmtC = (v) => (v == null ? '–' : v.toLocaleString('fi-FI', { minimumFractionDigits: 2, maximumFractionDigits: 2 }))
const fmtSpan = (p) => `${hm.format(Date.parse(p.ts))}–${hm.format(Date.parse(p.ts) + p.minutes * 60000)}`

const day = computed(() => data.value?.days?.[selected.value] ?? null)
const hasTomorrow = computed(() => (data.value?.days?.length ?? 0) > 1)

async function load() {
  try {
    data.value = await api('/spot/prices?days=2')
    error.value = ''
    if (selected.value === 1 && !hasTomorrow.value) selected.value = 0
  } catch (e) {
    error.value = e.message
  }
}

let timer = null
onMounted(() => {
  load()
  // Move the "now" marker every minute; reload every 15 min (tomorrow's prices, new day)
  let ticks = 0
  timer = setInterval(() => {
    now.value = Date.now()
    if (++ticks % 15 === 0) load()
  }, 60000)
})
onUnmounted(() => clearInterval(timer))
</script>

<template>
  <div>
  <div v-if="error" class="banner">Pörssihinnat: {{ error }}</div>

  <div v-if="data?.enabled" class="card" style="margin-bottom: 1rem">
    <div class="row between wrap" style="margin-bottom: .5rem">
      <h2 style="margin: 0">Pörssisähkö (c/kWh, sis. ALV {{ data.vat_pct.toLocaleString('fi-FI') }} %)</h2>
      <div class="row">
        <button :class="{ primary: selected === 0 }" @click="selected = 0">Tänään</button>
        <button :class="{ primary: selected === 1 }" :disabled="!hasTomorrow" @click="selected = 1">Huomenna</button>
      </div>
    </div>

    <div v-if="data.last_error" class="banner warn">Hintojen haku epäonnistui: {{ data.last_error }}</div>

    <p v-if="!day" class="muted" style="margin: 0">Ei vielä hintoja.</p>
    <template v-else>
      <div class="stats">
        <div v-if="selected === 0 && data.current">
          <div class="small muted">Nyt {{ fmtSpan(data.current) }}</div>
          <div class="big tabular" style="color: var(--accent)">{{ fmtC(data.current.price) }}</div>
        </div>
        <div>
          <div class="small muted">Keskihinta</div>
          <div class="mid tabular">{{ fmtC(day.avg) }}</div>
        </div>
        <div>
          <div class="small muted">Halvin {{ fmtSpan(day.min) }}</div>
          <div class="mid tabular">{{ fmtC(day.min.price) }}</div>
        </div>
        <div>
          <div class="small muted">Kallein {{ fmtSpan(day.max) }}</div>
          <div class="mid tabular">{{ fmtC(day.max.price) }}</div>
        </div>
      </div>
      <PriceChart :prices="day.prices" :avg="day.avg" :now="now" />
      <p v-if="!day.complete" class="small muted" style="margin: .5rem 0 0">Päivän hinnat ovat vielä osittaiset.</p>
    </template>

    <p class="small muted" style="margin: .75rem 0 0">
      <span v-if="!hasTomorrow">Huomisen hinnat julkaistaan noin klo 14. · </span>
      Lähde: {{ SOURCES[data.source] ?? data.source }}<span v-if="data.fallback_reason"
        :title="data.fallback_reason"> (varalähde, ensisijainen lähde ei vastannut)</span><span v-if="data.last_fetch"> · haettu {{ fmtTime(data.last_fetch) }}</span>
    </p>
  </div>
  </div>
</template>

<style scoped>
.stats { display: flex; flex-wrap: wrap; gap: .5rem 2rem; align-items: flex-end; margin-bottom: .75rem; }
.mid { font-size: 1.5rem; font-weight: 400; }
</style>
