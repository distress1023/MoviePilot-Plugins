<template>
  <div ref="wall" class="sc-groups" :style="{ height: layout.height + 'px' }">
    <template v-for="row in visible" :key="row.key">
      <!-- 杂志级月份/排期标头 -->
      <div v-if="row.head" class="sc-month-header" :style="{ top: row.y + 'px' }">
        <span v-if="row.head.monthNum" class="sc-month-num">{{ row.head.monthNum }}<small>月</small></span>
        <span v-else class="sc-group-dot" :class="'dot-' + row.head.tone" />
        <span class="sc-month-meta" :title="row.head.title">{{ row.head.title }}</span>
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
          :item="item" :explain="explain"
          :progress="item.progress || null"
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

const props = defineProps({ groups: Array, explain: Boolean, busyKey: String, day: Number })
const emit = defineEmits(['detail', 'subscribe', 'ignore'])
const wall = ref(null)
const width = ref(0)
const from = ref(0)
const to = ref(0)

const layout = computed(() => {
  if (!width.value) return { rows: [], columns: 6, height: 0 }
  // 舒展紧凑画廊：单卡最小宽 146px + 16px 间距，宽窗一屏可看 7~8 列 × 3 行
  const gapX = 16
  const gapY = 20
  const columns = Math.max(2, Math.floor((width.value + gapX) / (146 + gapX)))
  const cardW = (width.value - gapX * (columns - 1)) / columns
  // 海报 2:3 + 底部 2 行文字 (9px padding + 18px title + 3px gap + 16px sub + 2px余量 = 48px)
  const height = Math.ceil(cardW * 1.5) + 48
  let y = 0
  const rows = []
  for (const group of props.groups) {
    const headH = group.monthNum ? 36 : 30
    rows.push({ key: 'head-' + group.key, head: group, y, h: headH })
    y += headH + 12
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
    y += 8
  }
  return { rows, columns, height: Math.max(0, y - 14) }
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

let observer, results, lastViewH = 0, wallOffset = 0
function measure(force = false) {
  if (!wall.value || !results) return
  const w = wall.value.clientWidth, height = results.clientHeight
  if (w < 100 || height < 40) return
  const resized = w !== width.value || height !== lastViewH
  if (resized || force) {
    wallOffset = wall.value.offsetTop
    width.value = w
    lastViewH = height
  }
  const buffer = Math.max(540, height * .95)
  // Clamp before the next Vue patch when new columns shorten the wall at scroll end.
  const top = Math.min(results.scrollTop - wallOffset, Math.max(0, layout.value.height - height))
  if (force || resized || top < from.value + buffer / 2 || top + height > to.value - buffer / 2) {
    from.value = top - buffer
    to.value = top + height + buffer
  }
}
function anchor() {
  if (!results || !wall.value || !results.clientHeight) return null
  const y = results.scrollTop
  const top = y - wall.value.offsetTop
  const row = top > 0 && layout.value.rows.find(r => r.items && r.y + r.h > top)
  return { y, key: row ? row.items[0].item_key : '', delta: row ? top - row.y : 0 }
}
function restore(pos) {
  if (!results || !wall.value) return
  measure(true)
  const row = pos?.key && layout.value.rows.find(r => r.items?.some(it => it.item_key === pos.key))
  results.scrollTop = row ? wallOffset + row.y + pos.delta : (pos?.y || 0)
  measure(true)
}
defineExpose({ anchor, restore })
function onScroll() {
  // Native scroll events are frame-aligned. Another rAF would leave an empty frame on a jump.
  const top = results.scrollTop - wallOffset
  const buffer = Math.max(270, lastViewH * .475)
  if (top < from.value + buffer || top + lastViewH > to.value - buffer) measure(true)
}
watch(() => props.groups, () => measure(true), { flush: 'post' })
onMounted(() => {
  results = wall.value.parentElement
  measure(true)
  observer = new ResizeObserver(() => measure())
  observer.observe(results)
  results.addEventListener('scroll', onScroll, { passive: true })
})
onUnmounted(() => {
  observer?.disconnect()
  results?.removeEventListener('scroll', onScroll)
})
</script>

<style scoped>
.sc-groups { position: relative; overflow-anchor: none; }
.sc-month-header, .sc-grid { position: absolute; left: 0; right: 0; }
.sc-grid { display: grid; grid-auto-rows: 100%; column-gap: 16px; }

/* 杂志级月份排期标头 + 紫光渐隐分割线 */
.sc-month-header {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 2px 7px;
  white-space: nowrap;
}
.sc-month-header::after {
  content: "";
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  height: 1px;
  background: linear-gradient(90deg, #b29af587 0%, #b291ff29 25%, #ffffff0c 64%, transparent 100%);
}
.sc-month-num {
  font-size: 29px;
  font-weight: 530;
  letter-spacing: -0.04em;
  line-height: 1;
  color: #d7caff;
  font-variant-numeric: tabular-nums;
}
.sc-month-num small { font-size: 13px; margin-left: 4px; font-weight: 600 }
.sc-month-meta {
  font-size: 13px;
  font-weight: 500;
  color: rgba(255, 255, 255, 0.72);
  overflow: hidden;
  text-overflow: ellipsis;
}
.sc-month-cnt {
  margin-left: auto;
  font-size: 11.5px;
  color: #c6c0d5;
  padding: 2px 9px;
  background: #ddd8ff0b;
  border-radius: 12px;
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
