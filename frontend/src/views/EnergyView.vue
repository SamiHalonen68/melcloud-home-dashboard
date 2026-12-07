<script setup>
import { ref, computed, onMounted } from 'vue'
import { api, fmtTime } from '../api.js'
import BarChart from '../components/BarChart.vue'
import SpotPriceCard from '../components/SpotPriceCard.vue'

const RANGES = [{ d: 7, label: '7 vrk' }, { d: 30, label: '30 vrk' }, { d: 90, label: '90 vrk' }]
const days = ref(30)
const data = ref(null)
const error = ref('')
const refreshing = ref(false)

const fmtKwh = (v, digits = 1) =>
  v == null ? '–' : v.toLocaleString('fi-FI', { minimumFractionDigits: digits, maximumFractionDigits: digits })
const fmtC = (v) => (v == null ? null : `${v.toLocaleString('fi-FI', { maximumFractionDigits: 1 })} °C`)

// All days of the range, including those without a reading (empty slot in the chart)
const series = computed(() => {
  if (!data.value) return []
  const byDate = Object.fromEntries(data.value.days.map((d) => [d.date, d]))
  const out = []
  const end = new Date(`${data.value.end}T12:00:00`)
  for (let t = new Date(`${data.value.start}T12:00:00`); t <= end; t.setDate(t.getDate() + 1)) {
    const iso = `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, '0')}-${String(t.getDate()).padStart(2, '0')}`
    const d = byDate[iso]
    out.push({ date: iso, value: d?.kwh ?? null, temperature: d?.temperature ?? null })
  }
  return out
})

const measured = computed(() => data.value?.days ?? [])
const average = computed(() => (measured.value.length ? data.value.total_kwh / measured.value.length : null))
const latest = computed(() => measured.value.at(-1) ?? null)
const tooltipExtra = (d) => (d.temperature != null ? [`ulkona ${fmtC(d.temperature)}`] : [])

async function load() {
  try {
    data.value = await api(`/energy/daily?days=${days.value}`)
    error.value = ''
  } catch (e) {
    error.value = e.message
  }
}

async function refresh() {
  refreshing.value = true
  try {
    await api('/energy/refresh', { method: 'POST' })
  } catch (e) {
    error.value = e.message
  } finally {
    refreshing.value = false
  }
  await load()
}

function setRange(d) {
  days.value = d
  load()
}

onMounted(load)
</script>

<template>
  <h1 style="margin-bottom: 1rem">Sähkön hinta</h1>
  <SpotPriceCard />

  <div class="row between wrap" style="margin-bottom: 1rem">
    <h1>Sähkönkulutus</h1>
    <div v-if="data?.enabled" class="row wrap">
      <button v-for="r in RANGES" :key="r.d" :class="{ primary: days === r.d }" @click="setRange(r.d)">{{ r.label }}</button>
      <button :disabled="refreshing" @click="refresh">{{ refreshing ? 'Haetaan…' : 'Päivitä' }}</button>
    </div>
  </div>

  <div v-if="error" class="banner">{{ error }}</div>

  <div v-if="data && !data.enabled" class="card">
    <h2>Helen-yhteyttä ei ole määritetty</h2>
    <p class="muted" style="margin: 0">
      Lisää palvelimen asetuksiin Oma Helenin tunnukset <code>HELEN_USERNAME</code> ja <code>HELEN_PASSWORD</code>
      ja käynnistä palvelu uudelleen.
    </p>
  </div>

  <template v-else-if="data">
    <div v-if="data.last_error" class="banner warn">Helen-haku epäonnistui: {{ data.last_error }}</div>

    <div class="grid" style="margin-bottom: 1rem">
      <div class="card">
        <h2>Yhteensä {{ days }} vrk</h2>
        <div class="big tabular">{{ fmtKwh(data.total_kwh, 0) }} <span class="small muted">kWh</span></div>
        <div v-if="measured.length && measured.length < series.length" class="small muted">
          {{ measured.length }} päivän lukemat
        </div>
      </div>
      <div class="card">
        <h2>Keskimäärin</h2>
        <div class="big tabular">{{ fmtKwh(average) }} <span class="small muted">kWh/vrk</span></div>
      </div>
      <div class="card">
        <h2>Viimeisin päivä</h2>
        <div class="big tabular">{{ fmtKwh(latest?.kwh) }} <span class="small muted">kWh</span></div>
        <div v-if="latest" class="small muted">
          {{ new Date(`${latest.date}T12:00:00`).toLocaleDateString('fi-FI', { weekday: 'long', day: 'numeric', month: 'numeric' }) }}
        </div>
      </div>
    </div>

    <div class="card">
      <h2>Kulutus päivittäin (kWh)</h2>
      <p v-if="!measured.length" class="muted" style="margin: 0">
        Ei vielä kulutusdataa. Helen julkaisee lukemat noin vuorokauden viiveellä.
      </p>
      <template v-else>
        <BarChart :days="series" unit="kWh" :extra="tooltipExtra" />
        <details style="margin-top: .75rem">
          <summary class="small muted" style="cursor: pointer">Näytä taulukkona</summary>
          <table class="small" style="margin-top: .5rem">
            <thead><tr><th>Päivä</th><th style="text-align: right">kWh</th><th style="text-align: right">Ulkona</th></tr></thead>
            <tbody>
              <tr v-for="d in [...measured].reverse()" :key="d.date">
                <td>{{ new Date(`${d.date}T12:00:00`).toLocaleDateString('fi-FI', { weekday: 'short', day: 'numeric', month: 'numeric' }) }}</td>
                <td class="tabular" style="text-align: right">{{ fmtKwh(d.kwh, 2) }}</td>
                <td class="tabular muted" style="text-align: right">{{ fmtC(d.temperature) ?? '–' }}</td>
              </tr>
            </tbody>
          </table>
        </details>
      </template>
      <p class="small muted" style="margin: .75rem 0 0">
        Lähde: Oma Helen<span v-if="data.last_fetch"> · haettu {{ fmtTime(data.last_fetch) }}</span>
      </p>
    </div>
  </template>
</template>
