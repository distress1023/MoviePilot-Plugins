<template>
  <output ref="panel" class="sc-stats">
    <span>{{ size }}</span>
    <span>{{ clicks }}</span>
    <span>{{ scroll }}</span>
  </output>
</template>

<script setup>
// Local, opt-in diagnostics. Observe only the plugin's own viewport and control timings.
// No titles, input content, URLs, storage, network traffic or global event listeners.
import { ref, onMounted, onUnmounted } from 'vue'
const panel = ref(null)
const size = ref('')
const clicks = ref('等待筛选或搜索')
const scroll = ref('等待滚动')
const samples = []
let observer, root, frame, lastMove = 0, lastFrame = 0, paint, pending, settle
function dimensions() {
  const images = [...root.querySelectorAll('.sc-poster-img')]
  const loaded = images.filter(i => i.complete && i.naturalWidth > 0).length
  const cards = root.querySelectorAll('.sc-card').length
  size.value = '日历尺寸 ' + root.offsetWidth + '×' + root.offsetHeight +
    ' · 挂载 ' + cards + ' · 海报 ' + loaded + '/' + images.length
}
function settled() {
  clearTimeout(settle)
  settle = setTimeout(dimensions, 320)
}
function onControl(event) {
  const field = event.target
  const type = field.matches('.sc-search-input') ? '搜索' :
    field.closest('.sc-seg-btn, .sc-lib-pill, .sc-sub-btn, .sc-pop-pill, .sc-presets button, .sc-search-clear, .sc-bench-btn') ? '切换' :
      field.matches('.sc-slider, .sc-pop-num') ? '筛选' : field.matches('.sc-sort-select') ? '排序' : ''
  if (!type || (event.type === 'click') !== (type === '切换')) return
  const start = event.timeStamp
  cancelAnimationFrame(paint)
  paint = requestAnimationFrame(() => {
    paint = requestAnimationFrame(() => {
      clicks.value = type + '双帧 ' + Math.round(performance.now() - start) + ' ms'
      settled()
    })
  })
}
function sample(now) {
  frame = 0
  if (lastFrame) {
    samples.push(now - lastFrame)
    if (samples.length > 600) samples.shift()
  }
  lastFrame = now
  if (performance.now() - lastMove < 80) frame = requestAnimationFrame(sample)
  else lastFrame = 0
}
function report() {
  const ordered = [...samples].sort((a, b) => a - b)
  if (ordered.length) {
    const p95 = ordered[Math.ceil(ordered.length * .95) - 1]
    scroll.value = '滚动 ' + ordered.length + ' 帧间隔 · P95 ' + p95.toFixed(1) +
      ' ms · 超过 50 ms 共 ' + ordered.filter(gap => gap > 50).length + ' 次'
  }
  dimensions()
}
function onScroll(event) {
  if (event.target !== root && !event.target.classList.contains('sc-results')) return
  if (performance.now() - lastMove > 300) samples.length = 0
  lastMove = performance.now()
  if (!frame) frame = requestAnimationFrame(sample)
  clearTimeout(pending)
  pending = setTimeout(report, 200)
}
onMounted(() => {
  root = panel.value.parentElement
  dimensions()
  observer = new ResizeObserver(settled)
  observer.observe(root)
  root.addEventListener('error', settled, true)
  root.addEventListener('click', onControl, true)
  root.addEventListener('input', onControl, true)
  root.addEventListener('scroll', onScroll, true)
  root.addEventListener('load', settled, true)
})
onUnmounted(() => {
  observer?.disconnect()
  root.removeEventListener('error', settled, true)
  cancelAnimationFrame(frame)
  cancelAnimationFrame(paint)
  clearTimeout(settle)
  clearTimeout(pending)
  root.removeEventListener('click', onControl, true)
  root.removeEventListener('input', onControl, true)
  root.removeEventListener('scroll', onScroll, true)
  root.removeEventListener('load', settled, true)
})
</script>

<style scoped>
.sc-stats {
  position: absolute;
  right: 26px;
  max-width: calc(100% - 46px);
  border: 1px solid #fff2;
  bottom: 14px;
  display: grid;
  gap: 3px;
  padding: 8px 12px;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  color: white;
  background: rgba(21, 20, 31, .93);
  border-radius: 9px;
  z-index: 2;
  pointer-events: none;
}
</style>
