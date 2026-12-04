<script setup>
import { ref, computed, onMounted } from 'vue'
import { api } from '../api.js'

const rules = ref([])
const meta = ref({ types: [], severities: [], metrics: {} })
const editing = ref(null)        // copy being edited, or null
const error = ref('')

const TYPE_LABELS = {
  below: 'Alittaa rajan',
  above: 'Ylittää rajan',
  change: 'Arvo muuttuu',
  error: 'Laitevirhe',
  offline: 'Ei yhteyttä',
}
const SEV_LABELS = { info: 'Info', warning: 'Varoitus', critical: 'Kriittinen' }

const needsMetric = computed(() => ['below', 'above', 'change'].includes(editing.value?.type))
const needsThreshold = computed(() => ['below', 'above', 'offline'].includes(editing.value?.type))
const isThreshold = computed(() => ['below', 'above'].includes(editing.value?.type))

const metricOptions = computed(() => {
  const all = Object.entries(meta.value.metrics)
  if (isThreshold.value) return all.filter(([k]) => /temp|tank\.|^sensor\./.test(k))   // numeric only
  return all
})

// Sensor humidity channels (sensor.<id>.h) are percentages, the others temperatures
const unitOf = (metric) => (/^sensor\..+\.h$/.test(metric ?? '') ? '%' : '°C')

async function load() {
  try {
    ;[rules.value, meta.value] = await Promise.all([api('/rules'), api('/rules/meta')])
  } catch (e) {
    error.value = e.message
  }
}

function describe(r) {
  const m = meta.value.metrics[r.metric] ?? r.metric
  switch (r.type) {
    case 'below': return `${m} < ${r.threshold} ${unitOf(r.metric)}${r.min_duration_s ? `, ${Math.round(r.min_duration_s / 60)} min` : ''}`
    case 'above': return `${m} > ${r.threshold} ${unitOf(r.metric)}${r.min_duration_s ? `, ${Math.round(r.min_duration_s / 60)} min` : ''}`
    case 'change': return `${m} muuttuu${r.external_only ? ' (vain ulkoiset muutokset)' : ''}`
    case 'offline': return `Ei dataa ${r.threshold} min`
    default: return 'Laite ilmoittaa virhekoodin'
  }
}

function newRule() {
  editing.value = {
    id: null, name: '', type: 'below', metric: 'zone1.room_temp', threshold: 19,
    hysteresis: 0.5, min_duration_s: 600, external_only: true, cooldown_s: 0,
    severity: 'warning', enabled: true, device_id: null,
  }
}

async function save() {
  const { id, ...body } = editing.value
  if (!needsMetric.value) body.metric = null
  try {
    if (id) await api(`/rules/${id}`, { method: 'PUT', body })
    else await api('/rules', { method: 'POST', body })
    editing.value = null
    error.value = ''
    await load()
  } catch (e) {
    error.value = e.message
  }
}

async function remove(r) {
  if (!confirm(`Poistetaanko sääntö "${r.name}"?`)) return
  await api(`/rules/${r.id}`, { method: 'DELETE' })
  await load()
}

async function toggle(r) {
  const { id, ...body } = r
  await api(`/rules/${id}`, { method: 'PUT', body: { ...body, enabled: !r.enabled } })
  await load()
}

onMounted(load)
</script>

<template>
  <div class="row between" style="margin-bottom: 1rem">
    <h1>Hälytyssäännöt</h1>
    <button class="primary" @click="newRule">+ Uusi sääntö</button>
  </div>
  <div v-if="error" class="banner">{{ error }}</div>

  <!-- Edit form -->
  <div v-if="editing" class="card" style="margin-bottom: 1rem; border-color: var(--accent)">
    <h2>{{ editing.id ? 'Muokkaa sääntöä' : 'Uusi sääntö' }}</h2>
    <form @submit.prevent="save">
      <div class="field">
        <label>Nimi</label>
        <input v-model="editing.name" required maxlength="120" placeholder="esim. Olohuone liian kylmä" />
      </div>
      <div class="grid" style="gap: .8rem">
        <div class="field">
          <label>Tyyppi</label>
          <select v-model="editing.type">
            <option v-for="t in meta.types" :key="t" :value="t">{{ TYPE_LABELS[t] ?? t }}</option>
          </select>
        </div>
        <div v-if="needsMetric" class="field">
          <label>Suure</label>
          <select v-model="editing.metric">
            <option v-for="[k, label] in metricOptions" :key="k" :value="k">{{ label }}</option>
          </select>
        </div>
        <div v-if="needsThreshold" class="field">
          <label>{{ editing.type === 'offline' ? 'Raja (minuuttia)' : `Raja (${unitOf(editing.metric)})` }}</label>
          <input v-model.number="editing.threshold" type="number" step="0.5" required />
        </div>
        <div v-if="isThreshold" class="field">
          <label>Hystereesi ({{ unitOf(editing.metric) }}) – paljonko arvon pitää palautua</label>
          <input v-model.number="editing.hysteresis" type="number" step="0.1" min="0" />
        </div>
        <div v-if="isThreshold" class="field">
          <label>Kesto ennen hälytystä (min)</label>
          <input :value="Math.round(editing.min_duration_s / 60)" type="number" min="0"
                 @input="editing.min_duration_s = Number($event.target.value) * 60" />
        </div>
        <div v-if="editing.type === 'change'" class="field">
          <label>Hälytysten väli vähintään (min)</label>
          <input :value="Math.round(editing.cooldown_s / 60)" type="number" min="0"
                 @input="editing.cooldown_s = Number($event.target.value) * 60" />
        </div>
        <div class="field">
          <label>Vakavuus</label>
          <select v-model="editing.severity">
            <option v-for="s in meta.severities" :key="s" :value="s">{{ SEV_LABELS[s] ?? s }}</option>
          </select>
        </div>
      </div>
      <label v-if="editing.type === 'change'" class="check field">
        <input v-model="editing.external_only" type="checkbox" />
        Vain muualta tehdyt muutokset (huonesäädin, MELCloud-sovellus)
      </label>
      <label class="check field"><input v-model="editing.enabled" type="checkbox" /> Käytössä</label>
      <div class="row">
        <button class="primary" type="submit">Tallenna</button>
        <button type="button" @click="editing = null">Peruuta</button>
      </div>
    </form>
  </div>

  <!-- List -->
  <div v-for="r in rules" :key="r.id" class="card" style="margin-bottom: .6rem" :style="{ opacity: r.enabled ? 1 : 0.55 }">
    <div class="row between wrap">
      <div>
        <div class="row wrap">
          <b>{{ r.name }}</b>
          <span class="pill" :class="`sev-${r.severity}`">{{ SEV_LABELS[r.severity] }}</span>
          <span v-if="!r.enabled" class="pill">pois käytöstä</span>
        </div>
        <div class="small muted" style="margin-top: .2rem">{{ describe(r) }}</div>
      </div>
      <div class="row">
        <button @click="toggle(r)">{{ r.enabled ? 'Poista käytöstä' : 'Ota käyttöön' }}</button>
        <button @click="editing = { ...r }">Muokkaa</button>
        <button class="danger" @click="remove(r)">Poista</button>
      </div>
    </div>
  </div>
</template>
