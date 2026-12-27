<template>
  <div ref="wall" class="sc-groups" :style="{ height: layout.height + 'px' }">
    <template v-for="row in visible" :key="row.key">
      <div v-if="row.head" class="sc-group-head" :style="{ top: row.y + 'px' }">
        <span class="sc-group-dot" :class="'dot-' + row.head.tone" />
        <span class="sc-group-title">{{ row.head.title }}</span>
        <span class="sc-group-cnt">{{ row.head.countText }}</span>
      </div>
      <div v-else class="sc-grid" :style="{ top: row.y + 'px', height: row.h + 'px',
        gridTemplateColumns: 'repeat(' + layout.columns + ', minmax(0, 1fr))' }">
        <PosterCard v-for="item in row.items" :key="item.item_key" :item="item"
          :busy="busyKey === item.item_key" :day="day" :first="row.first"
          @detail="emit('detail', item)" @subscribe="emit('subscribe', item)"
          @ignore="flag => emit('ignore', item, flag)" />
      </div>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import PosterCard from './PosterCard.vue'

const props = defineProps({ groups: Array, busyKey: String, day: Number })
const emit = defineEmits(['detail', 'subscribe', 'ignore'])
const wall = ref(null)
const width = ref(0)
const from = ref(0)
const to = ref(0)
const layout = computed(() => {
  if (!width.value) return { rows: [], height: 0 }
  const columns = Math.max(1, Math.floor((width.value + 14) / 170))
  // Same 156px minimum and 14px gutter as the skeleton. Footer is fixed to two lines + actions.
  const height = Math.ceil((width.value - 14 * (columns - 1)) / columns * 1.5) + 81
  let y = 0
  const rows = []
  for (const group of props.groups) {
    rows.push({ key: 'head-' + group.key, head: group, y, h: 24 })
    y += 36
    for (let i = 0; i < group.items.length; i += columns) {
      rows.push({ key: group.key + '/' + i, y, h: height, first: y < 100,
        items: group.items.slice(i, i + columns) })
      y += height + 18
    }
    y += 6
  }
  return { rows, columns, height: Math.max(0, y - 24) }
})
const visible = computed(() => {
  const { rows } = layout.value
  const start = from.value, end = to.value
  let lo = 0, hi = rows.length
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (rows[mid].y + rows[mid].h < start) lo = mid + 1
    else hi = mid
  }
  let last = lo
  while (last < rows.length && rows[last].y < end) ++last
  return rows.slice(lo, last)
})

let frame = 0, observer, results, root
function measure() {
  frame = 0
  if (!wall.value) return
  width.value = wall.value.clientWidth
  // Use the plugin's actual scrollport, not the entire browser window.
  const viewport = getComputedStyle(results).overflowY === 'visible' ? root : results
  const top = viewport.getBoundingClientRect().top - wall.value.getBoundingClientRect().top
  const height = viewport.clientHeight
  const buffer = Math.max(540, height * 0.85)
  if (top < from.value + buffer / 2 || top + height > to.value - buffer / 2) {
    from.value = top - buffer
    to.value = top + height + buffer
  }
}
function requestMeasure() {
  if (!frame) frame = requestAnimationFrame(measure)
}
watch(() => props.groups, () => {
  if (frame) cancelAnimationFrame(frame)
  measure()
}, { flush: 'post' })
onMounted(() => {
  results = wall.value.parentElement
  root = results.closest('.sc-root')
  measure()
  observer = new ResizeObserver(requestMeasure)
  for (const element of [root, results]) {
    observer.observe(element)
    element.addEventListener('scroll', requestMeasure, { passive: true })
  }
})
onUnmounted(() => {
  observer?.disconnect()
  cancelAnimationFrame(frame)
  for (const element of [root, results]) element.removeEventListener('scroll', requestMeasure)
})
</script>

<style scoped>
.sc-groups { position: relative; overflow-anchor: none; }
.sc-group-head, .sc-grid { position: absolute; left: 0; right: 0; }
.sc-grid { display: grid; column-gap: 14px; }
.sc-group-head { height: 24px; white-space: nowrap; }
.sc-group-title { overflow: hidden; text-overflow: ellipsis; }
.sc-group-cnt { flex-shrink: 0; }
.sc-group-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}
.sc-group-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}
.sc-group-dot.dot-soon { background: #22c55e; }
.sc-group-dot.dot-past { background: #f59e0b; }
.sc-group-dot.dot-tbd { background: #a855f7; }
.sc-group-dot.dot-neutral { background: rgb(var(--v-theme-primary)); }
.sc-group-title {
  font-size: 14.5px;
  font-weight: 700;
  letter-spacing: -0.01em;
}
.sc-group-cnt {
  font-size: 11.5px;
  padding: 1px 8px;
  border-radius: 999px;
  background: rgba(var(--v-theme-on-surface), 0.08);
  opacity: 0.72;
  font-variant-numeric: tabular-nums;
}
</style>
