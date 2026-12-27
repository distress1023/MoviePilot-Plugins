<template>
  <div ref="rootEl" class="sc-root">
    <!-- 顶部极简导航栏 -->
    <header class="sc-header">
      <div class="sc-brand">
        <div class="sc-title-row">
          <span class="sc-title">续集日历</span>
          <button type="button" class="sc-ver" title="显示或隐藏本次页面性能数据"
              :aria-pressed="showStats" @click="showStats = !showStats">v{{ version }}</button>
        </div>
        <div class="sc-sub">
          <template v-if="lastSummary && lastSummary.finished_at">
            追踪 {{ lastSummary.movies_scanned || 0 }} 电影 · {{ lastSummary.series_scanned || 0 }} 剧集
            <span class="sc-dot">·</span>
            上次同步 {{ shortTime(lastSummary.finished_at) }}
            <template v-if="graphCoverage && !graphCoverage.complete && graphCoverage.total > 0">
              <span class="sc-dot">·</span>
              <span class="sc-cov-hint">衍生索引 {{ graphCoverage.percent }}%（余项下轮续查）</span>
            </template>
          </template>
          <template v-else>
            仅手动点击后才加入 MoviePilot 订阅
          </template>
        </div>
      </div>

      <!-- 中央分段切换（数字随当前类型/栏目/搜索词实时联动） -->
      <nav class="sc-seg" role="tablist">
        <button
          v-for="t in mainTabs"
          :key="t.key"
          class="sc-seg-btn"
          :class="{ active: activeTab === t.key }"
          @click="switchTab(t.key)"
        >
          <span v-if="t.key === 'logs' && progress.running" class="sc-live-dot" />
          <span>{{ t.label }}</span>
          <span v-if="t.count !== null" class="sc-seg-num">{{ t.count }}</span>
        </button>
      </nav>

      <!-- 右侧紧凑操作 -->
      <div class="sc-actions">
        <button
          v-if="!progress.running"
          class="sc-btn sc-btn-primary"
          :disabled="startingScan"
          @click="startScan(false)"
        >
          <v-icon icon="mdi-radar" size="15" />
          <span>{{ startingScan ? '启动中' : '扫描' }}</span>
        </button>
        <button
          v-else
          class="sc-btn sc-btn-danger"
          @click="stopScan"
        >
          <v-icon icon="mdi-stop-circle-outline" size="15" />
          <span>停止</span>
        </button>
        <button class="sc-icon-btn" title="同步 MP 订阅状态" :disabled="syncingSubs" @click="syncSubscribes">
          <v-icon icon="mdi-sync" size="17" :class="{ 'sc-spin': syncingSubs }" />
        </button>
        <button class="sc-icon-btn" title="插件设置" @click="emit('switch')">
          <v-icon icon="mdi-cog-outline" size="17" />
        </button>
        <button class="sc-icon-btn" title="关闭" @click="emit('close')">
          <v-icon icon="mdi-close" size="17" />
        </button>
      </div>
    </header>

    <!-- 后台扫描细进度条 -->
    <div v-if="progress.running" class="sc-progress-strip">
      <div class="sc-progress-meta">
        <span class="sc-live-dot" />
        <span class="sc-progress-stage">{{ progress.stage || '正在扫描 Emby 与 TMDB...' }}</span>
        <span class="sc-progress-pct">{{ progressPercent }}% ({{ progress.done || 0 }}/{{ progress.total || 1 }})</span>
        <button class="sc-link-btn" @click="switchTab('logs')">查看实时日志 →</button>
      </div>
      <div class="sc-progress-track">
        <div class="sc-progress-fill" :style="{ width: progressPercent + '%' }" />
      </div>
    </div>

    <!-- 主体：运行日志视图 -->
    <section v-if="activeTab === 'logs'" class="sc-logs-wrap">
      <div class="sc-logs-bar">
        <div class="sc-logs-title">
          <span class="sc-live-dot" :class="{ idle: !progress.running }" />
          <span>运行日志</span>
          <span class="sc-muted">（共 {{ logs.length }} 条，扫描中自动刷新）</span>
        </div>
        <div class="sc-logs-ops">
          <button class="sc-btn sc-btn-ghost" :disabled="loadingLogs" @click="fetchLogs">
            <v-icon icon="mdi-refresh" size="14" />
            <span>刷新</span>
          </button>
          <button class="sc-btn sc-btn-ghost" @click="clearLogs">
            <v-icon icon="mdi-delete-sweep-outline" size="14" />
            <span>清空</span>
          </button>
        </div>
      </div>

      <div v-if="logs.length" class="sc-log-console">
        <div v-for="entry in logs" :key="entry.id" class="sc-log-line">
          <span class="sc-log-ts">{{ entry.ts }}</span>
          <span class="sc-log-lvl" :class="'lvl-' + (entry.level || 'info').toLowerCase()">
            {{ entry.level || 'INFO' }}
          </span>
          <span class="sc-log-msg">{{ entry.message }}</span>
        </div>
      </div>
      <div v-else class="sc-empty">
        <v-icon icon="mdi-text-box-search-outline" size="34" class="sc-empty-ico" />
        <div class="sc-empty-title">暂无运行日志</div>
        <div class="sc-empty-sub">点击右上角「扫描」后，Emby 读取、TMDB 进度与手动订阅操作都会实时记录在此。</div>
      </div>
    </section>

    <!-- 主体：影视海报墙日历视图 -->
    <section v-else class="sc-calendar-body">
      <!-- 两层紧凑轻筛选条 -->
      <div class="sc-filter-bar">
        <div class="sc-filter-left">
          <div class="sc-mini-group">
            <button
              v-for="mt in mediaTypeTabs"
              :key="mt.key"
              class="sc-pill"
              :class="{ active: filterType === mt.key, zero: mt.count === 0 && filterType !== mt.key }"
              @click="setMediaType(mt.key)"
            >
              <span>{{ mt.label }}</span>
              <span class="sc-pill-cnt">{{ mt.count }}</span>
            </button>
          </div>
          <span class="sc-sep" />
          <div class="sc-lib-group">
            <button
              class="sc-pill"
              :class="{ active: filterLibrary === 'all' }"
              @click="setLibrary('all')"
            >
              <span>全部栏目</span>
              <span class="sc-pill-cnt">{{ allLibraryCount }}</span>
            </button>
            <button
              v-for="lib in libraryList"
              :key="lib"
              class="sc-pill"
              :class="{ active: filterLibrary === lib, zero: (libraryCounts[lib] || 0) === 0 && filterLibrary !== lib }"
              @click="setLibrary(lib)"
            >
              <span>{{ lib }}</span>
              <span class="sc-pill-cnt">{{ libraryCounts[lib] || 0 }}</span>
            </button>
          </div>
        </div>

        <div class="sc-filter-right">
          <div v-if="activeTab === 'upcoming' || activeTab === 'released'" class="sc-size-seg" aria-label="作品关系">
            <button v-for="(name, id) in relations" :key="id" class="sc-size-btn"
              :class="{ active: relation === id }" @click="relation = id; page = 1">{{ name }}</button>
          </div>
          <select v-model.number="minRating" class="sc-select" title="最低评分，仅限已上映或开播作品" @change="page = 1">
            <option :value="0">最低评分</option>
            <option v-for="n in [5,6,7,7.5,8,8.5,9]" :key="n" :value="n">{{ n }} 分以上</option>
          </select>
          <select v-model.number="minVotes" class="sc-select" title="最低评分人数，仅限已上线作品，剧集按全剧统计" @change="page = 1">
            <option :value="0">最低评分人数</option>
            <option v-for="n in [1,10,50,100,500,1000,5000]" :key="n" :value="n">{{ n }} 人以上</option>
          </select>
          <!-- 排序 -->
          <select v-model="sortMode" class="sc-select" title="排序方式" @change="onSortChange">
            <option value="smart">智能排序</option>
            <option value="date_desc">上映最新</option>
            <option value="date_asc">上映最早</option>
            <option value="vote_desc">评分最高</option>
          </select>

          <!-- 每页条数（50 / 100 / 全部） -->
          <div class="sc-size-seg" title="每页显示数量">
            <button
              v-for="opt in pageSizeOptions"
              :key="opt.value"
              class="sc-size-btn"
              :class="{ active: pageSize === opt.value }"
              @click="setPageSize(opt.value)"
            >
              {{ opt.label }}
            </button>
          </div>

          <!-- 搜索框 -->
          <div class="sc-search-box">
            <v-icon icon="mdi-magnify" size="15" class="sc-search-ico" />
            <input
              v-model="searchQuery"
              type="text"
              class="sc-search-input"
              placeholder="搜片名 / 系列 / 源影片..."
              @input="onSearchInput"
            />
            <button v-if="searchQuery" class="sc-search-clear" @click="clearSearch">
              <v-icon icon="mdi-close" size="13" />
            </button>
          </div>
        </div>
      </div>

      <div ref="results" class="sc-results" tabindex="0" role="region" aria-label="续集海报列表">
        <div v-if="activeTab === 'ignored' && Object.keys(muted).length" class="sc-muted">
          <span>已忽略系列与宇宙</span>
          <button v-for="(name, key) in muted" :key="key" class="sc-pill" :disabled="!!busyKey"
            @click="toggleFamily({ family_key: key }, false)">恢复《{{ name }}》</button>
        </div>
        <!-- 骨架加载 -->
        <div v-if="loading && !items.length" class="sc-grid">
          <div v-for="n in 14" :key="n" class="sc-skel-card">
            <div class="sc-skel-poster" />
            <div class="sc-skel-line w80" />
            <div class="sc-skel-line w50" />
          </div>
        </div>

        <div v-else-if="failed && !rows.length" class="sc-empty">
          <button class="sc-btn sc-btn-ghost" @click="refresh">重新加载日历</button>
        </div>
        <!-- 空态 -->
        <div v-else-if="!items.length" class="sc-empty">
          <v-icon icon="mdi-movie-open-outline" size="38" class="sc-empty-ico" />
          <div class="sc-empty-title">
            {{ progress.running ? '正在建立 Emby 续集索引...' : '当前筛选下没有作品' }}
          </div>
          <div class="sc-empty-sub">
            {{
              progress.running
                ? '剧集扫描完成后会自动先行展示，请稍候片刻或切到「日志」查看实时进度。'
                : '可以切换上方分组/栏目、清空搜索关键词，或点击右上角「扫描」同步最新数据。'
            }}
          </div>
          <button v-if="hasActiveFilter" class="sc-btn sc-btn-ghost sc-mt12" @click="resetFilters">
            重置筛选条件
          </button>
        </div>

        <!-- 分组海报墙 -->
        <PosterWall v-else :groups="groupedItems" :busy-key="busyKey" :day="today"
          @detail="openDetail" @subscribe="subscribeOne" @ignore="toggleIgnore" />

        <!-- 底部分页与条数控制栏 -->
        <div v-if="total > 0" class="sc-pager">
          <div class="sc-pager-left">
            <span class="sc-pager-info">
              <template v-if="pageSize === 0">已显示全部 {{ total }} 条</template>
              <template v-else>
                显示第 {{ (page - 1) * pageSize + 1 }}–{{ Math.min(page * pageSize, total) }} 条 / 共 {{ total }} 条
              </template>
            </span>
          </div>

          <div v-if="pageSize > 0 && totalPages > 1" class="sc-pager-pages">
            <button class="sc-pg-btn" :disabled="page <= 1" @click="goPage(page - 1)">上一页</button>
            <template v-for="(p, idx) in visiblePages" :key="idx">
              <span v-if="p === '...'" class="sc-pg-dots">…</span>
              <button
                v-else
                class="sc-pg-num"
                :class="{ active: page === p }"
                @click="goPage(p)"
              >
                {{ p }}
              </button>
            </template>
            <button class="sc-pg-btn" :disabled="page >= totalPages" @click="goPage(page + 1)">下一页</button>
          </div>

          <div class="sc-size-seg">
            <button
              v-for="opt in pageSizeOptions"
              :key="opt.value"
              class="sc-size-btn"
              :class="{ active: pageSize === opt.value }"
              @click="setPageSize(opt.value)"
            >
              {{ opt.label }}
            </button>
          </div>
        </div>
      </div>
    </section>

    <!-- 详情弹窗（点击任意海报打开） -->
    <div v-if="detailItem" class="sc-modal-mask" @click.self="detailItem = null">
      <div class="sc-modal">
        <button class="sc-modal-close" aria-label="关闭详情" @click="detailItem = null">
          <v-icon icon="mdi-close" size="18" />
        </button>
        <div class="sc-modal-body">
          <div class="sc-modal-poster-col">
            <img v-if="detailItem.poster_url" @error="detailItem.poster_url = null" :src="detailItem.poster_url" :alt="detailItem.title" decoding="async" class="sc-modal-poster" />
            <div v-else class="sc-modal-poster sc-poster-fallback">
              <span>{{ detailItem.title }}</span>
              <v-icon icon="mdi-filmstrip" size="36" />
            </div>
          </div>
          <div class="sc-modal-info">
            <div class="sc-modal-badges">
              <span class="sc-inline-badge" :class="'tone-' + badgeInfo(detailItem).tone">
                {{ badgeInfo(detailItem).text }}
              </span>
              <span class="sc-inline-badge tone-neutral">
                {{ detailItem.relation_label || '正统续集' }}
              </span>
              <span v-if="detailItem.source_library" class="sc-inline-badge tone-neutral">
                {{ detailItem.source_library }}
              </span>
              <span v-if="detailItem.vote_average > 0" class="sc-inline-badge tone-gold">
                ★ {{ Number(detailItem.vote_average).toFixed(1) }}{{ detailItem.vote_count ? (detailItem.media_type === 'tv' ? ' · 全剧 ' : ' · ') + detailItem.vote_count + " 人" : "" }}
              </span>
            </div>

            <h3 class="sc-modal-title">{{ displayTitle(detailItem) }}</h3>
            <div v-if="detailItem.original_title && detailItem.original_title !== detailItem.title" class="sc-modal-orig">
              {{ detailItem.original_title }}
            </div>

            <div class="sc-modal-facts">
              <div><span class="sc-fact-k">上线日期</span><span>{{ detailItem.release_date || '待定档' }}</span></div>
              <div v-if="detailItem.media_type === 'tv' && detailItem.episode_count > 0">
                <span class="sc-fact-k">季集数</span><span>共 {{ detailItem.episode_count }} 集</span>
              </div>
              <div v-if="detailItem.collection_name">
                <span class="sc-fact-k">所属系列</span><span>{{ detailItem.collection_name }}</span>
              </div>
              <div><span class="sc-fact-k">作品来源</span><span>{{ detailItem.source_titles || '-' }}</span></div>
              <div>
                <span class="sc-fact-k">TMDB</span>
                <a :href="tmdbUrl(detailItem)" target="_blank" rel="noopener noreferrer" class="sc-tmdb-link">
                  #{{ detailItem.tmdb_id }} 前往查看 ↗
                </a>
              </div>
            </div>

            <p v-if="detailItem.overview" class="sc-modal-overview">{{ detailItem.overview }}</p>

            <div class="sc-modal-actions">
              <button v-if="detailItem.family_key" class="sc-btn sc-btn-ghost sc-btn-lg"
                :disabled="!!busyKey" @click="toggleFamily(detailItem, !detailItem.family_muted)">
                {{ detailItem.family_muted
                  ? `恢复《${detailItem.family_name || '系列'}》`
                  : `忽略《${detailItem.family_name || '系列'}》全部` }}
              </button>
              <button
                v-if="!detailItem.is_subscribed && !detailItem.is_ignored && !detailItem.family_muted"
                class="sc-btn sc-btn-primary sc-btn-lg"
                :disabled="busyKey === detailItem.item_key"
                @click="subscribeOne(detailItem)"
              >
                <v-icon icon="mdi-heart-plus-outline" size="16" />
                <span>{{ busyKey === detailItem.item_key ? '正在加入订阅...' : '加入 MoviePilot 订阅' }}</span>
              </button>
              <div v-else-if="detailItem.is_subscribed" class="sc-op-done sc-btn-lg">
                <v-icon icon="mdi-check-circle" size="16" />
                <span>已在 MoviePilot 订阅列表</span>
              </div>
              <button
                v-if="!detailItem.is_ignored"
                class="sc-btn sc-btn-ghost sc-btn-lg"
                :disabled="busyKey === detailItem.item_key"
                @click="toggleIgnore(detailItem, true)"
              >
                <v-icon icon="mdi-eye-off-outline" size="15" />
                <span>忽略这部</span>
              </button>
              <button
                v-else
                class="sc-btn sc-btn-ghost sc-btn-lg"
                :disabled="busyKey === detailItem.item_key"
                @click="toggleIgnore(detailItem, false)"
              >
                <v-icon icon="mdi-restore" size="15" />
                <span>恢复显示</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <PerfStats v-if="showStats" />

    <!-- 底部轻量 Toast -->
    <transition name="sc-fade">
      <div v-if="toast.show" class="sc-toast" :class="'toast-' + toast.type">
        {{ toast.text }}
      </div>
    </transition>
  </div>
</template>

<script setup>
import { ref, shallowRef, computed, onMounted, onUnmounted, watch } from 'vue'
import PerfStats from './PerfStats.vue'
import PosterWall from './PosterWall.vue'
import { badgeInfo, displayTitle, posterUrl, savedSize, selectItems } from './calendar.js'

const props = defineProps({
  model: { type: Object, default: () => ({}) },
  api: { type: Object, default: () => ({}) },
})
const emit = defineEmits(['action', 'switch', 'close'])

const rootEl = ref(null)
const results = ref(null)
const showStats = ref(false)
const version = ref('1.4.1')
const graphCoverage = ref(null)
const activeTab = ref('upcoming')
const filterType = ref('all')
const filterLibrary = ref('all')
const searchQuery = ref('')
const sortMode = ref('smart')
const page = ref(1)

const pageSizeOptions = [
  { label: '50/页', value: 50 },
  { label: '100/页', value: 100 },
  { label: '全部', value: 0 },
]

function loadSavedPageSize() {
  try {
    return savedSize(localStorage.getItem('sc_page_size'))
  } catch {}
  return 50
}
const pageSize = ref(loadSavedPageSize())

const loading = ref(false)
const loadingLogs = ref(false)
const startingScan = ref(false)
const syncingSubs = ref(false)
const busyKey = ref('')

const today = ref(new Date().setHours(0, 0, 0, 0))
const rows = shallowRef([])
const relations = { all: '全部', sequel: '正统续集', related: '衍生宇宙' }
const relation = ref('all')
const minRating = ref(0)
const minVotes = ref(0)
const muted = shallowRef({})
const options = shallowRef({})
const localDay = computed(() => {
  const d = new Date(today.value)
  return new Date(+d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10)
})
const result = computed(() => selectItems(rows.value, activeTab.value === 'logs' ? 'calendar' : activeTab.value,
  filterType.value, filterLibrary.value, searchQuery.value, sortMode.value, {
    ...options.value, today: localDay.value, minVotes: minVotes.value, minRating: minRating.value,
    relation: relation.value,
  }))
const total = computed(() => result.value.list.length)
const items = computed(() => {
  const size = pageSize.value
  return size ? result.value.list.slice((page.value - 1) * size, page.value * size) : result.value.list
})
const tabCounts = computed(() => result.value.tabs)
const typeCounts = computed(() => result.value.types)
const libraryCounts = computed(() => result.value.libraries)
const trackedLibraries = ref([])
const progress = ref({ running: false, stage: '', done: 0, total: 1 })
const lastSummary = ref(null)
const logs = ref([])
const detailItem = ref(null)

const toast = ref({ show: false, text: '', type: 'info' })
let toastTimer = null
let pollTimer = null

function showToast(text, type = 'info') {
  toast.value = { show: true, text, type }
  if (toastTimer) clearTimeout(toastTimer)
  toastTimer = setTimeout(() => {
    toast.value.show = false
  }, 3200)
}

const mainTabs = computed(() => [
  { key: 'upcoming', label: '即将上线', count: tabCounts.value.upcoming ?? 0 },
  { key: 'released', label: '已上映', count: tabCounts.value.released ?? 0 },
  { key: 'premiere', label: '新片定档', count: tabCounts.value.premiere ?? 0 },
  { key: 'subscribed', label: '已订阅', count: tabCounts.value.subscribed ?? 0 },
  { key: 'ignored', label: '已忽略', count: tabCounts.value.ignored ?? 0 },
  { key: 'logs', label: '日志', count: null },
])

const mediaTypeTabs = computed(() => [
  { key: 'all', label: '全部', count: typeCounts.value.all ?? 0 },
  { key: 'movie', label: '电影', count: typeCounts.value.movie ?? 0 },
  { key: 'tv', label: '剧集', count: typeCounts.value.tv ?? 0 },
])

const libraryList = computed(() => {
  const list = [...(trackedLibraries.value || [])]
  for (const k of Object.keys(libraryCounts.value || {})) {
    if (!list.includes(k)) list.push(k)
  }
  return list
})

const allLibraryCount = computed(() => {
  let sum = 0
  for (const v of Object.values(libraryCounts.value || {})) {
    sum += Number(v || 0)
  }
  return sum
})

const hasActiveFilter = computed(
  () => relation.value !== 'all' || minRating.value > 0 || minVotes.value > 0 || filterType.value !== 'all' || filterLibrary.value !== 'all' || Boolean(searchQuery.value.trim())
)

const totalPages = computed(() => {
  if (pageSize.value <= 0) return 1
  return Math.max(1, Math.ceil((total.value || 0) / pageSize.value))
})

const visiblePages = computed(() => {
  const tp = totalPages.value
  const cur = page.value
  if (tp <= 7) return Array.from({ length: tp }, (_, i) => i + 1)
  const out = [1]
  if (cur > 3) out.push('...')
  for (let p = Math.max(2, cur - 1); p <= Math.min(tp - 1, cur + 1); p++) {
    out.push(p)
  }
  if (cur < tp - 2) out.push('...')
  out.push(tp)
  return out
})

const progressPercent = computed(() => {
  const d = Number(progress.value?.done || 0)
  const t = Math.max(1, Number(progress.value?.total || 1))
  return Math.min(100, Math.round((d * 100) / t))
})

function shortTime(ts) {
  if (!ts) return ''
  return String(ts).slice(5, 16)
}

function tmdbUrl(item) {
  const seg = item.media_type === 'tv' ? 'tv' : 'movie'
  return `https://www.themoviedb.org/${seg}/${item.tmdb_id}`
}

const groupedItems = computed(() => {
  const list = items.value || []
  if (!list.length) return []

  // 非智能排序时按所选排序平铺，不强行按 bucket 拆散
  if (sortMode.value !== 'smart' || (activeTab.value !== 'premiere' && activeTab.value !== 'upcoming')) {
    const titleMap = {
      premiere: '新片定档',
      upcoming: '即将上线',
      released: '已上映 / 已开播未入库',
      tbd: '已立项 / 已续订 · 待定档',
      subscribed: '已加入 MoviePilot 订阅',
      ignored: '已忽略列表',
    }
    const toneMap = {
      upcoming: 'soon',
      released: 'past',
      tbd: 'tbd',
      subscribed: 'soon',
      ignored: 'neutral',
      premiere: 'soon',
    }
    const cntText =
      pageSize.value > 0 && total.value > list.length
        ? `本页 ${list.length} / 共 ${total.value} 条`
        : `${total.value} 条`
    return [
      {
        key: `${activeTab.value}-${sortMode.value}`,
        title: titleMap[activeTab.value] || '全部',
        tone: toneMap[activeTab.value] || 'neutral',
        countText: cntText,
        items: list,
      },
    ]
  }

  const groups = []
  const byKey = new Map()
  const pushTo = (key, title, tone, item) => {
    if (!byKey.has(key)) {
      const g = { key, title, tone, items: [], countText: '' }
      byKey.set(key, g)
      groups.push(g)
    }
    byKey.get(key).items.push(item)
  }

  for (const it of list) {
    if ((activeTab.value === 'premiere' || it.bucket === 'upcoming') && it.release_date && it.release_date.length >= 7) {
      const ym = it.release_date.slice(0, 7)
      const [y, m] = ym.split('-')
      pushTo(`up-${ym}`, `${y} 年 ${parseInt(m, 10)} 月 · ${activeTab.value === 'premiere' ? '新片定档' : '即将上线'}`, 'soon', it)
    } else if (it.bucket === 'released') {
      pushTo('released', '已上映 / 已开播 · 待补齐', 'past', it)
    } else {
      pushTo('tbd', '已立项 / 续订 · 待定档', 'tbd', it)
    }
  }
  for (const g of groups) {
    g.countText = `${g.items.length} 条`
  }
  return groups
})

let disposed = false
let epoch = 0
let logSeq = 0
let detailSeq = 0
let revision = null
let polling = false
let syncing = false
let pendingPoll = false
const failed = ref(false)

function schedule(delay) {
  clearTimeout(pollTimer)
  if (disposed || document.hidden) return
  if (polling) { pendingPoll = true; return }
  const interval = progress.value.running ? 2200 : syncing ? 1200 : 30000
  pollTimer = setTimeout(poll, delay ?? interval)
}

function updateProgress(data) {
  progress.value = data.progress || { running: false }
  syncing = Boolean(data.syncing)
  today.value = new Date().setHours(0, 0, 0, 0)
}

async function refresh() {
  if (disposed) return
  const id = ++epoch
  loading.value = true
  try {
    const res = await props.api.get('plugin/SequelCalendar/snapshot')
    if (disposed || id !== epoch) return
    if (!res?.success || !Array.isArray(res.data?.items)) throw new Error('snapshot')
    const d = res.data
    failed.value = false
    if (revision !== d.revision || JSON.stringify(options.value) !== JSON.stringify(d.options || {})) {
      muted.value = d.muted || {}
      options.value = d.options || {}
      rows.value = d.items.map(i => ({ ...i, family_muted: Boolean(muted.value[i.family_key]) }))
      revision = d.revision
      if (page.value > totalPages.value) page.value = 1
      if (detailItem.value) {
        const fresh = rows.value.find(i => i.item_key === detailItem.value.item_key)
        if (!fresh) detailItem.value = null
        else Object.assign(detailItem.value, fresh, { poster_url: posterUrl(fresh) })
      }
    }
    trackedLibraries.value = d.tracked_libraries || []
    lastSummary.value = d.last_summary || null
    graphCoverage.value = d.graph_coverage || null
    if (d.version) version.value = d.version
    updateProgress(d)
  } catch {
    if (!disposed && id === epoch) {
      failed.value = true
      showToast('日历读取失败，稍后将重试', 'error')
    }
  } finally {
    if (!disposed && id === epoch) {
      loading.value = false
      if (!polling) schedule(failed.value ? 5000 : undefined)
    }
  }
}

async function fetchLogs() {
  if (disposed || activeTab.value !== 'logs') return
  const id = ++logSeq
  loadingLogs.value = true
  try {
    const res = await props.api.get('plugin/SequelCalendar/logs?limit=250')
    if (!disposed && id === logSeq && res?.success) logs.value = res.data.logs || []
  } catch {
    if (!disposed && id === logSeq) showToast('日志加载失败', 'error')
  } finally {
    if (id === logSeq) loadingLogs.value = false
  }
}

async function poll() {
  if (disposed || document.hidden || polling) return
  if (loading.value || busyKey.value || syncingSubs.value || startingScan.value) return schedule(1200)
  polling = true
  const id = epoch
  try {
    const res = await props.api.get('plugin/SequelCalendar/progress')
    if (disposed || id !== epoch || !res?.success) return
    const wasRunning = progress.value.running
    updateProgress(res.data)
    const finished = wasRunning && !progress.value.running
    if (finished || failed.value || revision !== res.data.revision) await refresh()
    if (disposed) return
    if (activeTab.value === 'logs' && !loadingLogs.value && (wasRunning || progress.value.running)) await fetchLogs()
    if (finished && !disposed) showToast('Emby 续集扫描已结束', 'success')
  } catch {
    // Retry only after this request completes. Never discard a good snapshot.
  } finally {
    polling = false
    schedule(pendingPoll ? 0 : failed.value ? 5000 : undefined)
    pendingPoll = false
  }
}

function onVisibility() {
  schedule(0)
}

function patchItem(key, fields) {
  ++epoch
  loading.value = false
  rows.value = rows.value.map(i => i.item_key === key ? { ...i, ...fields } : i)
  if (detailItem.value?.item_key === key) Object.assign(detailItem.value, fields)
  if (page.value > totalPages.value) page.value = 1
  schedule(1000)
}

// Reset only on navigation, never on a background refresh or an in-place action.
watch([activeTab, relation, minRating, minVotes, filterType, filterLibrary, searchQuery, sortMode, pageSize, page], () => {
  if (results.value) results.value.scrollTop = 0
  if (rootEl.value) rootEl.value.scrollTop = 0
})

function switchTab(k) {
  activeTab.value = k
  page.value = 1
  if (k === 'logs') fetchLogs()
}

function isMovieLibName(name) {
  return /电影|影片/.test(String(name || ''))
}

function isTvLibName(name) {
  return /剧集|电视剧|番剧/.test(String(name || ''))
}

function setMediaType(k) {
  filterType.value = k
  // 若当前选中的栏目与所选媒体类型天然互斥，自动重置为全部栏目避免空页
  if (filterLibrary.value !== 'all') {
    if (k === 'movie' && isTvLibName(filterLibrary.value)) filterLibrary.value = 'all'
    if (k === 'tv' && isMovieLibName(filterLibrary.value)) filterLibrary.value = 'all'
  }
  page.value = 1
}

function setLibrary(lib) {
  filterLibrary.value = lib
  if (lib !== 'all') {
    if (isTvLibName(lib) && filterType.value === 'movie') filterType.value = 'all'
    if (isMovieLibName(lib) && filterType.value === 'tv') filterType.value = 'all'
  }
  page.value = 1
}

function setPageSize(val) {
  pageSize.value = val
  page.value = 1
  try {
    localStorage.setItem('sc_page_size', String(val))
  } catch {}
}

function onSortChange() {
  page.value = 1
}

function resetFilters() {
  minVotes.value = minRating.value = 0
  relation.value = 'all'
  filterType.value = 'all'
  filterLibrary.value = 'all'
  searchQuery.value = ''
  sortMode.value = 'smart'
  page.value = 1
}

function onSearchInput() {
  page.value = 1
}

function clearSearch() {
  searchQuery.value = ''
  page.value = 1
}

function goPage(p) {
  page.value = p
}

async function openDetail(item) {
  const id = ++detailSeq
  detailItem.value = { ...item, poster_url: posterUrl(item) }
  try {
    const res = await props.api.get('plugin/SequelCalendar/detail?key=' + encodeURIComponent(item.item_key))
    if (!disposed && id === detailSeq && detailItem.value && res?.success) {
      detailItem.value.overview = res.data.overview
    }
  } catch {
    // Basic facts and manual actions remain usable without the synopsis.
  }
}

async function subscribeOne(item) {
  if (!item || busyKey.value) return
  busyKey.value = item.item_key
  try {
    const res = await props.api.post('plugin/SequelCalendar/subscribe', { key: item.item_key })
    if (res && res.success) {
      patchItem(item.item_key, { is_subscribed: 1, is_ignored: 0 })
      showToast(res.message || `已将《${item.title}》加入订阅`, 'success')
    } else {
      showToast((res && res.message) || '添加订阅失败', 'error')
    }
  } catch (err) {
    showToast(`订阅请求异常：${err.message || err}`, 'error')
  } finally {
    busyKey.value = ''
  }
}

async function toggleFamily(item, ignored) {
  if (busyKey.value) return
  busyKey.value = item.item_key || item.family_key
  try {
    const res = await props.api.post('plugin/SequelCalendar/family', {
      key: item.item_key, family_key: item.family_key, ignored,
    })
    if (!res?.success) return showToast(res?.message || '操作失败', 'error')
    detailItem.value = null
    showToast(res.message, 'info')
    await refresh()
  } catch {
    showToast('系列状态更新失败，请刷新后重试', 'error')
  } finally {
    busyKey.value = ''
  }
}

async function toggleIgnore(item, ignored) {
  if (item?.family_muted && !item.is_ignored) return toggleFamily(item, false)
  if (!item || busyKey.value) return
  busyKey.value = item.item_key
  try {
    const res = await props.api.post('plugin/SequelCalendar/ignore', {
      key: item.item_key,
      ignored,
    })
    if (res && res.success) {
      showToast(res.message || (ignored ? '已忽略' : '已恢复'), 'info')
      if (detailItem.value && detailItem.value.item_key === item.item_key) {
        detailItem.value = null
      }
      patchItem(item.item_key, { is_ignored: Number(ignored) })
    } else {
      showToast((res && res.message) || '操作失败', 'error')
    }
  } finally {
    busyKey.value = ''
  }
}

async function startScan(force = false) {
  startingScan.value = true
  try {
    const res = await props.api.post('plugin/SequelCalendar/scan', { force })
    if (res && res.success) {
      progress.value = { running: true, stage: '正在读取 Emby 媒体库...', done: 0, total: 1 }
      showToast(res.message || '已启动后台扫描', 'info')
      ++epoch
      loading.value = false
      schedule(800)
      if (activeTab.value === 'logs') await fetchLogs()
    }
  } finally {
    startingScan.value = false
  }
}

async function stopScan() {
  await props.api.post('plugin/SequelCalendar/stop', {})
  showToast('已发送停止请求', 'info')
}

async function syncSubscribes() {
  syncingSubs.value = true
  try {
    const res = await props.api.post('plugin/SequelCalendar/sync_subscribes', {})
    showToast(res.message || '已同步订阅状态', res.success ? 'success' : 'error')
    if (res.success) await refresh()
  } finally {
    syncingSubs.value = false
  }
}

async function clearLogs() {
  await props.api.post('plugin/SequelCalendar/logs/clear', {})
  await fetchLogs()
  showToast('日志已清空', 'info')
}

onMounted(() => {
  document.addEventListener('visibilitychange', onVisibility)
  refresh()
})

onUnmounted(() => {
  disposed = true
  ++epoch
  ++logSeq
  ++detailSeq
  document.removeEventListener('visibilitychange', onVisibility)
  clearTimeout(pollTimer)
  clearTimeout(toastTimer)
})
</script>

<style scoped>
.sc-muted { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin: 12px 0; font-size: 13px; }
.sc-root {
  color: rgb(var(--v-theme-on-surface));
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
  position: relative;
  /* Match MoviePilot's 24px dialog margins plus its 1px border on each side.
     Give short lists and empty/log views exactly the same space as a long list. */
  height: calc(100vh - 50px);
  height: calc(100dvh - 50px);
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  padding: 4px 2px 0;
  min-width: 0;
  overflow: hidden;
}
.sc-header, .sc-progress-strip, .sc-filter-bar, .sc-logs-bar {
  flex: none;
}
.sc-calendar-body, .sc-logs-wrap {
  display: flex;
  flex-direction: column;
  flex: 1 1 0;
  min-height: 0;
}
.sc-results {
  flex: 1 1 0;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  overscroll-behavior: contain;
  overflow-anchor: none;
  scrollbar-gutter: stable;
  padding: 0 2px 22px;
}
.sc-results:focus:not(:focus-visible) { outline: none; }
.sc-results:focus-visible { outline: 1px solid rgba(var(--v-theme-primary), 0.55); outline-offset: -1px; }
/* A single scrolling surface on short or narrow screens keeps all controls reachable. */
@media (max-height: 640px), (max-width: 760px) {
  .sc-root {
    display: block;
    overflow-y: auto;
    overscroll-behavior: contain;
    scrollbar-gutter: stable;
    overflow-anchor: none;
  }
  .sc-calendar-body, .sc-results { display: block; overflow: visible; }
  .sc-filter-left, .sc-filter-right, .sc-lib-group { min-width: 0; max-width: 100%; }
  .sc-logs-wrap { min-height: 45vh; }
  .sc-header .sc-seg { max-width: 100%; }
  .sc-results .sc-pager-pages { flex-wrap: wrap; }
  .sc-calendar-body .sc-sep { display: none; }
}

/* 顶部极简导航栏 */
.sc-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  padding: 12px 16px;
  border-radius: 14px;
  background: rgba(var(--v-theme-surface), 0.72);
  backdrop-filter: blur(16px);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.08);
  margin-bottom: 12px;
}
.sc-brand {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.sc-title-row {
  display: flex;
  align-items: baseline;
  gap: 8px;
}
.sc-title {
  font-size: 18px;
  font-weight: 700;
  letter-spacing: -0.02em;
}
.sc-ver {
  border: 0;
  padding: 0;
  cursor: pointer;
  background: transparent;
  color: inherit;
  font-size: 11px;
  opacity: 0.45;
  font-weight: 500;
}
.sc-sub {
  font-size: 12px;
  opacity: 0.62;
}
.sc-dot {
  margin: 0 5px;
  opacity: 0.45;
}

.sc-seg-btn:first-child .sc-seg-num,
.sc-pill:first-child .sc-pill-cnt { min-width: 4ch; }

/* 分段导航胶囊 */
.sc-seg {
  display: flex;
  align-items: center;
  gap: 2px;
  padding: 3px;
  border-radius: 10px;
  background: rgba(var(--v-theme-on-surface), 0.06);
  flex-wrap: wrap;
}
.sc-seg-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 11px;
  border-radius: 8px;
  border: none;
  background: transparent;
  color: rgba(var(--v-theme-on-surface), 0.72);
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 0.16s ease, color 0.16s ease;
}
.sc-seg-btn:hover {
  color: rgb(var(--v-theme-on-surface));
}
.sc-seg-btn.active {
  background: rgba(var(--v-theme-surface), 0.92);
  color: rgb(var(--v-theme-on-surface));
  font-weight: 600;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.18);
}
.sc-seg-num {
  min-width: 3ch;
  text-align: center;
  font-size: 11px;
  opacity: 0.58;
  font-variant-numeric: tabular-nums;
}

/* 顶部按钮 */
.sc-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}
.sc-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 6px 12px;
  border-radius: 9px;
  border: 1px solid transparent;
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.15s ease;
}
.sc-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.sc-btn-primary {
  background: rgb(var(--v-theme-primary));
  color: #fff;
}
.sc-btn-primary:hover:not(:disabled) {
  filter: brightness(1.08);
}
.sc-btn-danger {
  background: rgba(239, 68, 68, 0.18);
  color: #f87171;
  border-color: rgba(239, 68, 68, 0.35);
}
.sc-btn-ghost {
  background: rgba(var(--v-theme-on-surface), 0.06);
  color: rgb(var(--v-theme-on-surface));
}
.sc-btn-ghost:hover:not(:disabled) {
  background: rgba(var(--v-theme-on-surface), 0.12);
}
.sc-btn-lg {
  padding: 8px 16px;
  font-size: 13px;
}
.sc-mt12 {
  margin-top: 12px;
}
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
  transition: background 0.15s;
}
.sc-icon-btn:hover {
  background: rgba(var(--v-theme-on-surface), 0.08);
  color: rgb(var(--v-theme-on-surface));
}

/* 扫描进度细条 */
.sc-progress-strip {
  padding: 8px 14px 10px;
  border-radius: 12px;
  background: rgba(var(--v-theme-primary), 0.09);
  border: 1px solid rgba(var(--v-theme-primary), 0.2);
  margin-bottom: 12px;
}
.sc-progress-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  margin-bottom: 6px;
  flex-wrap: wrap;
}
.sc-progress-stage {
  font-weight: 600;
}
.sc-progress-pct {
  opacity: 0.7;
  font-variant-numeric: tabular-nums;
}
.sc-link-btn {
  margin-left: auto;
  border: none;
  background: transparent;
  color: rgb(var(--v-theme-primary));
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.sc-progress-track {
  height: 3px;
  border-radius: 99px;
  background: rgba(var(--v-theme-on-surface), 0.12);
  overflow: hidden;
}
.sc-progress-fill {
  height: 100%;
  background: rgb(var(--v-theme-primary));
  border-radius: 99px;
  transition: width 0.35s ease;
}
.sc-live-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #22c55e;
  display: inline-block;
  animation: scPulse 1.4s infinite;
}
.sc-live-dot.idle {
  background: rgba(var(--v-theme-on-surface), 0.35);
  animation: none;
}
@keyframes scPulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.4; transform: scale(0.8); }
}
.sc-spin {
  animation: scSpin 0.9s linear infinite;
}
@keyframes scSpin {
  to { transform: rotate(360deg); }
}

/* 轻筛选条 */
.sc-filter-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding: 2px 4px 12px;
  border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.08);
  margin-bottom: 12px;
}
.sc-filter-left,
.sc-filter-right {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.sc-mini-group,
.sc-lib-group {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
}
.sc-sep {
  width: 1px;
  height: 16px;
  background: rgba(var(--v-theme-on-surface), 0.14);
  margin: 0 3px;
}
.sc-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.1);
  background: transparent;
  color: rgba(var(--v-theme-on-surface), 0.76);
  font-size: 12px;
  cursor: pointer;
  transition: background-color 0.14s ease, color 0.14s ease;
}
.sc-pill.zero {
  opacity: 0.4;
}
.sc-pill:hover {
  opacity: 1;
  border-color: rgba(var(--v-theme-on-surface), 0.28);
  color: rgb(var(--v-theme-on-surface));
}
.sc-pill.active {
  opacity: 1;
  background: rgba(var(--v-theme-primary), 0.18);
  border-color: rgba(var(--v-theme-primary), 0.5);
  color: rgb(var(--v-theme-primary));
  font-weight: 600;
}
.sc-pill-cnt {
  min-width: 3ch;
  text-align: center;
  font-size: 10.5px;
  opacity: 0.68;
  font-variant-numeric: tabular-nums;
}

/* 排序下拉 & 每页条数选择器 */
.sc-select {
  height: 28px;
  padding: 0 10px;
  border-radius: 8px;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.12);
  background: rgba(var(--v-theme-on-surface), 0.06);
  color: rgb(var(--v-theme-on-surface));
  font-size: 12px;
  outline: none;
  cursor: pointer;
}
.sc-select option {
  background: rgb(var(--v-theme-surface));
  color: rgb(var(--v-theme-on-surface));
}
.sc-size-seg {
  display: inline-flex;
  align-items: center;
  padding: 2px;
  border-radius: 8px;
  background: rgba(var(--v-theme-on-surface), 0.06);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.09);
}
.sc-size-btn {
  padding: 3px 8px;
  border-radius: 6px;
  border: none;
  background: transparent;
  color: rgba(var(--v-theme-on-surface), 0.68);
  font-size: 11.5px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 0.14s ease, color 0.14s ease;
}
.sc-size-btn:hover {
  color: rgb(var(--v-theme-on-surface));
}
.sc-size-btn.active {
  background: rgba(var(--v-theme-primary), 0.22);
  color: rgb(var(--v-theme-primary));
  font-weight: 700;
}

/* 搜索框 */
.sc-search-box {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: 999px;
  background: rgba(var(--v-theme-on-surface), 0.06);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.09);
  width: 190px;
}
.sc-search-ico {
  opacity: 0.5;
}
.sc-search-input {
  border: none;
  outline: none;
  background: transparent;
  color: rgb(var(--v-theme-on-surface));
  font-size: 12px;
  width: 100%;
}
.sc-search-clear {
  border: none;
  background: transparent;
  color: rgba(var(--v-theme-on-surface), 0.55);
  cursor: pointer;
  display: inline-flex;
}

/* 2:3 电影海报墙网格 */
.sc-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(156px, 1fr));
  gap: 18px 14px;
}

.sc-poster-fallback {
  width: 100%;
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 14px;
  text-align: center;
  font-size: 12px;
  opacity: 0.72;
  background: linear-gradient(155deg, rgba(124, 77, 255, 0.24), rgba(15, 23, 42, 0.55));
}

.sc-op-done {
  flex: 1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  height: 27px;
  border-radius: 7px;
  font-size: 12px;
  font-weight: 600;
  background: rgba(16, 185, 129, 0.15);
  color: #34d399;
}
.sc-logs-wrap {
  border-radius: 14px;
  background: rgba(var(--v-theme-surface), 0.72);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.09);
  overflow-y: auto;
}
.sc-logs-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 14px;
  border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.08);
}
.sc-logs-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13.5px;
  font-weight: 600;
}
.sc-muted {
  font-size: 12px;
  opacity: 0.55;
  font-weight: 400;
}
.sc-logs-ops {
  display: flex;
  gap: 6px;
}
.sc-log-console {
  flex: 1 1 auto;
  min-height: 0;
  overscroll-behavior: contain;
  overflow-y: auto;
  padding: 10px 14px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12px;
  line-height: 1.65;
  background: rgba(0, 0, 0, 0.22);
}
.sc-log-line {
  display: flex;
  align-items: baseline;
  gap: 10px;
  padding: 2px 0;
  border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.04);
}
.sc-log-ts {
  flex: 0 0 auto;
  opacity: 0.48;
  font-variant-numeric: tabular-nums;
}
.sc-log-lvl {
  flex: 0 0 56px;
  text-align: center;
  font-size: 10.5px;
  font-weight: 700;
  border-radius: 4px;
  padding: 0 4px;
}
.sc-log-lvl.lvl-info { color: #60a5fa; background: rgba(59, 130, 246, 0.14); }
.sc-log-lvl.lvl-success { color: #34d399; background: rgba(16, 185, 129, 0.16); }
.sc-log-lvl.lvl-warn { color: #fbbf24; background: rgba(245, 158, 11, 0.16); }
.sc-log-lvl.lvl-error { color: #f87171; background: rgba(239, 68, 68, 0.16); }
.sc-log-msg {
  word-break: break-word;
  opacity: 0.92;
}

/* 骨架与空态 */
.sc-skel-poster {
  aspect-ratio: 2 / 3;
  border-radius: 11px;
  background: rgba(var(--v-theme-on-surface), 0.08);
  margin-bottom: 8px;
}
.sc-skel-line {
  height: 12px;
  border-radius: 4px;
  background: rgba(var(--v-theme-on-surface), 0.07);
  margin-bottom: 6px;
}
.sc-skel-line.w80 { width: 80%; }
.sc-skel-line.w50 { width: 50%; }

.sc-empty {
  padding: 56px 20px;
  text-align: center;
  border-radius: 14px;
  background: rgba(var(--v-theme-on-surface), 0.03);
}
.sc-empty-ico {
  opacity: 0.35;
  margin-bottom: 10px;
}
.sc-empty-title {
  font-size: 15px;
  font-weight: 600;
  margin-bottom: 6px;
}
.sc-empty-sub {
  font-size: 12.5px;
  opacity: 0.6;
}

/* 分页栏 */
.sc-pager {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 24px;
  padding-top: 14px;
  border-top: 1px solid rgba(var(--v-theme-on-surface), 0.08);
}
.sc-pager-info {
  font-size: 12.5px;
  opacity: 0.65;
  font-variant-numeric: tabular-nums;
}
.sc-pager-pages {
  display: flex;
  align-items: center;
  gap: 4px;
}
.sc-pg-btn,
.sc-pg-num {
  height: 28px;
  padding: 0 10px;
  border-radius: 7px;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.1);
  background: rgba(var(--v-theme-on-surface), 0.05);
  color: rgb(var(--v-theme-on-surface));
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.14s;
}
.sc-pg-num {
  min-width: 28px;
  padding: 0 6px;
}
.sc-pg-num.active {
  background: rgb(var(--v-theme-primary));
  border-color: rgb(var(--v-theme-primary));
  color: #fff;
  font-weight: 700;
}
.sc-pg-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}
.sc-pg-dots {
  padding: 0 4px;
  opacity: 0.45;
  font-size: 12px;
}

/* 详情弹窗 */
.sc-modal-mask {
  position: fixed;
  inset: 0;
  z-index: 2600;
  background: rgba(0, 0, 0, 0.62);
  backdrop-filter: blur(8px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 18px;
}
.sc-modal {
  position: relative;
  width: 100%;
  max-width: 660px;
  max-height: 86vh;
  overflow-y: auto;
  border-radius: 16px;
  background: rgb(var(--v-theme-surface));
  border: 1px solid rgba(var(--v-theme-on-surface), 0.12);
  box-shadow: 0 24px 60px rgba(0, 0, 0, 0.45);
}
.sc-modal-close {
  position: absolute;
  top: 12px;
  right: 12px;
  width: 30px;
  height: 30px;
  border-radius: 50%;
  border: none;
  background: rgba(var(--v-theme-on-surface), 0.08);
  color: rgb(var(--v-theme-on-surface));
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}
.sc-modal-body {
  display: flex;
  gap: 20px;
  padding: 22px;
  flex-wrap: wrap;
}
.sc-modal-poster-col {
  flex: 0 0 170px;
}
.sc-modal-poster {
  width: 170px;
  aspect-ratio: 2 / 3;
  border-radius: 10px;
  object-fit: cover;
  box-shadow: 0 6px 20px rgba(0, 0, 0, 0.35);
}
.sc-modal-info {
  flex: 1;
  min-width: 240px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.sc-modal-badges {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.sc-inline-badge {
  font-size: 11px;
  font-weight: 600;
  padding: 3px 8px;
  border-radius: 6px;
}
.sc-inline-badge.tone-hot { background: rgba(239, 68, 68, 0.2); color: #f87171; }
.sc-inline-badge.tone-soon { background: rgba(16, 185, 129, 0.2); color: #34d399; }
.sc-inline-badge.tone-future { background: rgba(59, 130, 246, 0.2); color: #60a5fa; }
.sc-inline-badge.tone-past { background: rgba(245, 158, 11, 0.2); color: #fbbf24; }
.sc-inline-badge.tone-tbd { background: rgba(168, 85, 247, 0.2); color: #c084fc; }
.sc-inline-badge.tone-neutral { background: rgba(var(--v-theme-on-surface), 0.08); opacity: 0.8; }
.sc-inline-badge.tone-gold { background: rgba(245, 158, 11, 0.16); color: #fbbf24; }

.sc-modal-title {
  margin: 0;
  font-size: 19px;
  font-weight: 700;
  line-height: 1.3;
}
.sc-modal-orig {
  font-size: 12.5px;
  opacity: 0.55;
  margin-top: -6px;
}
.sc-modal-facts {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 5px 12px;
  font-size: 12.5px;
}
.sc-modal-facts > div {
  display: contents;
}
.sc-fact-k {
  opacity: 0.52;
}
.sc-tmdb-link {
  color: rgb(var(--v-theme-primary));
  text-decoration: none;
  font-weight: 600;
}
.sc-tmdb-link:hover {
  text-decoration: underline;
}
.sc-modal-overview {
  margin: 4px 0 0;
  font-size: 12.5px;
  line-height: 1.6;
  opacity: 0.78;
  max-height: 120px;
  overflow-y: auto;
}
.sc-modal-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: auto;
  padding-top: 8px;
}

/* 轻提示 Toast */
.sc-toast {
  position: fixed;
  bottom: 24px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 2700;
  padding: 9px 18px;
  border-radius: 999px;
  font-size: 13px;
  font-weight: 600;
  color: #fff;
  background: rgba(15, 23, 42, 0.92);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.35);
}
.sc-toast.toast-success { background: rgba(16, 185, 129, 0.94); }
.sc-toast.toast-error { background: rgba(239, 68, 68, 0.94); }
.sc-fade-enter-active, .sc-fade-leave-active { transition: opacity 0.2s ease; }
.sc-fade-enter-from, .sc-fade-leave-to { opacity: 0; }
</style>
