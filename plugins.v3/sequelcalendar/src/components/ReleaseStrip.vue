<template>
  <div class="sc-week" role="group" aria-label="七日排期">
    <div class="sc-week-lead">
      <svg width="28" height="28" viewBox="0 0 32 32" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round">
        <path d="M6 9a11 11 0 1 0 11-5M4 5v6h6"/><path d="M16 10v7l4 2"/>
        <path fill="currentColor" stroke="none" d="M26 2l1.4 4.6L32 8l-4.6 1.4L26 14l-1.4-4.6L20 8l4.6-1.4z"/>
      </svg>
      <div><strong>七日排期</strong><small>{{ short(days[0]) }} – {{ short(days[6]) }}</small></div>
    </div>
    <button class="week-arrow" type="button" aria-label="上一个有排期的七天" :disabled="!index" @click="move(-1)">
      <svg viewBox="0 0 20 20"><path d="M12 5l-5 5 5 5"/></svg>
    </button>
    <div class="sc-dates">
      <button v-for="d in days" :key="d.date" type="button" class="sc-day"
        :disabled="!d.titles.length" :aria-pressed="value === d.date"
        :title="[d.date, ...d.titles].join('\n')" :aria-label="d.date + ' 共 ' + d.titles.length + ' 部'"
        @click="emit('pick', value === d.date ? '' : d.date)">
        <span>周{{ d.weekday }}</span>
        <b>{{ d.date.slice(8) }}</b>
        <i v-if="d.titles.length">{{ d.titles.length }}</i>
      </button>
    </div>
    <button class="week-arrow" type="button" aria-label="下一个有排期的七天" :disabled="index === weeks.length - 1" @click="move(1)">
      <svg viewBox="0 0 20 20"><path d="M8 5l5 5-5 5"/></svg>
    </button>
    <button class="sc-week-all" type="button" :disabled="!value && !index" @click="emit('pick', ''); index = 0">
      {{ value ? '清除日期 ×' : index ? '最近排期' : '共 ' + total + ' 部' }}
    </button>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
const props = defineProps({ weeks: Array, value: String })
const emit = defineEmits(['pick'])
const short = d => d.date.slice(5).replace('-', '/')
const index = ref(0)
const days = computed(() => props.weeks[index.value] || props.weeks[0])
const total = computed(() => days.value.reduce((sum, day) => sum + day.titles.length, 0))
function move(by) {
  emit('pick', '')
  index.value += by
}
watch(() => props.weeks, weeks => {
  const found = weeks.findIndex(w => w.some(d => d.date === props.value && d.titles.length))
  index.value = Math.max(found, 0)
})
</script>

<style scoped>
.sc-week {
  display: flex; align-items:center; gap: 8px; margin: 1px 0 17px; padding: 7px 12px 7px 17px;
  border: 1px solid #e7dfff12; border-radius: 14px;
  background: radial-gradient(ellipse 38% 160% at 0 0,#8871ec24,transparent), linear-gradient(115deg,#252234bd,#1b1925a1);
  font-variant-numeric: tabular-nums; color: #c5c1d5
}
.sc-week-lead { display: flex; align-items: center; gap: 11px; min-width: 136px; line-height: 1.45 }
.sc-week-lead svg { color: #ccb8ff }
.sc-week-lead strong { font-size: 13px; letter-spacing: .06em; font-weight: 600; color: #efeaff }
.sc-week-lead small { display:block; color: #b5adca; font-size: 11px }
.sc-dates { flex: 1; display:grid; grid-template-columns: repeat(7, minmax(0,1fr)); gap:5px }
.sc-day,.week-arrow { display:flex; align-items:center; justify-content:center; height: 39px; border-radius:9px }
.sc-day { position:relative; background:linear-gradient(120deg,#b396ff1a,#b396ff0a); box-shadow:inset 0 0 0 1px #cab6ff17; gap: 8px; padding:0 2px; font-size: 11px }
.sc-day:disabled { box-shadow:none; background:transparent; opacity: .56 }
.sc-day b { font: 550 18px/1 "Segoe UI", sans-serif; color: #f0ecff }
.sc-day i { min-width:16px; border-radius:6px; padding: 0 3px; background:#bd9dff21; color:#cdbaff; font:600 11px/17px "Segoe UI", sans-serif }
.week-arrow { width: 26px; flex: none }
.week-arrow svg { width:20px; stroke:currentColor; fill:none; stroke-width:1.8; stroke-linecap:round; stroke-linejoin:round }
.sc-week button:not(:disabled):hover { color:white; background-color:#c4acff18 }
.sc-week .sc-day[aria-pressed=true] { background: linear-gradient(120deg,#6449b9,#8053ba); color:white; box-shadow:inset 0 0 0 1px #d2baff63 }
.sc-day[aria-pressed=true] i { color:white; background:#ffffff29 }
.sc-week-all:disabled { opacity:.88; color:var(--hint) }
.sc-week-all { color:var(--violet); font-size:12px; border-radius:7px; height:30px; width: 74px }
@container (max-width: 950px) {
  .sc-week { padding:5px; gap:3px }
  .sc-week-lead { min-width: 88px; margin-left:6px }
  .sc-day { gap:4px }
  .sc-week-lead svg,.sc-week-all:disabled { display:none }
}
@container (max-width: 740px) {
  .sc-week { flex-wrap:wrap; gap:2px; margin-bottom:12px }
  .sc-week-lead { width:100%; gap:5px; line-height:24px }
  .sc-week-lead small { display:inline; margin-left:8px }
  .sc-week-all { position:absolute; right:14px; align-self:flex-start; height:24px }
  .sc-day { height:44px; gap:3px; flex-direction:column }
  .sc-day b { font-size:15px }
  .sc-day i { position:absolute; width:4px; height:4px; min-width:0; padding:0; bottom:1px; background:var(--violet); font-size:0 }
  .week-arrow { width:18px }
}
</style>
