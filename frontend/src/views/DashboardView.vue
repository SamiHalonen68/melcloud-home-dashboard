<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { api, fmtTemp, fmtTime, STATUS_LABELS } from '../api.js'
import TempStepper from '../components/TempStepper.vue'

const status = ref(null)
const error = ref('')
const toast = ref('')
const steppers = ref({})
let timer = null

const devices = computed(() => status.value?.devices ?? [])
const sensors = computed(() => status.value?.sensors ?? [])
const limits = computed(() => status.value?.limits ?? { zone_min: 10, zone_max: 28, tank_min: 40, tank_max: 60, allow_power_off: false })

async function load() {
  try {
    status.value = await api('/status')
    error.value = ''
  } catch (e) {
    error.value = e.message
  }
}

function flash(msg) {
  toast.value = msg
  setTimeout(() => { if (toast.value === msg) toast.value = '' }, 4000)
}

async function send(path, body, stepperKey) {
  try {
    await api(path, { method: 'POST', body })
    // the server re-fetches the state in ~15 s; fetch after it
    setTimeout(load, 17000)
    return true
  } catch (e) {
    flash(`Virhe: ${e.message}`)
    if (stepperKey) steppers.value[stepperKey]?.reset()
    return false
  }
}

const setZone = (d, z, t) => send(`/devices/${d.device_id}/zones/${z.index}/target`, { temperature: t }, `${d.device_id}-z${z.index}`)
const setTank = (d, t) => send(`/devices/${d.device_id}/tank/target`, { temperature: t }, `${d.device_id}-tank`)

async function toggleForced(d) {
  if (await send(`/devices/${d.device_id}/forced-hot-water`, { enabled: !d.forced_hot_water })) {
    flash(d.forced_hot_water ? 'Pakotettu käyttövesi pois' : 'Pakotettu käyttövesi käynnistetty')
  }
}

async function togglePower(d) {
  const msg = d.power
    ? 'Sammutetaanko lämpöpumppu? Tämä pysäyttää kaikki vyöhykkeet JA käyttöveden lämmityksen.'
    : 'Käynnistetäänkö lämpöpumppu?'
  if (!confirm(msg)) return
  await send(`/devices/${d.device_id}/power`, { enabled: !d.power })
}

function stale(d) {
  return d.data_age_s != null && d.data_age_s > 300
}

onMounted(() => {
  load()
  timer = setInterval(load, 20000)
})
onUnmounted(() => clearInterval(timer))
</script>

<template>
  <div v-if="error" class="banner">{{ error }}</div>
  <div v-if="status?.last_error" class="banner warn">
    MELCloud-yhteysongelma: {{ status.last_error }}
  </div>
  <div v-if="toast" class="banner warn">{{ toast }}</div>

  <p v-if="!status && !error" class="muted">Ladataan…</p>
  <p v-else-if="status && !devices.length" class="muted">
    Laitteita ei ole vielä haettu. Ensimmäinen haku tehdään heti käynnistyksen jälkeen.
  </p>

  <section v-for="d in devices" :key="d.device_id" style="margin-bottom: 1.5rem">
    <div class="row between wrap" style="margin-bottom: .75rem">
      <div>
        <h1>{{ d.name }}</h1>
        <div class="small muted">
          {{ STATUS_LABELS[d.operation_status] ?? d.operation_status ?? '–' }}
          · päivitetty {{ fmtTime(d.ts) }}
          <span v-if="stale(d)" style="color: var(--warning)"> (vanhaa dataa)</span>
        </div>
      </div>
      <div class="row">
        <span v-if="d.error_code" class="pill sev-critical">Virhe {{ d.error_code }}</span>
        <!-- Switching off is disabled by default (ALLOW_POWER_OFF), so a running unit only shows its state -->
        <span v-if="d.power && !limits.allow_power_off" class="pill" title="Sammutus Lammosta on estetty">Virta päällä</span>
        <button v-else-if="d.power" class="danger" @click="togglePower(d)">Sammuta</button>
        <button v-else class="primary" @click="togglePower(d)">Käynnistä lämpöpumppu</button>
      </div>
    </div>

    <div class="grid">
      <div v-for="z in d.zones" :key="z.index" class="card">
        <h2>Vyöhyke {{ z.index }}</h2>
        <div class="row between wrap">
          <div>
            <div class="big tabular" style="color: var(--accent)">{{ fmtTemp(z.room_temp) }}</div>
            <div class="small muted">huonelämpö</div>
          </div>
          <TempStepper
            :ref="(el) => (steppers[`${d.device_id}-z${z.index}`] = el)"
            :value="z.target_temp" :step="0.5" :min="limits.zone_min" :max="limits.zone_max"
            :disabled="!d.power"
            @commit="(t) => setZone(d, z, t)"
          />
        </div>
      </div>

      <div class="card">
        <h2>Käyttövesi</h2>
        <div class="row between wrap">
          <div>
            <div class="big tabular" style="color: var(--water)">{{ fmtTemp(d.tank_temp) }}</div>
            <div class="small muted">varaaja</div>
          </div>
          <TempStepper
            :ref="(el) => (steppers[`${d.device_id}-tank`] = el)"
            :value="d.tank_target" :step="1" :digits="0" :min="limits.tank_min" :max="limits.tank_max"
            @commit="(t) => setTank(d, t)"
          />
        </div>
        <label class="check" style="margin-top: .9rem">
          <input type="checkbox" :checked="d.forced_hot_water" @change="toggleForced(d)" />
          Pakotettu käyttöveden lämmitys
        </label>
      </div>

      <div v-if="d.outdoor_temp != null" class="card">
        <h2>Ulkona</h2>
        <div class="big tabular" style="color: var(--outdoor)">{{ fmtTemp(d.outdoor_temp) }}</div>
      </div>
    </div>
  </section>

  <section v-if="sensors.length" style="margin-bottom: 1.5rem">
    <div class="row between wrap" style="margin-bottom: .75rem">
      <h1>Anturit</h1>
      <span v-if="status?.sensor_error" class="small" style="color: var(--warning)">
        Haku epäonnistui: {{ status.sensor_error }}
      </span>
    </div>
    <div class="grid">
      <div v-for="s in sensors" :key="s.id" class="card" :style="{ opacity: s.stale ? 0.6 : 1 }">
        <div class="row between">
          <h2>{{ s.name }}</h2>
          <div class="row" style="gap: .3rem">
            <span v-if="s.low_battery" class="pill sev-warning">paristo vähissä</span>
            <span v-if="s.stale" class="pill">ei tuoretta dataa</span>
          </div>
        </div>
        <div v-for="c in s.channels" :key="c.key" class="row between">
          <span class="muted">{{ c.label }}</span>
          <span class="tabular" style="font-size: 1.35rem"
                :style="{ color: c.unit === '%' ? 'var(--water)' : 'var(--accent)' }">
            {{ c.value.toFixed(1) }} {{ c.unit }}
          </span>
        </div>
        <div class="small muted" style="margin-top: .4rem">mitattu {{ fmtTime(s.ts) }}</div>
      </div>
    </div>
  </section>
</template>
