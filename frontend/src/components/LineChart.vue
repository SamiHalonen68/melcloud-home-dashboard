<script setup>
// Lightweight SVG line chart without external libraries.
// points: [{ ts: ISO, key: value, ... }], series: [{ key, label, color, dashed }]
import { computed, ref } from 'vue'

const props = defineProps({
  points: { type: Array, default: () => [] },
  series: { type: Array, required: true },
  height: { type: Number, default: 220 },
})

const W = 800
const PAD = { l: 40, r: 12, t: 12, b: 26 }
const hover = ref(null)
const svgEl = ref(null)

const times = computed(() => props.points.map((p) => new Date(p.ts).getTime()))
const visible = computed(() => props.series.filter((s) => props.points.some((p) => p[s.key] != null)))

const yRange = computed(() => {
  const vals = []
  for (const s of visible.value) for (const p of props.points) if (p[s.key] != null) vals.push(p[s.key])
  if (!vals.length) return [0, 1]
  let lo = Math.min(...vals), hi = Math.max(...vals)
  if (hi - lo < 2) { lo -= 1; hi += 1 }
  const pad = (hi - lo) * 0.08
  return [Math.floor(lo - pad), Math.ceil(hi + pad)]
})

const x = (t) => {
  const [a, b] = [times.value[0], times.value[times.value.length - 1]]
  return PAD.l + ((t - a) / Math.max(1, b - a)) * (W - PAD.l - PAD.r)
}
const y = (v) => {
  const [lo, hi] = yRange.value
  return PAD.t + (1 - (v - lo) / (hi - lo)) * (props.height - PAD.t - PAD.b)
}

function pathFor(key) {
  let d = ''
  let pen = false
  props.points.forEach((p, i) => {
    const v = p[key]
    if (v == null) { pen = false; return }
    d += `${pen ? 'L' : 'M'}${x(times.value[i]).toFixed(1)},${y(v).toFixed(1)}`
    pen = true
  })
  return d
}

const yTicks = computed(() => {
  const [lo, hi] = yRange.value
  const step = Math.max(1, Math.ceil((hi - lo) / 5))
  const out = []
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) out.push(v)
  return out
})

const xTicks = computed(() => {
  const n = times.value.length
  if (n < 2) return []
  const span = times.value[n - 1] - times.value[0]
  const opts = span > 2 * 86400e3
    ? { day: 'numeric', month: 'numeric' }
    : { hour: '2-digit', minute: '2-digit' }
  return Array.from({ length: 5 }, (_, i) => {
    const t = times.value[0] + (span * i) / 4
    return { x: x(t), label: new Date(t).toLocaleString('fi-FI', opts) }
  })
})

function onMove(ev) {
  if (!props.points.length || !svgEl.value) return
  const rect = svgEl.value.getBoundingClientRect()
  const px = ((ev.clientX - rect.left) / rect.width) * W
  let best = 0
  let bestDist = Infinity
  times.value.forEach((t, i) => {
    const dist = Math.abs(x(t) - px)
    if (dist < bestDist) { bestDist = dist; best = i }
  })
  hover.value = best
}

const hoverPoint = computed(() => (hover.value == null ? null : props.points[hover.value]))
</script>

<template>
  <div>
    <div class="row wrap small" style="gap: 1rem; margin-bottom: .4rem">
      <span v-for="s in visible" :key="s.key" class="row" style="gap: .35rem">
        <svg width="18" height="6"><line x1="0" y1="3" x2="18" y2="3" :stroke="s.color" stroke-width="2.5" :stroke-dasharray="s.dashed ? '4 3' : null" /></svg>
        {{ s.label }}
        <b v-if="hoverPoint && hoverPoint[s.key] != null" class="tabular">{{ hoverPoint[s.key].toFixed(1) }}</b>
      </span>
      <span v-if="hoverPoint" class="muted" style="margin-left: auto">
        {{ new Date(hoverPoint.ts).toLocaleString('fi-FI', { day: 'numeric', month: 'numeric', hour: '2-digit', minute: '2-digit' }) }}
      </span>
    </div>
    <p v-if="!points.length" class="muted">Ei dataa valitulta ajalta.</p>
    <svg v-else ref="svgEl" :viewBox="`0 0 ${W} ${height}`" style="width: 100%; height: auto; touch-action: pan-y"
         @mousemove="onMove" @touchmove.passive="(e) => onMove(e.touches[0])" @mouseleave="hover = null">
      <g v-for="t in yTicks" :key="t">
        <line :x1="PAD.l" :x2="W - PAD.r" :y1="y(t)" :y2="y(t)" stroke="var(--border)" stroke-width="1" />
        <text :x="PAD.l - 6" :y="y(t) + 4" text-anchor="end" font-size="12" fill="var(--muted)">{{ t }}</text>
      </g>
      <text v-for="(t, i) in xTicks" :key="i" :x="t.x" :y="height - 6" font-size="12" fill="var(--muted)"
            :text-anchor="i === 0 ? 'start' : i === xTicks.length - 1 ? 'end' : 'middle'">{{ t.label }}</text>
      <path v-for="s in visible" :key="s.key" :d="pathFor(s.key)" fill="none" :stroke="s.color"
            stroke-width="2" stroke-linejoin="round" :stroke-dasharray="s.dashed ? '6 4' : null" />
      <line v-if="hover != null" :x1="x(times[hover])" :x2="x(times[hover])" :y1="PAD.t" :y2="height - PAD.b"
            stroke="var(--muted)" stroke-width="1" />
    </svg>
  </div>
</template>
