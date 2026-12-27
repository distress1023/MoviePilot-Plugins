<template>
  <div ref="wall" class="sc-groups" :style="{ height: layout.height + 'px' }">
    <template v-for="row in visible" :key="row.key">
      <!-- 杂志级月份/排期标头 -->
      <div v-if="row.head" class="sc-month-header" :style="{ top: row.y + 'px' }">
        <span v-if="row.head.monthNum" class="sc-month-num">{{ row.head.monthNum }}</span>
        <span v-else class="sc-group-dot" :class="'dot-' + row.head.tone" />
        <span class="sc-month-meta">{{ row.head.title }}</span>
        <span class="sc-month-cnt">{{ row.head.countText }}</span>
      </div>

      <!-- 呼吸感 5~6 列海报行 -->
      <div
        v-else
        class="sc-grid"
        :style="{
          top: row.y + 'px',
          height: row.h + 'px',
          gridTemplateColumns: 'repeat(' + layout.columns + ', minmax(0, 1fr))',
        }"
      >
        <PosterCard
          v-for="item in row.items"
          :key="item.item_key"
          :item="item"
          :busy="busyKey === item.item_key"
          :day="day"
          :first="row.first"
          @detail="emit('detail', item)"
          @subscribe="emit('subscribe', item)"
          @ignore="flag => emit('ignore', item, flag)"
        />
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
  if (!width.value) return { rows: [], columns: 5, height: 0 }
  // 自适应呼吸感 5~6 列（单卡最小宽 172px + 20px 间距），消除旧版 7 列拥挤感
  const gapX = 20
  const gapY = 26
  const columns = Math.max(2, Math.floor((width.value + gapX) / (172 + gapX)))
  const cardW = (width.value - gapX * (columns - 1)) / columns
  // 海报 2:3 + 底部 2 行文字 (9px padding + 18px title + 3px gap + 16px sub = 46px)
  const height = Math.ceil(cardW * 1.5) + 48
  let y = 0
  const rows = []
  for (const group of props.groups) {
    const headH = group.monthNum ? 38 : 32
    rows.push({ key: 'head-' + group.key, head: group, y, h: headH })
    y += headH + 14
    for (let i = 0; i < group.items.length; i += columns) {
      rows.push({
        key: group.key + '/' + i,
        y,
        h: height,
        first: y < 120,
        items: group.items.slice(i, i + columns),
      })
      y += height + gapY
    }
    y += 10
  }
  return { rows, columns, height: Math.max(0, y - 16) }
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
  const viewport = getComputedStyle(results).overflowY === 'visible' ? root : results
  const top = viewport.getBoundingClientRect().top - wall.value.getBoundingClientRect().top
  const height = viewport.clientHeight
  const buffer = Math.max(540, height * 0.9)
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
.sc-month-header, .sc-grid { position: absolute; left: 0; right: 0; }
.sc-grid { display: grid; column-gap: 20px; }

/* 杂志级月份排期标头 + 紫光渐隐分割线 */
.sc-month-header {
  display: flex;
  align-items: baseline;
  gap: 10px;
  padding: 2px 2px 10px;
  white-space: nowrap;
}
.sc-month-header::after {
  content: "";
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  height: 1px;
  background: linear-gradient(90deg, rgba(167, 139, 250, 0.42) 0%, rgba(255, 255, 255, 0.07) 48%, transparent 100%);
}
.sc-month-num {
  font-size: 26px;
  font-weight: 300;
  letter-spacing: -0.04em;
  line-height: 1;
  color: rgba(255, 255, 255, 0.94);
  font-variant-numeric: tabular-nums;
}
.sc-month-meta {
  font-size: 13.5px;
  font-weight: 600;
  color: rgba(255, 255, 255, 0.72);
  overflow: hidden;
  text-overflow: ellipsis;
}
.sc-month-cnt {
  margin-left: auto;
  font-size: 11.5px;
  color: rgba(255, 255, 255, 0.42);
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
}
.sc-group-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  align-self: center;
  flex-shrink: 0;
}
.sc-group-dot.dot-soon { background: #a78bfa; box-shadow: 0 0 8px rgba(167, 139, 250, 0.65); }
.sc-group-dot.dot-past { background: #f59e0b; }
.sc-group-dot.dot-tbd { background: #c084fc; }
.sc-group-dot.dot-neutral { background: rgba(255, 255, 255, 0.45); }
</style>
