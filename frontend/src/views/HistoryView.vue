<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import { api } from '../api.js'
import LineChart from '../components/LineChart.vue'

const RANGES = [
  { h: 6, label: '6 h' }, { h: 24, label: '24 h' }, { h: 72, label: '3 vrk' },
  { h: 168, label: 'Viikko' }, { h: 720, label: '30 vrk' },
]
const hours = ref(24)
const devices = ref([])
const sensors = ref([])
const source = ref(null)       // { kind: 'device' | 'sensor', id }
const points = ref([])
const error = ref('')

const roomSeries = [
  { key: 'zone1_room', label: 'Vyöhyke 1', color: 'var(--accent)' },
  { key: 'zone1_target', label: 'V1 tavoite', color: 'var(--accent)', dashed: true },
  { key: 'zone2_room', label: 'Vyöhyke 2', color: '#c77dff' },
  { key: 'zone2_target', label: 'V2 tavoite', color: '#c77dff', dashed: true },
]
const tankSeries = [
  { key: 'tank_temp', label: 'Käyttövesi', color: 'var(--water)' },
  { key: 'tank_target', label: 'Tavoite', color: 'var(--water)', dashed: true },
]
const outdoorSeries = [{ key: 'outdoor_temp', label: 'Ulkolämpötila', color: 'var(--outdoor)' }]

// Sensor channels: temperatures in one chart, humidity in its own
const SENSOR_COLORS = ['var(--accent)', 'var(--outdoor)', '#c77dff', '#5fd38d']
const currentSensor = computed(() =>
  source.value?.kind === 'sensor' ? sensors.value.find((s) => s.id === source.value.id) : null)
const sensorTempSeries = computed(() =>
  (currentSensor.value?.channels ?? []).filter((c) => c.unit !== '%')
    .map((c, i) => ({ key: c.key, label: c.label, color: SENSOR_COLORS[i % SENSOR_COLORS.length] })))
const sensorHumSeries = computed(() =>
  (currentSensor.value?.channels ?? []).filter((c) => c.unit === '%')
    .map((c) => ({ key: c.key, label: `${c.label} (%)`, color: 'var(--water)' })))

const sources = computed(() => [
  ...devices.value.map((d) => ({ kind: 'device', id: d.device_id, label: d.name })),
  ...sensors.value.map((s) => ({ kind: 'sensor', id: s.id, label: `Anturi: ${s.name}` })),
])

async function load() {
  if (!source.value) return
  const { kind, id } = source.value
  const path = kind === 'sensor' ? `/sensors/${encodeURIComponent(id)}/history` : `/devices/${encodeURIComponent(id)}/history`
  try {
    points.value = await api(`${path}?hours=${hours.value}`)
    error.value = ''
  } catch (e) {
    error.value = e.message
  }
}

onMounted(async () => {
  const s = await api('/status')
  devices.value = s.devices
  sensors.value = s.sensors ?? []
  source.value = sources.value[0] ?? null
  load()
})
watch([hours, source], load)
</script>

<template>
  <div class="row between wrap" style="margin-bottom: 1rem">
    <h1>Historia</h1>
    <div class="row wrap">
      <select v-if="sources.length > 1" v-model="source" style="width: auto">
        <option v-for="o in sources" :key="o.kind + o.id" :value="o">{{ o.label }}</option>
      </select>
      <button v-for="r in RANGES" :key="r.h" :class="{ primary: hours === r.h }" @click="hours = r.h">{{ r.label }}</button>
    </div>
  </div>
  <div v-if="error" class="banner">{{ error }}</div>

  <template v-if="source?.kind === 'sensor'">
    <div class="card" style="margin-bottom: 1rem">
      <h2>Lämpötilat</h2>
      <LineChart :points="points" :series="sensorTempSeries" />
    </div>
    <div v-if="sensorHumSeries.length" class="card">
      <h2>Kosteus</h2>
      <LineChart :points="points" :series="sensorHumSeries" :height="160" />
    </div>
  </template>

  <template v-else>
    <div class="card" style="margin-bottom: 1rem">
      <h2>Huonelämpötilat</h2>
      <LineChart :points="points" :series="roomSeries" />
    </div>
    <div class="card" style="margin-bottom: 1rem">
      <h2>Käyttövesi</h2>
      <LineChart :points="points" :series="tankSeries" />
    </div>
    <div v-if="points.some((p) => p.outdoor_temp != null)" class="card">
      <h2>Ulkolämpötila</h2>
      <LineChart :points="points" :series="outdoorSeries" :height="160" />
    </div>
  </template>
</template>
