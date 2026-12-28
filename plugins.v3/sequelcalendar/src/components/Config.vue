<template>
  <div ref="root" class="sc-settings" tabindex="-1" role="region" aria-label="日历设置">
    <header @mousedown="emit('drag', $event)" @dblclick="emit('maximize', $event)">
      <svg width="29" height="29" class="sc-mark" aria-hidden="true" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">
            <rect x="3" y="6" width="26" height="23" rx="7" fill="currentColor" fill-opacity=".08"/>
            <path d="M10 3v6m12-6v6M4 13h24"/>
            <path d="M14 17l7 4-7 4z" fill="currentColor" stroke-linejoin="round"/>
          </svg>
      <div><h2>日历设置</h2><small>扫描只更新日历，订阅由你手动添加</small></div>
      <button class="sc-btn back" :disabled="saving" @click="emit('back')"><v-icon icon="mdi-arrow-left" size="15" />返回日历</button>
      <button class="sc-icon-btn" aria-label="关闭" :disabled="saving" @click="emit('close')"><v-icon icon="mdi-close" size="18" /></button>
    </header>
    <div v-if="!ready && !msg.text" class="settings-placeholder" aria-label="正在读取设置" role="status">
      <div v-for="n in 5" :key="n"><b /><span v-for="i in (n === 1 ? 1 : 4)" :key="i" /></div>
    </div>
    <div v-else-if="!ready" class="state" role="alert">
      <v-icon icon="mdi-cloud-alert-outline" size="28" />
      <span>{{ msg.text }}</span>
      <button class="sc-btn" @click="load">重新加载</button>
    </div>
    <template v-else>
      <div class="panels">
        <section class="libraries">
          <h3><v-icon icon="mdi-view-grid-outline" size="17" />Emby 媒体库 <small>已选 {{ config.libraries.length }} 个栏目</small></h3>
          <div class="chips">
            <button v-for="lib in libraries" :key="lib" :aria-pressed="config.libraries.includes(lib)" :disabled="saving" @click="toggleLib(lib)">
              <v-icon :icon="config.libraries.includes(lib) ? 'mdi-check' : 'mdi-plus'" size="14" />{{ lib }}
            </button>
          </div>
        </section>
        <section v-for="group in groups" :key="group.title">
          <h3><v-icon :icon="group.icon" size="17" />{{ group.title }}</h3>
          <label v-for="(desc,key) in group.choices" :key="key" class="choice">
            <span>{{ desc[0] }}<small>{{ desc[1] }}</small></span>
            <input type="checkbox" role="switch" v-model="config[key]" :disabled="saving" />
          </label>
        </section>
        <section v-for="group in numericGroups" :key="group.title">
          <h3><v-icon :icon="group.icon" size="17" />{{ group.title }}</h3>
          <div v-if="group.cron" class="number-row">
            <label for="sc-cron">扫描时间 <small>五段式 Cron</small></label>
            <input id="sc-cron" type="text" v-model.trim="config.cron" :disabled="saving" />
          </div>
          <div v-for="key in group.keys" :key="key" class="number-row">
            <label :for="'sc-' + key">{{ fields[key].name }}<small>{{ fields[key].min }}–{{ fields[key].max }} {{ fields[key].unit }}</small></label>
            <div class="stepper">
              <button :disabled="saving || config[key] <= fields[key].min" :aria-label="'减少' + fields[key].name" @click="bump(key,-1)">−</button>
              <input :id="'sc-' + key" type="number" v-model.number="config[key]" :min="fields[key].min" :max="fields[key].max"
                :step="fields[key].step" :disabled="saving" :aria-invalid="!validNumber(key, config[key])" />
              <button :disabled="saving || config[key] >= fields[key].max" :aria-label="'增加' + fields[key].name" @click="bump(key,1)">+</button>
            </div>
          </div>
        </section>
      </div>
      <div v-if="msg.text" :class="['notice',msg.type]" role="status">{{ msg.text }}</div>
      <footer>
        <button class="sc-btn" :disabled="saving" @click="save(true)"><v-icon icon="mdi-radar" size="15" />保存并扫描</button>
        <button class="sc-btn" :disabled="saving" title="忽略续集缓存，重新读取 TMDB" @click="save(true,true)">全量刷新</button>
        <button class="sc-btn cancel" :disabled="saving" @click="emit('cancel')">取消</button>
        <button class="sc-btn sc-btn-primary" :disabled="saving" @click="save()">{{ saving ? '保存中…' : '保存设置' }}</button>
      </footer>
    </template>
  </div>
</template>
<script setup>
import { fields, validNumber } from './numbers.js'
import { settingsDraft } from './settingsSource.js'
import { ref, computed, onMounted, onUnmounted } from 'vue'

const props = defineProps({
  source: { type: Object, required: true },
  api: { type: Object, default: () => ({}) },
})
const emit = defineEmits(['back', 'cancel', 'close', 'saved', 'drag', 'maximize'])

const saving = ref(false)
defineExpose({ saving })
const ready = ref(false)
const availableLibraries = ref([
  '外语影片',
  '外语剧集',
  '日韩剧集',
  '华语电影',
  '华语剧集',
  '动画电影',
  '动画剧集',
])
const config = ref({
  anime: true, spinoff: true, universe: true, premiere: true,
  show_undated: false, future_days: 120, movie_past_days: 120, tv_past_days: 90, per_library: 40,
  enabled: true,
  notify_new: true,
  libraries: ['外语影片', '外语剧集', '日韩剧集', '华语电影', '华语剧集', '动画电影', '动画剧集'],
  only_newer_movies: true,
  only_newer_seasons: true,
  ignore_specials: true,
  cron: '30 4 * * *',
  min_vote: 0,
  max_workers: 4,
  emby_server: '',
})
const msg = ref({ text: '', type: 'success' })

function toggleLib(lib) {
  const idx = config.value.libraries.indexOf(lib)
  if (idx >= 0) {
    if (config.value.libraries.length <= 1) return
    config.value.libraries.splice(idx, 1)
  } else {
    config.value.libraries.push(lib)
  }
}

const root = ref(null)
const libraries = computed(() => [...new Set([...availableLibraries.value, ...config.value.libraries])])
const groups = [
  { title: '追踪规则', icon: 'mdi-radar', choices: {
    enabled: ['定时同步', '按计划增量更新日历'],
    notify_new: ['新作提醒', '发现新作或定档时发送通知'],
    only_newer_movies: ['只看更新的续集', '跳过早于库内最新一部的电影'],
    only_newer_seasons: ['只看更新的季', '跳过库内最新一季之前的缺季'],
    ignore_specials: ['跳过特别篇', '不追踪第 0 季'],
  } },
  { title: '内容来源', icon: 'mdi-source-branch', choices: {
    anime: ['动画关联', 'AniList 剧场版、OVA 与番外'],
    spinoff: ['影视衍生', '改编作品与衍生剧集'],
    universe: ['同宇宙', 'Wikidata 关联系列与跨媒介作品'],
    premiere: ['新片定档', '近 30 天含零票新作，暂无评分独立观察 90 天'],
    show_undated: ['显示待定档', '在即将上线末尾列出有海报的未定档作品'],
  } },
]
const numericGroups = [
  { title: '新片窗口', icon: 'mdi-calendar-range', keys: ['future_days','movie_past_days','tv_past_days','per_library'] },
  { title: '调度与性能', icon: 'mdi-tune', keys: ['min_vote','max_workers'], cron: true },
]
function bump(key, dir) {
  const { min, max, step } = fields[key]
  const n = validNumber(key, config.value[key]) ? config.value[key] + step * dir : min
  config.value[key] = Math.min(max, Math.max(min, +n.toFixed(1)))
}
let disposed = false
async function load() {
  msg.value.text = ''
  try {
    const data = await props.source.read()
    if (disposed) return
    config.value = settingsDraft(config.value, data.config)
    if (Array.isArray(data.available_libraries) && data.available_libraries.length) availableLibraries.value = data.available_libraries
    ready.value = true
    const names = await props.source.libraries()
    if (!disposed && names.length) availableLibraries.value = names
  } catch {
    if (!disposed && !ready.value) msg.value = { text: '暂时无法读取设置，请重试', type: 'error' }
  }
}
async function save(runNow = false, forceRefresh = false) {
  if (!ready.value || saving.value) return
  const key = Object.keys(fields).find(k => !validNumber(k, config.value[k]))
  if (key || !config.value.cron?.trim()) {
    msg.value = { type: 'error', text: key ? '请检查「' + fields[key].name + '」的数值和范围' : '请填写扫描时间' }
    root.value.querySelector('#sc-' + (key || 'cron'))?.focus()
    return
  }
  saving.value = true
  msg.value.text = ''
  try {
    const res = await props.api.post('plugin/SequelCalendar/config', { ...config.value, run_now: runNow, force_refresh: forceRefresh })
    if (disposed) return
    if (!res?.success) {
      msg.value = { text: res?.message || '无法保存，请稍后重试', type: 'error' }
      return
    }
    config.value = settingsDraft(config.value, res.data || {})
    emit('saved', res.data)
    msg.value = { type: 'success', text: res.message || '设置已保存' }
    if (runNow && res.started) {
      saving.value = false
      emit('back')
    }
  } catch {
    if (!disposed) msg.value = { text: '保存请求失败，请重新读取设置确认', type: 'error' }
  } finally { saving.value = false }
}
onMounted(() => {
  root.value.focus({ preventScroll: true })
  load()
})
onUnmounted(() => {
  disposed = true
})
</script>
<style scoped src="./theme.css"></style>
<style scoped>
.sc-settings {
  --edge: max(20px, (100% - 1080px) / 2);
  position:absolute; inset:0; display:flex; flex-direction:column; min-height:0; overflow:hidden;
  background:radial-gradient(ellipse 62% 75% at 0 0,#46337436,transparent 85%),#15141e;
  outline:none !important
}
header { cursor:grab; user-select:none }
header:active { cursor:grabbing }
header,footer,h3,.choice,.number-row,.chips,.chips button,.stepper { display: flex; align-items: center; gap: 9px }
header,footer { flex: none; padding: 16px var(--edge); border-bottom: 1px solid var(--line) }
h2,h3 { margin: 0; font-weight: 630 }
h2 { font-size: 18px }
h3 { font-size: 14px; margin-bottom: 9px }
h3 i { color: var(--violet) }
.back,.cancel,h3 small { margin-left: auto }
small { display: block; font-size: 11.5px; color: var(--hint); font-weight: 400; margin-top: 2px }
.panels { padding: 16px var(--edge) 24px; display: grid; align-content:start; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 14px; overflow: auto; overscroll-behavior: contain; flex: 1 }
section { background: linear-gradient(150deg,#ffffff08,#ffffff04); border: 1px solid var(--line); border-radius: 15px; padding: 16px 18px 10px; box-shadow: inset 0 1px 0 #ffffff08 }
.libraries { grid-column: 1/-1; padding-bottom: 16px }
.chips { flex-wrap: wrap; gap: 7px }
.chips button { background: #0c0b144d; color: var(--hint); font-size: 12px; border-radius: 20px; padding: 6px 11px; gap: 4px; border: 1px solid var(--line); max-width: 100%; overflow-wrap: anywhere; white-space: normal }
.chips button[aria-pressed=true] { color: #d7caff; background: #b69dff16; border-color: #bfa9ff40 }
.chips button:hover,.stepper button:hover { color: white; border-color: var(--lilac) }
.choice,.number-row { justify-content: space-between; min-height: 55px; padding: 9px 0; border-top: 1px solid #ffffff0c; font-weight: 500 }
.choice { cursor: pointer }
.choice:hover { color: var(--violet) }
.choice input { cursor: pointer; appearance: none; flex: none; width: 35px; height: 20px; padding: 3px; background: #46444f; border-radius: 20px; transition: background-color .18s }
.choice input::before { content: ''; display: block; width: 14px; height: 14px; border-radius: 50%; background: #e0dfe6; transition: transform .18s; box-shadow: 0 1px 4px #0003 }
.choice input:checked { background: var(--lilac) }
.choice input:checked::before { transform: translateX(15px); background: #fff }
.stepper,#sc-cron { border-radius: 9px; background: #0c0b1466; border: 1px solid var(--line); height: 33px; gap: 0; overflow: hidden; font-variant-numeric: tabular-nums }
.stepper:focus-within,#sc-cron:focus { border-color: var(--lilac) }
.stepper button { width: 32px; height: 100%; color: var(--violet); background: var(--wash); font-size: 16px }
.stepper button:focus-visible { outline-offset: -2px }
.stepper input,#sc-cron { appearance: textfield; text-align: center; color: var(--ink); outline: none; font-size: 13px; width: 58px }
.stepper input { background: transparent; border: none }
.stepper input::-webkit-inner-spin-button { appearance: none }
.stepper input[aria-invalid=true],.notice.error { color: #ffacb6 }
#sc-cron { width: 124px; font-family: Consolas,monospace }
.settings-placeholder { padding:16px var(--edge); display:grid; gap:14px; grid-template-columns:1fr 1fr; overflow:hidden }
.settings-placeholder div { padding:18px; border-radius:15px; border:1px solid var(--line); background:var(--wash) }
.settings-placeholder div:first-child { grid-column:1 / -1 }
.settings-placeholder b,.settings-placeholder span { display:block; background:#dfd5ff10; border-radius:6px; width:90px; height:16px }
.settings-placeholder span { margin:20px 0 10px; height:24px; width:100%; background:linear-gradient(90deg,#dfd5ff0d 48%,transparent 48% 89%,#dfd5ff12 89%) }
.state { flex: 1; display: grid; justify-items: center; align-content: center; gap: 14px; color: var(--hint) }
.notice { font-size: 12px; padding: 7px var(--edge); background: var(--wash); color: #86dbc3 }
footer { background: #191822ee; border-top: 1px solid var(--line); border-bottom: none; box-shadow: 0 -9px 24px #0001 }
footer .sc-btn { height: 35px }
@container (max-width: 680px) {
  .panels,.settings-placeholder { grid-template-columns: 1fr; padding: 12px }
  header,footer { padding: 12px; gap: 5px; flex-wrap: wrap }
  header small,footer .cancel { display: none }
  footer .sc-btn { flex: 1; padding: 0 7px }
}
</style>
