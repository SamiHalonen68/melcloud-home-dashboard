<script setup>
// SVG bar chart for one day of spot prices (15 or 60 min periods), no external libraries.
// prices: [{ ts: ISO (period start), minutes, price }] in display units (c/kWh).
// Past periods are dimmed, the current one is highlighted; negative prices go below the zero line.
import { computed, ref, onMounted, onUnmounted } from 'vue'

const props = defineProps({
  prices: { type: Array, default: () => [] },
  avg: { type: Number, default: null },
  unit: { type: String, default: 'c/kWh' },
  height: { type: Number, default: 220 },
  now: { type: Number, default: () => Date.now() },
})

const PAD = { l: 40, r: 8, t: 12, b: 26 }
const hover = ref(null)

const root = ref(null)
const W = ref(800)
let ro = null
onMounted(() => {
  ro = new ResizeObserver(([e]) => { if (e.contentRect.width > 0) W.value = Math.round(e.contentRect.width) })
  ro.observe(root.value)
})
onUnmounted(() => ro?.disconnect())

const items = computed(() => props.prices.map((p) => {
  const t = Date.parse(p.ts)
  return { ...p, t, tEnd: t + p.minutes * 60000 }
}))

const plotW = computed(() => W.value - PAD.l - PAD.r)
const plotH = computed(() => props.height - PAD.t - PAD.b)
const slot = computed(() => plotW.value / Math.max(1, items.value.length))
const barW = computed(() => (slot.value >= 4 ? slot.value - 1 : slot.value))

function niceStep(raw) {
  const p = 10 ** Math.floor(Math.log10(raw))
  const n = raw / p
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p
}

const scale = computed(() => {
  const vals = items.value.map((p) => p.price)
  const hi = Math.max(1, ...vals)
  const lo = Math.min(0, ...vals)
  const step = niceStep((hi - lo) / 4)
  return { step, max: Math.ceil(hi / step) * step, min: Math.floor(lo / step) * step }
})

const yTicks = computed(() => {
  const { step, min, max } = scale.value
  const out = []
  for (let v = min; v <= max + 1e-9; v += step) out.push(+v.toFixed(6))
  return out
})

const y = (v) => PAD.t + ((scale.value.max - v) / (scale.value.max - scale.value.min)) * plotH.value
const slotX = (i) => PAD.l + i * slot.value

const currentIdx = computed(() => items.value.findIndex((p) => p.t <= props.now && props.now < p.tEnd))

function barFill(i, p) {
  if (i === currentIdx.value) return 'var(--accent)'
  return p.price < 0 ? 'var(--ok)' : 'var(--energy)'
}
function barOpacity(i, p) {
  if (hover.value != null) return hover.value === i ? 1 : 0.5
  return p.tEnd <= props.now ? 0.35 : 1
}

const hm = new Intl.DateTimeFormat('fi-FI', { timeZone: 'Europe/Helsinki', hour: '2-digit', minute: '2-digit' })
const hourOf = (t) => Number(new Intl.DateTimeFormat('fi-FI', { timeZone: 'Europe/Helsinki', hour: 'numeric', hourCycle: 'h23' }).format(t))

// Labels at every 3rd (or 6th on narrow screens) full hour, Finnish time
const xLabels = computed(() => {
  const every = plotW.value < 420 ? 6 : 3
  return items.value
    .map((p, i) => ({ p, i }))
    .filter(({ p }) => {
      const d = new Date(p.t)
      return d.getUTCMinutes() === 0 && hourOf(p.t) % every === 0
    })
    .map(({ p, i }) => ({ i, x: slotX(i), label: String(hourOf(p.t)).padStart(2, '0') }))
})

const fmt = (v) => v.toLocaleString('fi-FI', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const hoverItem = computed(() => (hover.value == null ? null : items.value[hover.value]))
const tipLeft = computed(() =>
  hover.value == null ? 0 : Math.min(88, Math.max(12, ((slotX(hover.value) + slot.value / 2) / W.value) * 100)))
</script>

<template>
  <div ref="root" class="pricechart">
    <p v-if="!items.length" class="muted">Ei hintoja.</p>
    <template v-else>
      <svg :viewBox="`0 0 ${W} ${height}`" :width="W" :height="height" role="img"
           :aria-label="`Pörssisähkön hinta, ${items.length} jaksoa`"
           style="display: block; max-width: 100%" @mouseleave="hover = null">
        <g v-for="t in yTicks" :key="t">
          <line :x1="PAD.l" :x2="W - PAD.r" :y1="y(t)" :y2="y(t)"
                :stroke="t === 0 ? 'var(--muted)' : 'var(--border)'" stroke-width="1" />
          <text :x="PAD.l - 6" :y="y(t) + 4" text-anchor="end" font-size="12" fill="var(--muted)">{{ t.toLocaleString('fi-FI') }}</text>
        </g>
        <text v-for="l in xLabels" :key="l.i" :x="l.x" :y="height - 6" font-size="12" fill="var(--muted)"
              text-anchor="middle">{{ l.label }}</text>
        <rect v-for="(p, i) in items" :key="p.ts"
              :x="slotX(i) + (slot - barW) / 2" :width="barW"
              :y="Math.min(y(p.price), y(0))" :height="Math.max(1, Math.abs(y(p.price) - y(0)))"
              :fill="barFill(i, p)" :opacity="barOpacity(i, p)" />
        <line v-if="avg != null" :x1="PAD.l" :x2="W - PAD.r" :y1="y(avg)" :y2="y(avg)"
              stroke="var(--text)" stroke-width="1" stroke-dasharray="4 4" opacity=".6" />
        <rect v-for="(p, i) in items" :key="`hit-${p.ts}`" :x="slotX(i)" :y="PAD.t" :width="slot" :height="plotH"
              fill="transparent" @mouseenter="hover = i" @touchstart.passive="hover = i" />
      </svg>
      <div v-if="hoverItem" class="tip small" :style="{ left: `${tipLeft}%` }">
        <div class="muted">{{ hm.format(hoverItem.t) }}–{{ hm.format(hoverItem.tEnd) }}</div>
        <div><b class="tabular">{{ fmt(hoverItem.price) }}</b> {{ unit }}</div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.pricechart { position: relative; }
.tip {
  position: absolute; top: 0; transform: translateX(-50%); pointer-events: none; white-space: nowrap;
  background: var(--surface-2); border: 1px solid var(--border); border-radius: 8px; padding: .35rem .55rem;
}
</style>
