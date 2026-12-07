<script setup>
// Lightweight SVG bar chart for daily values without external libraries.
// days: [{ date: 'YYYY-MM-DD', value: number | null, prev?: { date, value } | null, ... }] – a missing day = an empty slot.
// prev (optional) is a comparison value (e.g. a year earlier), drawn as a horizontal marker over the slot.
// Bars at most 24 px wide, rounded top, square base; hover shows the day's details.
import { computed, ref, onMounted, onUnmounted } from 'vue'

const props = defineProps({
  days: { type: Array, default: () => [] },
  unit: { type: String, default: '' },
  color: { type: String, default: 'var(--energy)' },
  height: { type: Number, default: 240 },
  digits: { type: Number, default: 1 },
  // Extra tooltip lines: (day) => ['ulkona −9,5 °C', ...]
  extra: { type: Function, default: null },
  // Tooltip label of the comparison value (days[i].prev)
  prevLabel: { type: String, default: 'vertailu' },
  prevColor: { type: String, default: 'var(--text)' },
})

const PAD = { l: 40, r: 8, t: 12, b: 26 }
const MAX_BAR = 24
const R = 4
const hover = ref(null)

// Drawn at the container's real width so text stays 12 px on phones too
const root = ref(null)
const W = ref(800)
let ro = null
onMounted(() => {
  ro = new ResizeObserver(([e]) => { if (e.contentRect.width > 0) W.value = Math.round(e.contentRect.width) })
  ro.observe(root.value)
})
onUnmounted(() => ro?.disconnect())

const plotW = computed(() => W.value - PAD.l - PAD.r)
const plotH = computed(() => props.height - PAD.t - PAD.b)
const slot = computed(() => plotW.value / Math.max(1, props.days.length))
const barW = computed(() => Math.max(2, Math.min(MAX_BAR, slot.value - 2)))   // at least a 2 px gap between bars

const yMax = computed(() => {
  const max = Math.max(0, ...props.days.map((d) => Math.max(d.value ?? 0, d.prev?.value ?? 0)))
  if (max <= 0) return 1
  const step = niceStep(max / 4)
  return Math.ceil(max / step) * step
})

function niceStep(raw) {
  const p = 10 ** Math.floor(Math.log10(raw))
  const n = raw / p
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p
}

const yTicks = computed(() => {
  const step = niceStep(yMax.value / 4)
  const out = []
  for (let v = 0; v <= yMax.value + 1e-9; v += step) out.push(+v.toFixed(6))
  return out
})

const y = (v) => PAD.t + (1 - v / yMax.value) * plotH.value
const slotX = (i) => PAD.l + i * slot.value

// Bar: rounded top, square base (starts at the zero line)
function barPath(i, v) {
  const w = barW.value
  const x0 = slotX(i) + (slot.value - w) / 2
  const x1 = x0 + w
  const yb = y(0)
  const yt = y(v)
  const r = Math.min(R, w / 2, Math.max(0, yb - yt))
  return `M${x0},${yb}V${yt + r}Q${x0},${yt} ${x0 + r},${yt}H${x1 - r}Q${x1},${yt} ${x1},${yt + r}V${yb}Z`
}

// Comparison marker: a bit wider than the bar so it shows over a taller bar too
function prevLine(i, v) {
  const w = Math.min(barW.value + 6, slot.value)
  const x0 = slotX(i) + (slot.value - w) / 2
  const yv = y(v)
  return { x1: x0, x2: x0 + w, y1: yv, y2: yv }
}

const fmtDay = (iso, opts) => new Date(`${iso}T12:00:00`).toLocaleDateString('fi-FI', opts)
const fmtVal = (v) => v.toLocaleString('fi-FI', { minimumFractionDigits: props.digits, maximumFractionDigits: props.digits })

// Evenly spaced x-axis dates starting from the first day (about every 60 px)
const xLabels = computed(() => {
  const n = props.days.length
  if (!n) return []
  const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(plotW.value / 60))))
  const idx = []
  for (let i = 0; i < n; i += every) idx.push(i)
  return idx.map((i) => ({ i, x: slotX(i) + slot.value / 2, label: fmtDay(props.days[i].date, { day: 'numeric', month: 'numeric' }) }))
})

const hoverDay = computed(() => (hover.value == null ? null : props.days[hover.value]))
// Keep the tooltip inside the chart for the outermost days too
const tipLeft = computed(() =>
  hover.value == null ? 0 : Math.min(88, Math.max(12, ((slotX(hover.value) + slot.value / 2) / W.value) * 100)))
</script>

<template>
  <div ref="root" class="barchart">
    <p v-if="!days.length" class="muted">Ei dataa valitulta ajalta.</p>
    <template v-else>
      <svg :viewBox="`0 0 ${W} ${height}`" :width="W" :height="height" role="img"
           :aria-label="`Pylväskaavio, ${days.length} päivää`"
           style="display: block; max-width: 100%" @mouseleave="hover = null">
        <g v-for="t in yTicks" :key="t">
          <line :x1="PAD.l" :x2="W - PAD.r" :y1="y(t)" :y2="y(t)" stroke="var(--border)" stroke-width="1" />
          <text :x="PAD.l - 6" :y="y(t) + 4" text-anchor="end" font-size="12" fill="var(--muted)">{{ t }}</text>
        </g>
        <text v-for="l in xLabels" :key="l.i" :x="l.x" :y="height - 6" font-size="12" fill="var(--muted)"
              text-anchor="middle">{{ l.label }}</text>
        <g v-for="(d, i) in days" :key="d.date">
          <path v-if="d.value != null && d.value > 0" :d="barPath(i, d.value)" :fill="color"
                :opacity="hover == null || hover === i ? 1 : 0.55" />
          <line v-if="d.prev?.value != null" v-bind="prevLine(i, d.prev.value)" :stroke="prevColor"
                :stroke-width="slot >= 6 ? 2 : 1.5" stroke-linecap="round"
                :opacity="hover == null || hover === i ? 0.85 : 0.45" />
          <!-- Hit area spans the whole day slot, larger than the bar -->
          <rect :x="slotX(i)" :y="PAD.t" :width="slot" :height="plotH" fill="transparent"
                @mouseenter="hover = i" @touchstart.passive="hover = i" />
        </g>
      </svg>
      <div v-if="hoverDay" class="tip small" :style="{ left: `${tipLeft}%` }">
        <div class="muted">{{ fmtDay(hoverDay.date, { weekday: 'short', day: 'numeric', month: 'numeric' }) }}</div>
        <div v-if="hoverDay.value != null"><b class="tabular">{{ fmtVal(hoverDay.value) }}</b> {{ unit }}</div>
        <div v-else class="muted">ei lukemaa</div>
        <div v-if="hoverDay.prev" class="muted">
          {{ prevLabel }} ({{ fmtDay(hoverDay.prev.date, { day: 'numeric', month: 'numeric', year: 'numeric' }) }}):
          <span class="tabular">{{ hoverDay.prev.value != null ? `${fmtVal(hoverDay.prev.value)} ${unit}` : '–' }}</span>
        </div>
        <div v-for="(line, k) in (extra ? extra(hoverDay) : [])" :key="k" class="muted">{{ line }}</div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.barchart { position: relative; }
.tip {
  position: absolute; top: 0; transform: translateX(-50%); pointer-events: none; white-space: nowrap;
  background: var(--surface-2); border: 1px solid var(--border); border-radius: 8px; padding: .35rem .55rem;
}
</style>
