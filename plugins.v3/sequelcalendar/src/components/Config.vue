<template>
  <div class="sc-cfg-root">
    <div class="sc-cfg-head">
      <div>
        <div class="sc-cfg-title">续集日历 · 设置</div>
        <div class="sc-cfg-sub">仅展示日历与提醒，绝不自动建订阅；点击海报卡片「订阅」后才加入 MoviePilot</div>
      </div>
      <div class="sc-cfg-head-ops">
        <button class="sc-btn sc-btn-ghost" @click="emit('switch')">
          <v-icon icon="mdi-calendar-star" size="15" />
          <span>返回日历</span>
        </button>
        <button class="sc-icon-btn" @click="emit('close')">
          <v-icon icon="mdi-close" size="18" />
        </button>
      </div>
    </div>

    <div v-if="msg.text" class="sc-cfg-msg" :class="'msg-' + msg.type">
      {{ msg.text }}
    </div>

    <div v-if="!ready" class="sc-sec-sub">{{ msg.text || "正在加载设置…" }}</div>
    <template v-if="ready">
    <div class="sc-cfg-section">
      <div class="sc-sec-title">监控的 Emby 媒体库</div>
      <div class="sc-sec-sub">点击勾选需要追踪续集/新季的栏目（默认已选 7 个影视动画栏目）</div>
      <div class="sc-lib-grid">
        <button
          v-for="lib in availableLibraries"
          :key="lib"
          type="button"
          class="sc-lib-chip"
          :class="{ selected: config.libraries.includes(lib) }"
          @click="toggleLib(lib)"
        >
          <v-icon :icon="config.libraries.includes(lib) ? 'mdi-check-circle' : 'mdi-circle-outline'" size="15" />
          <span>{{ lib }}</span>
        </button>
      </div>
    </div>

    <div class="sc-cfg-section">
      <div class="sc-sec-title">追踪规则</div>
      <div class="sc-switch-grid">
        <label class="sc-switch-row">
          <div>
            <div class="sc-sw-label">启用定时同步</div>
            <div class="sc-sw-desc">按下方 Cron 定时增量刷新续集日历</div>
          </div>
          <input v-model="config.enabled" type="checkbox" class="sc-toggle" />
        </label>

        <label class="sc-switch-row">
          <div>
            <div class="sc-sw-label">发现新续集时推送提醒</div>
            <div class="sc-sw-desc">仅推送通知提醒查看，绝不自动订阅</div>
          </div>
          <input v-model="config.notify_new" type="checkbox" class="sc-toggle" />
        </label>

        <label class="sc-switch-row">
          <div>
            <div class="sc-sw-label">电影只追更新的续集</div>
            <div class="sc-sw-desc">开启后自动跳过早于库内同系列最新一部的老前传</div>
          </div>
          <input v-model="config.only_newer_movies" type="checkbox" class="sc-toggle" />
        </label>

        <label class="sc-switch-row">
          <div>
            <div class="sc-sw-label">剧集只追更高的新季</div>
            <div class="sc-sw-desc">只提示高于 Emby 库内最高季号的续订新季</div>
          </div>
          <input v-model="config.only_newer_seasons" type="checkbox" class="sc-toggle" />
        </label>

        <label class="sc-switch-row">
          <div>
            <div class="sc-sw-label">忽略特别篇 (S00)</div>
            <div class="sc-sw-desc">过滤剧集与动画的 Season 0 番外/SP</div>
          </div>
          <input v-model="config.ignore_specials" type="checkbox" class="sc-toggle" />
        </label>
      </div>
    </div>

    <div class="sc-cfg-section">
      <div class="sc-sec-title">衍生追踪与新片定档</div>
      <label v-for="(desc, key) in sourceChoices" :key="key" class="sc-switch-row">
        <div>
          <div class="sc-sw-label">{{ desc[0] }}</div>
          <div class="sc-sw-desc">{{ desc[1] }}</div>
        </div>
        <input v-model="config[key]" type="checkbox" class="sc-toggle" />
      </label>
      <div class="sc-input-grid" v-if="config.premiere">
        <div class="sc-field">
          <label>未来定档天数（1–365）</label>
          <input v-model.number="config.future_days" type="number" min="1" max="365" />
        </div>
        <div class="sc-field">
          <label>电影回看天数（14–365）</label>
          <input v-model.number="config.movie_past_days" type="number" min="14" max="365" />
        </div>
        <div class="sc-field">
          <label>剧集回看天数（14–365）</label>
          <input v-model.number="config.tv_past_days" type="number" min="14" max="365" />
        </div>
        <div class="sc-field">
          <label>每栏目展示上限（1–100）</label>
          <input v-model.number="config.per_library" type="number" min="1" max="100" />
        </div>
      </div>
    </div>
    <div class="sc-cfg-section">
      <div class="sc-sec-title">调度与性能</div>
      <div class="sc-input-grid">
        <div class="sc-field">
          <label>定时扫描 Cron</label>
          <input v-model="config.cron" type="text" placeholder="30 4 * * *" />
        </div>
        <div class="sc-field">
          <label>已上线续集最低评分（0 不过滤）</label>
          <input v-model.number="config.min_vote" type="number" min="0" max="10" step="0.5" />
        </div>
        <div class="sc-field">
          <label>TMDB 并发线程数（1-8）</label>
          <input v-model.number="config.max_workers" type="number" min="1" max="8" step="1" />
        </div>
      </div>
    </div>

    <div class="sc-cfg-foot">
      <div class="sc-cfg-foot-left">
        <button class="sc-btn sc-btn-ghost" :disabled="saving" @click="save(true, false)">
          <v-icon icon="mdi-radar" size="15" />
          <span>保存并立即扫描</span>
        </button>
        <button class="sc-btn sc-btn-ghost" :disabled="saving" title="忽略本地缓存，重新全量拉取 TMDB" @click="save(true, true)">
          <v-icon icon="mdi-database-refresh-outline" size="15" />
          <span>强制全量刷新 TMDB</span>
        </button>
      </div>
      <div class="sc-cfg-foot-right">
        <button class="sc-btn sc-btn-ghost" @click="emit('close')">取消</button>
        <button class="sc-btn sc-btn-primary" :disabled="saving" @click="save(false, false)">
          <v-icon icon="mdi-content-save-outline" size="15" />
          <span>{{ saving ? '保存中...' : '保存设置' }}</span>
        </button>
      </div>
    </div>
    </template>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted } from 'vue'

const props = defineProps({
  model: { type: Object, default: () => ({}) },
  api: { type: Object, default: () => ({}) },
})
const emit = defineEmits(['action', 'switch', 'close'])

const saving = ref(false)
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
const sourceChoices = {
  anime: ['动画关联', '通过 AniList 查询剧场版、OVA、续篇与番外'],
  spinoff: ['影视衍生', '按 Wikidata 的衍生和改编关系追踪'],
  universe: ['同宇宙', '追踪 Wikidata 同系列跨影视作品'],
  premiere: ['新片定档', '按 7 栏目差异门禁精选未来定档与近期补漏（默认电影回看 120 天 / 剧集 90 天）'],
  show_undated: ['显示无日期待定档条目', '在即将上线末尾显示有海报的待定档作品，关闭后继续后台巡检'],
}
const config = ref({
  anime: true, spinoff: true, universe: true, premiere: true,
  show_undated: false, future_days: 90, movie_past_days: 120, tv_past_days: 90, per_library: 20,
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

async function load() {
  try {
    const res = await props.api.get('plugin/SequelCalendar/config')
    if (!res?.success || !res.data?.config) throw new Error('配置暂不可用')
    if (res && res.success && res.data) {
      if (Array.isArray(res.data.available_libraries) && res.data.available_libraries.length) {
        availableLibraries.value = res.data.available_libraries
      }
      if (res.data.config) {
        config.value = {
          ...config.value,
          ...res.data.config,
          libraries: Array.isArray(res.data.config.libraries)
            ? [...res.data.config.libraries]
            : [...config.value.libraries],
        }
      }
    }
    ready.value = true
    props.api.get('plugin/SequelCalendar/libraries').then(result => {
      const names = result?.data?.available_libraries
      if (Array.isArray(names) && names.length) availableLibraries.value = names
    }).catch(() => { /* keep cached libraries */ })
  } catch (err) {
    msg.value = { text: `读取配置失败：${err.message || err}`, type: 'error' }
  }
}

async function save(runNow = false, forceRefresh = false) {
  saving.value = true
  msg.value = { text: '', type: 'success' }
  try {
    const res = await props.api.post('plugin/SequelCalendar/config', {
      ...config.value,
      run_now: runNow,
      force_refresh: forceRefresh,
    })
    if (res && res.success) {
      msg.value = {
        text: runNow
          ? (forceRefresh ? '已保存并启动强制全量 TMDB 刷新，请返回日历查看进度。' : '设置已保存并已启动后台扫描，正在返回日历...')
          : '设置已保存。',
        type: 'success',
      }
      if (runNow) {
        if (switchTimer) clearTimeout(switchTimer)
        switchTimer = setTimeout(() => emit('switch'), 600)
      }
    } else {
      msg.value = { text: (res && res.message) || '保存失败', type: 'error' }
    }
  } catch (err) {
    msg.value = { text: `保存异常：${err.message || err}`, type: 'error' }
  } finally {
    saving.value = false
  }
}

let switchTimer = null
onMounted(load)
onUnmounted(() => {
  if (switchTimer) clearTimeout(switchTimer)
})
</script>

<style scoped>
.sc-cfg-root {
  color: rgb(var(--v-theme-on-surface));
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 4px 2px 12px;
}
.sc-cfg-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding: 12px 16px;
  border-radius: 14px;
  background: rgba(var(--v-theme-surface), 0.72);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.08);
}
.sc-cfg-title {
  font-size: 17px;
  font-weight: 700;
}
.sc-cfg-sub {
  font-size: 12px;
  opacity: 0.62;
  margin-top: 2px;
}
.sc-cfg-head-ops {
  display: flex;
  align-items: center;
  gap: 6px;
}
.sc-cfg-msg {
  padding: 9px 14px;
  border-radius: 10px;
  font-size: 12.5px;
  font-weight: 500;
}
.sc-cfg-msg.msg-success { background: rgba(16, 185, 129, 0.16); color: #34d399; }
.sc-cfg-msg.msg-error { background: rgba(239, 68, 68, 0.16); color: #f87171; }

.sc-cfg-section {
  padding: 14px 16px;
  border-radius: 14px;
  background: rgba(var(--v-theme-surface), 0.65);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.08);
}
.sc-sec-title {
  font-size: 14px;
  font-weight: 700;
  margin-bottom: 3px;
}
.sc-sec-sub {
  font-size: 12px;
  opacity: 0.58;
  margin-bottom: 12px;
}

.sc-lib-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.sc-lib-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 13px;
  border-radius: 10px;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.12);
  background: transparent;
  color: rgba(var(--v-theme-on-surface), 0.75);
  font-size: 13px;
  cursor: pointer;
  transition: all 0.15s ease;
}
.sc-lib-chip.selected {
  background: rgba(var(--v-theme-primary), 0.16);
  border-color: rgba(var(--v-theme-primary), 0.5);
  color: rgb(var(--v-theme-primary));
  font-weight: 600;
}

.sc-switch-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 10px 18px;
  margin-top: 8px;
}
.sc-switch-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 10px;
  border-radius: 10px;
  background: rgba(var(--v-theme-on-surface), 0.035);
  cursor: pointer;
}
.sc-sw-label {
  font-size: 13px;
  font-weight: 600;
}
.sc-sw-desc {
  font-size: 11.5px;
  opacity: 0.58;
}
.sc-toggle {
  width: 18px;
  height: 18px;
  accent-color: rgb(var(--v-theme-primary));
  cursor: pointer;
}

.sc-input-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
  gap: 12px;
  margin-top: 8px;
}
.sc-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.sc-field label {
  font-size: 12px;
  opacity: 0.68;
}
.sc-field input {
  padding: 7px 10px;
  border-radius: 9px;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.14);
  background: rgba(var(--v-theme-on-surface), 0.04);
  color: rgb(var(--v-theme-on-surface));
  font-size: 13px;
  outline: none;
}
.sc-field input:focus {
  border-color: rgb(var(--v-theme-primary));
}

.sc-cfg-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding: 4px 2px;
}
.sc-cfg-foot-left,
.sc-cfg-foot-right {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.sc-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 14px;
  border-radius: 9px;
  border: 1px solid transparent;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}
.sc-btn:disabled { opacity: 0.5; cursor: not-allowed; }
.sc-btn-primary { background: rgb(var(--v-theme-primary)); color: #fff; }
.sc-btn-ghost { background: rgba(var(--v-theme-on-surface), 0.07); color: rgb(var(--v-theme-on-surface)); }
.sc-icon-btn {
  width: 32px;
  height: 32px;
  border-radius: 9px;
  border: none;
  background: transparent;
  color: rgba(var(--v-theme-on-surface), 0.72);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}
</style>
