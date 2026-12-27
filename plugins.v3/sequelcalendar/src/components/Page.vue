<template>
  <div ref="rootEl" class="sc-root" :style="rootInlineStyle" @click="closePopoverOutside">
    <!-- 第 1 行：极简 50px 顶栏（按住空白处/标题区可自由拖动窗口，双击可最大化/还原） -->
    <header
      class="sc-header"
      :class="{ dragging: isDragging }"
      @mousedown="onHeaderMouseDown"
      @dblclick="onHeaderDblClick"
    >
      <div class="sc-brand">
        <span class="sc-title">续集日历</span>
        <button
          type="button"
          class="sc-ver"
          title="显示或隐藏本地性能数据"
          :aria-pressed="showStats"
          @click="showStats = !showStats"
        >
          v{{ version }}
        </button>
        <span class="sc-status-pill" :title="brandTooltip">
          <span class="sc-status-dot" :class="{ busy: progress.running }" />
          <span v-if="lastSummary && lastSummary.finished_at">{{ shortTime(lastSummary.finished_at) }}</span>
          <span v-else>就绪</span>
          <span v-if="graphCoverage && !graphCoverage.complete && graphCoverage.total > 0" class="sc-cov-tag">
            · 衍生 {{ graphCoverage.percent }}%
          </span>
        </span>
      </div>

      <!-- 中央核心 4 Tab 胶囊 -->
      <nav class="sc-seg" role="tablist">
        <button
          v-for="t in coreTabs"
          :key="t.key"
          type="button"
          class="sc-seg-btn"
          :class="{ active: activeTab === t.key }"
          @click="switchTab(t.key)"
        >
          <span>{{ t.label }}</span>
          <span class="sc-seg-num">{{ t.count }}</span>
        </button>
      </nav>

      <!-- 右侧：唯一高亮紫色「扫描」按钮 + 4 个极简图标 -->
      <div class="sc-actions">
        <button
          v-if="!progress.running"
          type="button"
          class="sc-btn sc-btn-primary"
          :disabled="startingScan"
          @click="startScan(false)"
        >
          <v-icon icon="mdi-radar" size="15" />
          <span>{{ startingScan ? '启动中' : '扫描' }}</span>
        </button>
        <button v-else type="button" class="sc-btn sc-btn-danger" @click="stopScan">
          <v-icon icon="mdi-stop-circle-outline" size="15" />
          <span>停止</span>
        </button>

        <button
          type="button"
          class="sc-icon-btn"
          :class="{ active: activeTab === 'ignored' }"
          title="已忽略列表"
          @click="switchTab(activeTab === 'ignored' ? 'upcoming' : 'ignored')"
        >
          <v-icon icon="mdi-eye-off-outline" size="17" />
          <span v-if="tabCounts.ignored > 0" class="sc-ico-badge">{{ tabCounts.ignored }}</span>
        </button>

        <button
          type="button"
          class="sc-icon-btn"
          :class="{ active: activeTab === 'logs' }"
          title="实时运行日志"
          @click="switchTab(activeTab === 'logs' ? 'upcoming' : 'logs')"
        >
          <v-icon icon="mdi-console-line" size="17" />
          <span v-if="progress.running" class="sc-ico-live" />
        </button>

        <button type="button" class="sc-icon-btn" title="插件设置" @click="emit('switch')">
          <v-icon icon="mdi-cog-outline" size="17" />
        </button>
        <button
          type="button"
          class="sc-icon-btn"
          :title="isMaximized ? '还原窗口大小' : '最大化窗口'"
          @click="toggleMaximize"
        >
          <v-icon :icon="isMaximized ? 'mdi-window-restore' : 'mdi-window-maximize'" size="16" />
        </button>
        <button type="button" class="sc-icon-btn" title="关闭" @click="emit('close')">
          <v-icon icon="mdi-close" size="17" />
        </button>
      </div>
    </header>

    <!-- 后台扫描极细进度条（仅扫描时出现） -->
    <div v-if="progress.running" class="sc-progress-strip">
      <div class="sc-progress-meta">
        <span class="sc-live-dot" />
        <span class="sc-progress-stage">{{ progress.stage || '正在扫描 Emby 与 TMDB…' }}</span>
        <span class="sc-progress-pct">{{ progressPercent }}% ({{ progress.done || 0 }}/{{ progress.total || 1 }})</span>
        <button type="button" class="sc-link-btn" @click="switchTab('logs')">查看日志 →</button>
      </div>
      <div class="sc-progress-track">
        <div class="sc-progress-fill" :style="{ width: progressPercent + '%' }" />
      </div>
    </div>

    <!-- 主体：实时运行日志视图 -->
    <section v-if="activeTab === 'logs'" class="sc-logs-wrap">
      <div class="sc-logs-bar">
        <div class="sc-logs-title">
          <span class="sc-live-dot" :class="{ idle: !progress.running }" />
          <span>运行日志</span>
          <span class="sc-muted">（共 {{ logs.length }} 条，扫描中自动刷新）</span>
        </div>
        <div class="sc-logs-ops">
          <button type="button" class="sc-btn sc-btn-ghost" :disabled="loadingLogs" @click="fetchLogs">
            <v-icon icon="mdi-refresh" size="14" />
            <span>刷新</span>
          </button>
          <button type="button" class="sc-btn sc-btn-ghost" @click="clearLogs">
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
        <div class="sc-empty-sub">点击右上角「扫描」后，Emby 读取、TMDB 进度与手动订阅都会实时记录在此。</div>
      </div>
    </section>

    <!-- 主体：Apple TV+ 级影视日历海报墙 -->
    <section v-else class="sc-calendar-body">
      <!-- 第 2 行：44px 聚合极简过滤条 -->
      <div class="sc-toolbar">
        <!-- 左：7 栏目轻胶囊 -->
        <div class="sc-lib-scroll">
          <button
            type="button"
            class="sc-lib-pill"
            :class="{ active: filterLibrary === 'all' }"
            @click="setLibrary('all')"
          >
            <span>全部</span>
            <sup class="sc-sup">{{ allLibraryCount }}</sup>
          </button>
          <button
            v-for="lib in libraryList"
            :key="lib"
            type="button"
            class="sc-lib-pill"
            :class="{ active: filterLibrary === lib, zero: (libraryCounts[lib] || 0) === 0 && filterLibrary !== lib }"
            @click="setLibrary(lib)"
          >
            <span>{{ lib }}</span>
            <sup class="sc-sup">{{ libraryCounts[lib] || 0 }}</sup>
          </button>
        </div>

        <!-- 中/右：上下文子切换 + 展开搜索 + 无框排序 + 漏斗筛选浮层 -->
        <div class="sc-toolbar-right">
          <!-- 上下文子切换：新片定档 -> 即将定档 / 近期补漏 / 全部 -->
          <div v-if="activeTab === 'premiere'" class="sc-sub-seg">
            <button
              v-for="sp in premiereScopeTabs"
              :key="sp.key"
              type="button"
              class="sc-sub-btn"
              :class="{ active: premiereScope === sp.key }"
              @click="setPremiereScope(sp.key)"
            >
              <span>{{ sp.label }}</span>
              <span class="sc-sub-cnt">{{ sp.count }}</span>
            </button>
          </div>

          <!-- 上下文子切换：即将上线 / 已上映 -> 全部 / 续集 / 衍生 -->
          <div v-else-if="activeTab === 'upcoming' || activeTab === 'released'" class="sc-sub-seg">
            <button
              v-for="rel in relationTabs"
              :key="rel.key"
              type="button"
              class="sc-sub-btn"
              :class="{ active: filterRelation === rel.key }"
              @click="setRelation(rel.key)"
            >
              {{ rel.label }}
            </button>
          </div>

          <!-- 激活中的评分/类型清除徽标 -->
          <button
            v-if="activeFilterChipText"
            type="button"
            class="sc-active-chip"
            title="点击清除高级筛选"
            @click="clearAdvancedFilters"
          >
            <span>{{ activeFilterChipText }}</span>
            <v-icon icon="mdi-close" size="12" />
          </button>

          <!-- 可展开式极简搜索框 -->
          <div class="sc-search" :class="{ expanded: searchFocused || searchQuery }">
            <v-icon icon="mdi-magnify" size="15" class="sc-search-ico" />
            <input
              v-model="searchQuery"
              type="text"
              class="sc-search-input"
              placeholder="搜片名 / 系列…"
              @focus="searchFocused = true"
              @blur="searchFocused = false"
            />
            <button v-if="searchQuery" type="button" class="sc-search-clear" @click="searchQuery = ''">
              <v-icon icon="mdi-close" size="13" />
            </button>
          </div>

          <!-- 无边框文字排序 -->
          <select v-model="sortMode" class="sc-sort-select" title="排序方式">
            <option value="smart">智能排序</option>
            <option value="date_desc">上映最新</option>
            <option value="date_asc">上映最早</option>
            <option value="vote_desc">评分最高</option>
          </select>

          <!-- 筛选漏斗按钮 + 毛玻璃 Popover 浮层 -->
          <div class="sc-pop-anchor" @click.stop>
            <button
              type="button"
              class="sc-filter-btn"
              :class="{ active: showFilterPop || hasAdvancedFilter }"
              title="类型与评分人数筛选"
              @click="showFilterPop = !showFilterPop"
            >
              <v-icon icon="mdi-tune-variant" size="16" />
              <span v-if="hasAdvancedFilter" class="sc-filter-dot" />
            </button>

            <transition name="sc-fade">
              <div v-if="showFilterPop" class="sc-popover">
                <div class="sc-pop-head">
                  <span>精确筛选</span>
                  <button v-if="hasAdvancedFilter" type="button" class="sc-pop-reset" @click="clearAdvancedFilters">
                    重置
                  </button>
                </div>

                <div class="sc-pop-row">
                  <div class="sc-pop-label">媒体类型</div>
                  <div class="sc-pop-pills">
                    <button
                      v-for="mt in mediaTypeTabs"
                      :key="mt.key"
                      type="button"
                      class="sc-pop-pill"
                      :class="{ active: filterType === mt.key }"
                      @click="setMediaType(mt.key)"
                    >
                      {{ mt.label }} · {{ mt.count }}
                    </button>
                  </div>
                </div>

                <div class="sc-pop-row">
                  <div class="sc-pop-label">
                    <span>最低评分（仅筛已上映）</span>
                    <strong class="sc-pop-val">{{ minRating > 0 ? `★ ${minRating.toFixed(1)}+` : '不限' }}</strong>
                  </div>
                  <input v-model.number="minRating" type="range" min="0" max="9" step="0.5" class="sc-slider" />
                </div>

                <div class="sc-pop-row">
                  <div class="sc-pop-label">
                    <span>最低评分人数（剧集按全剧）</span>
                    <strong class="sc-pop-val">{{ minVotes > 0 ? `≥ ${minVotes}` : '不限' }}</strong>
                  </div>
                  <input v-model.number="minVotes" type="number" min="0" max="50000" step="5" class="sc-pop-num" />
                </div>

                <div class="sc-pop-foot">
                  <button
                    type="button"
                    class="sc-btn sc-btn-ghost sc-pop-sync"
                    :disabled="syncingSubs"
                    @click="syncSubscribes"
                  >
                    <v-icon icon="mdi-sync" size="14" :class="{ 'sc-spin': syncingSubs }" />
                    <span>立即对齐 MP 订阅状态</span>
                  </button>
                </div>
              </div>
            </transition>
          </div>
        </div>
      </div>

      <!-- 海报墙滚动区（全量虚拟滚动，零分页尾巴） -->
      <div ref="results" class="sc-results">
        <!-- 屏蔽系列提示条（仅已忽略 Tab 出现） -->
        <div v-if="activeTab === 'ignored' && mutedList.length" class="sc-muted-bar">
          <span class="sc-muted-label">已屏蔽系列/宇宙：</span>
          <button
            v-for="[key, name] in mutedList"
            :key="key"
            type="button"
            class="sc-muted-chip"
            :disabled="!!busyKey"
            @click="restoreFamily(key, name)"
          >
            <span>{{ name }}</span>
            <v-icon icon="mdi-restore" size="13" />
          </button>
        </div>

        <!-- 骨架屏 -->
        <div v-if="loading && !rows.length" class="sc-skel-grid">
          <div v-for="n in 12" :key="n" class="sc-skel-card">
            <div class="sc-skel-poster" />
            <div class="sc-skel-line w80" />
            <div class="sc-skel-line w50" />
          </div>
        </div>

        <!-- 空态 -->
        <div v-else-if="!displayItems.length" class="sc-empty">
          <v-icon icon="mdi-movie-open-outline" size="38" class="sc-empty-ico" />
          <div class="sc-empty-title">
            {{
              progress.running
                ? '正在建立 Emby 续集与新片索引…'
                : failed && !rows.length
                  ? '日历读取失败'
                  : '当前筛选下没有匹配的影视条目'
            }}
          </div>
          <div class="sc-empty-sub">
            {{
              progress.running
                ? '稍候片刻会自动刷新，也可点击右上角终端图标查看实时日志。'
                : '可以切换上方栏目或筛选条件，或点击右上角「扫描」更新最新排期。'
            }}
          </div>
          <button v-if="hasAnyFilter" type="button" class="sc-btn sc-btn-ghost sc-mt12" @click="resetAllFilters">
            重置全部筛选
          </button>
        </div>

        <!-- 虚拟滚动海报墙 -->
        <template v-else>
          <PosterWall
            :groups="groupedItems"
            :busy-key="busyKey"
            :day="today"
            @detail="openDetail"
            @subscribe="subscribeOne"
            @ignore="toggleIgnore"
          />

          <!-- 本地候补池按需展开按钮（点忽略绝不自动顶位，滑到底部按需拉出） -->
          <div v-if="benchRemaining > 0" class="sc-bench-bar">
            <button type="button" class="sc-bench-btn" @click="loadMoreBench">
              <v-icon icon="mdi-plus-circle-outline" size="16" />
              <span>加载更多候补（当前候补池还有 {{ benchRemaining }} 部）</span>
            </button>
          </div>
        </template>
      </div>
    </section>

    <!-- 详情毛玻璃弹窗 -->
    <div v-if="detailItem" class="sc-modal-mask" @click.self="detailItem = null">
      <div class="sc-modal">
        <button type="button" class="sc-modal-close" @click="detailItem = null">
          <v-icon icon="mdi-close" size="18" />
        </button>
        <div class="sc-modal-body">
          <div class="sc-modal-poster-col">
            <img v-if="detailItem.poster_url" :src="detailItem.poster_url" :alt="detailItem.title" class="sc-modal-poster" />
            <div v-else class="sc-modal-poster sc-poster-fallback">
              <v-icon icon="mdi-filmstrip" size="36" />
            </div>
          </div>

          <div class="sc-modal-info">
            <div class="sc-modal-badges">
              <span class="sc-inline-badge" :class="'tone-' + badgeInfo(detailItem, today).tone">
                {{ badgeInfo(detailItem, today).text }}
              </span>
              <span v-if="detailItem.digital_date && detailItem.digital_date <= todayIso" class="sc-inline-badge tone-digital">
                数字版 {{ detailItem.digital_date }}
              </span>
              <span class="sc-inline-badge tone-neutral">
                {{ detailItem.relation_label || (detailItem.media_type === 'tv' ? '剧集新季' : '电影续集') }}
              </span>
              <span v-if="detailItem.source_library" class="sc-inline-badge tone-neutral">
                {{ detailItem.source_library }}
              </span>
              <span v-if="detailItem.vote_average > 0" class="sc-inline-badge tone-gold">
                ★ {{ Number(detailItem.vote_average).toFixed(1) }}
                <template v-if="detailItem.vote_count > 0"> ({{ detailItem.vote_count }}人)</template>
              </span>
            </div>

            <h3 class="sc-modal-title">{{ displayTitle(detailItem) }}</h3>
            <div v-if="detailItem.original_title && detailItem.original_title !== detailItem.title" class="sc-modal-orig">
              {{ detailItem.original_title }}
            </div>

            <div class="sc-modal-facts">
              <div><span class="sc-fact-k">上线日期</span><span>{{ detailItem.release_date || '待定档' }}</span></div>
              <div v-if="detailItem.digital_date">
                <span class="sc-fact-k">数字/蓝光</span><span>{{ detailItem.digital_date }}</span>
              </div>
              <div v-if="detailItem.media_type === 'tv' && detailItem.episode_count > 0">
                <span class="sc-fact-k">季集数</span><span>共 {{ detailItem.episode_count }} 集</span>
              </div>
              <div v-if="detailItem.collection_name">
                <span class="sc-fact-k">所属系列</span><span>{{ detailItem.collection_name }}</span>
              </div>
              <div><span class="sc-fact-k">关联来源</span><span>{{ detailItem.source_titles || '-' }}</span></div>
              <div>
                <span class="sc-fact-k">TMDB</span>
                <a :href="tmdbUrl(detailItem)" target="_blank" rel="noopener noreferrer" class="sc-tmdb-link">
                  #{{ detailItem.tmdb_id }} 前往查看 ↗
                </a>
              </div>
            </div>

            <p v-if="detailItem.overview" class="sc-modal-overview">{{ detailItem.overview }}</p>

            <div class="sc-modal-actions">
              <button
                v-if="!detailItem.is_subscribed && !detailItem.is_ignored && !detailItem.family_muted"
                type="button"
                class="sc-btn sc-btn-primary sc-btn-lg"
                :disabled="busyKey === detailItem.item_key"
                @click="subscribeOne(detailItem)"
              >
                <v-icon icon="mdi-heart-plus-outline" size="16" />
                <span>{{ busyKey === detailItem.item_key ? '正在加入订阅…' : '加入 MoviePilot 订阅' }}</span>
              </button>
              <div v-else-if="detailItem.is_subscribed" class="sc-modal-done">
                <v-icon icon="mdi-check-circle" size="16" />
                <span>已在 MoviePilot 订阅列表</span>
              </div>

              <button
                v-if="!detailItem.is_ignored"
                type="button"
                class="sc-btn sc-btn-ghost sc-btn-lg"
                :disabled="busyKey === detailItem.item_key"
                @click="toggleIgnore(detailItem, true)"
              >
                <v-icon icon="mdi-eye-off-outline" size="15" />
                <span>忽略这部</span>
              </button>
              <button
                v-else
                type="button"
                class="sc-btn sc-btn-ghost sc-btn-lg"
                :disabled="busyKey === detailItem.item_key"
                @click="toggleIgnore(detailItem, false)"
              >
                <v-icon icon="mdi-restore" size="15" />
                <span>恢复显示</span>
              </button>

              <button
                v-if="detailItem.family_key"
                type="button"
                class="sc-btn sc-btn-ghost sc-btn-lg"
                :disabled="!!busyKey"
                @click="toggleFamily(detailItem, !detailItem.family_muted)"
              >
                {{
                  detailItem.family_muted
                    ? `恢复《${detailItem.family_name || '系列'}》`
                    : `忽略《${detailItem.family_name || '系列'}》全部`
                }}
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

    <!-- 左侧、右侧、底边与右下角自由缩放窗口手柄 -->
    <template v-if="!isMaximized">
      <div class="sc-resize-w" title="拖动调整宽度" @mousedown.stop.prevent="onResizeMouseDown($event, 'w')" />
      <div class="sc-resize-e" title="拖动调整宽度" @mousedown.stop.prevent="onResizeMouseDown($event, 'e')" />
      <div class="sc-resize-s" title="拖动调整高度" @mousedown.stop.prevent="onResizeMouseDown($event, 's')" />
      <div class="sc-resize-handle" title="拖动自由缩放窗口大小" @mousedown.stop.prevent="onResizeMouseDown($event, 'se')" />
    </template>
  </div>
</template>

<script setup>
import { ref, shallowRef, computed, onMounted, onUnmounted, watch } from 'vue'
import PerfStats from './PerfStats.vue'
import PosterWall from './PosterWall.vue'
import { badgeInfo, displayTitle, posterUrl, selectItems, slicePremiereBench } from './calendar.js'

const props = defineProps({
  model: { type: Object, default: () => ({}) },
  api: { type: Object, default: () => ({}) },
})
const emit = defineEmits(['action', 'switch', 'close', 'layout'])

const DEFAULT_LIBRARIES = ['外语影片', '外语剧集', '日韩剧集', '华语电影', '华语剧集', '动画电影', '动画剧集']

const rootEl = ref(null)
const results = ref(null)
const showStats = ref(false)
const showFilterPop = ref(false)
const searchFocused = ref(false)

const version = ref('1.4.4')
const isDragging = ref(false)
const isMaximized = ref(false)
const graphCoverage = ref(null)
const activeTab = ref('upcoming')
const premiereScope = ref('upcoming') // 新片定档默认看纯未来排期，一键切「近期补漏」
const filterRelation = ref('all')
const filterType = ref('all')
const filterLibrary = ref('all')
const searchQuery = ref('')
const sortMode = ref('smart')
const minRating = ref(0)
const minVotes = ref(0)

// 候补池按需展开状态（按栏目独立记录会话内已忽略数，绝不跨栏目误扣或自动顶位）
const benchExtra = ref(0)
const benchDismissed = ref({})

const loading = ref(true)
const loadingLogs = ref(false)
const startingScan = ref(false)
const syncingSubs = ref(false)
const busyKey = ref('')

const rows = shallowRef([])
const muted = ref({})
const options = ref({ future_days: 90, movie_past_days: 120, tv_past_days: 90, per_library: 20, show_undated: false })
const trackedLibraries = ref([...DEFAULT_LIBRARIES])
const progress = ref({ running: false, stage: '', done: 0, total: 1 })
const lastSummary = ref(null)
const logs = ref([])
const detailItem = ref(null)
const today = ref(new Date().setHours(0, 0, 0, 0))

const todayIso = computed(() => {
  const t = today.value
  return new Date(t - new Date(t).getTimezoneOffset() * 60000).toISOString().slice(0, 10)
})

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

function closePopoverOutside() {
  if (showFilterPop.value) showFilterPop.value = false
}

const brandTooltip = computed(() => {
  const parts = []
  if (lastSummary.value?.finished_at) {
    parts.push(`追踪 ${lastSummary.value.movies_scanned || 0} 电影 · ${lastSummary.value.series_scanned || 0} 剧集`)
    parts.push(`上次同步 ${lastSummary.value.finished_at}`)
  }
  if (graphCoverage.value && graphCoverage.value.total > 0) {
    parts.push(`衍生图谱索引 ${graphCoverage.value.cached}/${graphCoverage.value.total} (${graphCoverage.value.percent}%)`)
  }
  parts.push('纯手动点击订阅')
  return parts.join(' | ')
})

const filtered = computed(() => {
  const tab = activeTab.value === 'logs' ? 'upcoming' : activeTab.value
  return selectItems(rows.value, tab, filterType.value, filterLibrary.value, searchQuery.value, sortMode.value, {
    today: todayIso.value,
    future_days: options.value.future_days || 90,
    movie_past_days: options.value.movie_past_days || 120,
    tv_past_days: options.value.tv_past_days || 90,
    show_undated: Boolean(options.value.show_undated),
    relation: filterRelation.value,
    premiereScope: premiereScope.value,
    minRating: Number(minRating.value || 0),
    minVotes: Number(minVotes.value || 0),
  })
})

const tabCounts = computed(() => filtered.value.tabs)
const typeCounts = computed(() => filtered.value.types)
const libraryCounts = computed(() => filtered.value.libraries)
const premiereScopes = computed(() => filtered.value.premiereScopes)

// 对「新片定档」的近期补漏应用宽进严出本地候补池切片
const benchSliced = computed(() => {
  const list = filtered.value.list
  if (activeTab.value !== 'premiere' || premiereScope.value === 'upcoming') {
    return { visible: list, benchRemaining: 0 }
  }
  return slicePremiereBench(list, options.value.per_library || 20, benchExtra.value, benchDismissed.value)
})

const displayItems = computed(() => benchSliced.value.visible)
const benchRemaining = computed(() => benchSliced.value.benchRemaining)

const coreTabs = computed(() => [
  { key: 'upcoming', label: '即将上线', count: tabCounts.value.upcoming ?? 0 },
  { key: 'released', label: '已上映', count: tabCounts.value.released ?? 0 },
  { key: 'premiere', label: '新片定档', count: tabCounts.value.premiere ?? 0 },
  { key: 'subscribed', label: '已订阅', count: tabCounts.value.subscribed ?? 0 },
])

const premiereScopeTabs = computed(() => [
  { key: 'upcoming', label: '即将定档', count: premiereScopes.value.upcoming ?? 0 },
  { key: 'recent', label: '近期补漏', count: premiereScopes.value.recent ?? 0 },
  { key: 'all', label: '全部', count: premiereScopes.value.all ?? 0 },
])

const relationTabs = [
  { key: 'all', label: '全部' },
  { key: 'sequel', label: '续集' },
  { key: 'related', label: '衍生' },
]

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
  for (const v of Object.values(libraryCounts.value || {})) sum += Number(v || 0)
  return sum
})

const mutedList = computed(() => Object.entries(muted.value || {}))

const hasAdvancedFilter = computed(
  () => filterType.value !== 'all' || Number(minRating.value || 0) > 0 || Number(minVotes.value || 0) > 0
)

const activeFilterChipText = computed(() => {
  const parts = []
  if (filterType.value === 'movie') parts.push('仅电影')
  if (filterType.value === 'tv') parts.push('仅剧集')
  if (Number(minRating.value || 0) > 0) parts.push(`★${Number(minRating.value).toFixed(1)}+`)
  if (Number(minVotes.value || 0) > 0) parts.push(`${minVotes.value}人+`)
  return parts.join(' · ')
})

const hasAnyFilter = computed(
  () => hasAdvancedFilter.value || filterLibrary.value !== 'all' || Boolean(searchQuery.value.trim()) || filterRelation.value !== 'all'
)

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

const CN_MONTHS = ['', '一月', '二月', '三月', '四月', '五月', '六月', '七月', '八月', '九月', '十月', '十一月', '十二月']

const groupedItems = computed(() => {
  const list = displayItems.value || []
  if (!list.length) return []

  // 非智能排序或非排期类 Tab：干净单组展示
  if (sortMode.value !== 'smart' || (activeTab.value !== 'upcoming' && activeTab.value !== 'premiere')) {
    const titleMap = {
      upcoming: '即将上线',
      released: '已上映 · 待补齐',
      premiere: premiereScope.value === 'recent' ? '近期补漏 · 高口碑未入库' : '新片定档',
      subscribed: '已加入 MoviePilot 订阅',
      ignored: '已忽略列表',
    }
    const toneMap = { upcoming: 'soon', released: 'past', premiere: 'soon', subscribed: 'soon', ignored: 'neutral' }
    return [
      {
        key: `${activeTab.value}-${sortMode.value}-${premiereScope.value}`,
        monthNum: '',
        title: titleMap[activeTab.value] || '全部',
        tone: toneMap[activeTab.value] || 'neutral',
        countText: `${list.length} 部`,
        items: list,
      },
    ]
  }

  // 新片定档 -> 近期补漏：按上映日期倒序直出清晰排期段
  if (activeTab.value === 'premiere' && premiereScope.value === 'recent') {
    const mDays = options.value.movie_past_days || 120
    const tDays = options.value.tv_past_days || 90
    const totalRecent = list.length + benchRemaining.value
    const cntText = benchRemaining.value > 0 ? `已展 ${list.length} / ${totalRecent} 部` : `${list.length} 部`
    return [
      {
        key: 'premiere-recent',
        monthNum: '',
        title: `近期补漏 · 电影近 ${mDays} 天 / 剧集近 ${tDays} 天高关注未入库`,
        tone: 'past',
        countText: cntText,
        items: list,
      },
    ]
  }

  // 杂志级月份排期分组（未来按 MM 大数字月份，已播/待定档清晰分栏）
  const groups = []
  const byKey = new Map()
  const pushTo = (key, monthNum, title, tone, item) => {
    if (!byKey.has(key)) {
      const g = { key, monthNum, title, tone, items: [], countText: '' }
      byKey.set(key, g)
      groups.push(g)
    }
    byKey.get(key).items.push(item)
  }

  for (const it of list) {
    if (it.bucket === 'upcoming' && it.release_date && it.release_date.length >= 7) {
      const ym = it.release_date.slice(0, 7)
      const [y, m] = ym.split('-')
      const mi = parseInt(m, 10)
      const suffix = activeTab.value === 'premiere' ? '新片定档' : '即将上线'
      pushTo(`up-${ym}`, m, `${y} · ${CN_MONTHS[mi] || m + '月'}${suffix}`, 'soon', it)
    } else if (it.bucket === 'released') {
      const lbl = activeTab.value === 'premiere' ? '近期补漏 · 已上映未入库' : '已上映 / 已开播 · 待补齐'
      pushTo('released', '', lbl, 'past', it)
    } else {
      pushTo('tbd', '', '已立项 / 续订 · 待定档', 'tbd', it)
    }
  }
  for (const g of groups) {
    if (activeTab.value === 'premiere' && g.key === 'released' && benchRemaining.value > 0) {
      g.countText = `已展 ${g.items.length} / ${g.items.length + benchRemaining.value} 部`
    } else {
      g.countText = `${g.items.length} 部`
    }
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
      options.value = d.options || options.value
      rows.value = d.items.map(i => ({ ...i, family_muted: Boolean(muted.value[i.family_key]) }))
      revision = d.revision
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
    if (disposed || id !== logSeq || activeTab.value !== 'logs') return
    if (res && res.success && res.data) {
      logs.value = res.data.logs || []
      if (res.data.progress) updateProgress(res.data)
    }
  } catch {}
  finally {
    if (!disposed && id === logSeq) loadingLogs.value = false
  }
}

async function poll() {
  if (disposed || document.hidden || polling) return
  polling = true
  try {
    const wasRunning = progress.value.running
    const res = await props.api.get('plugin/SequelCalendar/progress')
    if (disposed || !res?.success || !res.data) return
    updateProgress(res.data)
    if (res.data.revision !== revision) await refresh()
    if (activeTab.value === 'logs') await fetchLogs()
    if (wasRunning && !progress.value.running) {
      benchDismissed.value = {}
      showToast('Emby 续集与新片扫描已完成', 'success')
    }
  } catch {}
  finally {
    polling = false
    if (!disposed) {
      const soon = pendingPoll
      pendingPoll = false
      schedule(soon ? 0 : undefined)
    }
  }
}

function resetScroll() {
  if (results.value) results.value.scrollTop = 0
}

function switchTab(k) {
  activeTab.value = k
  showFilterPop.value = false
  resetScroll()
  if (k === 'logs') fetchLogs()
}

function setPremiereScope(k) {
  premiereScope.value = k
  benchExtra.value = 0
  benchDismissed.value = {}
  resetScroll()
}

function setRelation(k) {
  filterRelation.value = k
  resetScroll()
}

function isMovieLibName(name) {
  return /电影|影片/.test(String(name || ''))
}
function isTvLibName(name) {
  return /剧集|电视剧|番剧/.test(String(name || ''))
}

function setMediaType(k) {
  filterType.value = k
  if (filterLibrary.value !== 'all') {
    if (k === 'movie' && isTvLibName(filterLibrary.value)) filterLibrary.value = 'all'
    if (k === 'tv' && isMovieLibName(filterLibrary.value)) filterLibrary.value = 'all'
  }
  resetScroll()
}

function setLibrary(lib) {
  filterLibrary.value = lib
  if (lib !== 'all') {
    if (isTvLibName(lib) && filterType.value === 'movie') filterType.value = 'all'
    if (isMovieLibName(lib) && filterType.value === 'tv') filterType.value = 'all'
  }
  benchExtra.value = 0
  benchDismissed.value = {}
  resetScroll()
}

function clearAdvancedFilters() {
  filterType.value = 'all'
  minRating.value = 0
  minVotes.value = 0
  showFilterPop.value = false
  resetScroll()
}

function resetAllFilters() {
  filterType.value = 'all'
  filterLibrary.value = 'all'
  filterRelation.value = 'all'
  searchQuery.value = ''
  sortMode.value = 'smart'
  minRating.value = 0
  minVotes.value = 0
  benchExtra.value = 0
  benchDismissed.value = {}
  resetScroll()
}

function loadMoreBench() {
  benchExtra.value += 20
}

async function openDetail(item) {
  const id = ++detailSeq
  detailItem.value = { ...item, poster_url: posterUrl(item), overview: '' }
  try {
    const res = await props.api.get(`plugin/SequelCalendar/detail?key=${encodeURIComponent(item.item_key)}`)
    if (disposed || id !== detailSeq || detailItem.value?.item_key !== item.item_key) return
    if (res?.success && res.data) {
      detailItem.value = { ...detailItem.value, ...res.data, poster_url: posterUrl(res.data) }
    }
  } catch {}
}

function patchRow(key, fields) {
  rows.value = rows.value.map(i => (i.item_key === key ? { ...i, ...fields } : i))
  if (detailItem.value?.item_key === key) detailItem.value = { ...detailItem.value, ...fields }
}

async function subscribeOne(item) {
  if (!item || busyKey.value) return
  busyKey.value = item.item_key
  try {
    const res = await props.api.post('plugin/SequelCalendar/subscribe', { key: item.item_key })
    if (res && res.success) {
      patchRow(item.item_key, { is_subscribed: 1, subscribe_id: res.subscribe_id || item.subscribe_id })
      showToast(res.message || `已将《${item.title}》加入订阅`, 'success')
      refresh()
    } else {
      showToast((res && res.message) || '添加订阅失败', 'error')
    }
  } catch (err) {
    showToast(`订阅请求异常：${err.message || err}`, 'error')
  } finally {
    busyKey.value = ''
  }
}

async function toggleIgnore(item, ignored) {
  if (!item || busyKey.value) return
  busyKey.value = item.item_key
  try {
    if (!ignored && !item.is_ignored && item.family_muted) {
      await toggleFamily(item, false)
      return
    }
    const res = await props.api.post('plugin/SequelCalendar/ignore', { key: item.item_key, ignored })
    if (res && res.success) {
      // 近期补漏中点忽略时，按栏目独立记录本会话清理数，绝不跨栏目误扣或顶出新卡
      if (ignored && item.origin === 'premiere' && item.bucket === 'released') {
        const libKey = item.source_library || '_all'
        benchDismissed.value = {
          ...benchDismissed.value,
          [libKey]: (benchDismissed.value[libKey] || 0) + 1,
        }
      }
      patchRow(item.item_key, { is_ignored: ignored ? 1 : 0 })
      showToast(res.message || (ignored ? '已忽略' : '已恢复'), 'info')
      if (detailItem.value?.item_key === item.item_key) detailItem.value = null
      refresh()
    } else {
      showToast((res && res.message) || '操作失败', 'error')
    }
  } finally {
    busyKey.value = ''
  }
}

async function toggleFamily(item, ignored) {
  if (!item?.family_key) return
  const alreadyLocked = busyKey.value === item.item_key || busyKey.value === item.family_key
  if (busyKey.value && !alreadyLocked) return
  const prevBusy = busyKey.value
  if (!alreadyLocked) busyKey.value = item.family_key
  try {
    const payload = ignored ? { key: item.item_key, ignored: true } : { family_key: item.family_key, ignored: false }
    const res = await props.api.post('plugin/SequelCalendar/ignore/family', payload)
    if (res?.success) {
      const next = { ...muted.value }
      if (ignored) next[item.family_key] = item.family_name || item.title
      else delete next[item.family_key]
      muted.value = next
      rows.value = rows.value.map(i => (i.family_key === item.family_key ? { ...i, family_muted: ignored } : i))
      if (detailItem.value?.family_key === item.family_key) detailItem.value = null
      showToast(res.message || (ignored ? '已忽略整个系列/宇宙' : '已恢复系列/宇宙'), 'info')
      refresh()
    } else {
      showToast((res && res.message) || '操作失败', 'error')
    }
  } finally {
    if (!alreadyLocked) busyKey.value = prevBusy
  }
}

async function restoreFamily(familyKey, name) {
  if (busyKey.value) return
  busyKey.value = familyKey
  try {
    await toggleFamily({ family_key: familyKey, family_name: name }, false)
  } finally {
    busyKey.value = ''
  }
}

async function startScan(force = false) {
  startingScan.value = true
  try {
    const res = await props.api.post('plugin/SequelCalendar/scan', { force })
    if (res && res.success) {
      progress.value = { running: true, stage: '正在读取 Emby 媒体库…', done: 0, total: 1 }
      showToast(res.message || '已启动后台扫描', 'info')
      schedule(1200)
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
    showToast((res && res.message) || '已同步订阅状态', 'success')
    showFilterPop.value = false
    await refresh()
  } finally {
    syncingSubs.value = false
  }
}

async function clearLogs() {
  await props.api.post('plugin/SequelCalendar/logs/clear', {})
  await fetchLogs()
  showToast('日志已清空', 'info')
}

watch(searchQuery, resetScroll)
watch(sortMode, resetScroll)

// ==================== 宿主弹窗无抖动布局、1:1 拖动与自由缩放 ====================
let hostDialog = null
let hostCardText = null
let hostOrigStyle = null
let cardTextOrigOverflow = ''
let bodyOrigSelect = ''
let bodyOrigCursor = ''
let customWidth = 0
let customHeight = 0
let pinnedRect = null // 一旦拖动/缩放即锚定为 fixed left/top，绝不使用 transform 避免与 VDialog 动画及 position:fixed 冲突
let preMaxState = null
let dragStart = null
let resizeStart = null
const rootHeightPx = ref(0)
const rootInlineStyle = computed(() => (rootHeightPx.value > 0 ? { height: `${rootHeightPx.value}px` } : undefined))

function defaultWidthPx() {
  return Math.max(760, Math.min(Math.round(window.innerWidth * 0.92), 1500, window.innerWidth - 40))
}

function defaultHeightPx() {
  return Math.max(480, Math.min(Math.round(window.innerHeight * 0.84), window.innerHeight - 64, 960))
}

function loadWinPrefs() {
  try {
    const raw = JSON.parse(localStorage.getItem('sc_win_size') || 'null')
    if (raw && Number(raw.w) >= 760 && Number(raw.h) >= 480) {
      customWidth = Math.max(760, Math.min(window.innerWidth - 40, Math.round(Number(raw.w))))
      customHeight = Math.max(480, Math.min(window.innerHeight - 64, Math.round(Number(raw.h))))
    }
  } catch {}
}

function saveWinPrefs() {
  if (!customWidth || !customHeight) return
  try {
    localStorage.setItem('sc_win_size', JSON.stringify({ w: Math.round(customWidth), h: Math.round(customHeight) }))
  } catch {}
}

// 同步初始化偏好并立刻通知宿主 VDialog 设置 maxWidth，首帧即落定尺寸，杜绝打开跳变
loadWinPrefs()
if (typeof window !== 'undefined' && window.innerWidth > 760) {
  if (customHeight) rootHeightPx.value = customHeight
  emit('layout', { maxWidth: `${customWidth || defaultWidthPx()}px` })
}

function clampPinnedRect(r) {
  const vw = window.innerWidth
  const vh = window.innerHeight
  const w = Math.max(760, Math.min(vw - 24, Math.round(r.w)))
  const h = Math.max(460, Math.min(vh - 28, Math.round(r.h)))
  const minLeft = -(w - 180)
  const maxLeft = vw - 180
  const left = Math.max(minLeft, Math.min(maxLeft, Math.round(r.left)))
  const top = Math.max(8, Math.min(vh - 60, Math.round(r.top)))
  return { left, top, w, h }
}

function applyHostGeometry() {
  if (!hostDialog || !rootEl.value) return
  if (isMaximized.value) {
    const w = Math.max(760, window.innerWidth - 24)
    const h = Math.max(480, window.innerHeight - 28)
    hostDialog.style.position = 'fixed'
    hostDialog.style.margin = '0px'
    hostDialog.style.left = '12px'
    hostDialog.style.top = '12px'
    hostDialog.style.width = `${w}px`
    hostDialog.style.maxWidth = `${w}px`
    hostDialog.style.maxHeight = `${window.innerHeight - 20}px`
    rootHeightPx.value = h
    emit('layout', { maxWidth: `${w}px` })
    return
  }

  if (pinnedRect) {
    pinnedRect = clampPinnedRect(pinnedRect)
    hostDialog.style.position = 'fixed'
    hostDialog.style.margin = '0px'
    hostDialog.style.left = `${pinnedRect.left}px`
    hostDialog.style.top = `${pinnedRect.top}px`
    hostDialog.style.width = `${pinnedRect.w}px`
    hostDialog.style.maxWidth = `${pinnedRect.w}px`
    hostDialog.style.maxHeight = `${Math.max(460, window.innerHeight - 16)}px`
    rootHeightPx.value = pinnedRect.h
    return
  }

  // 默认居中态：恢复居中定位，由宿主 @layout 统一管理 maxWidth，绝不与 VDialog 抢控制权
  const w = customWidth ? Math.min(window.innerWidth - 40, customWidth) : defaultWidthPx()
  const h = customHeight ? Math.min(window.innerHeight - 64, customHeight) : 0
  if (hostOrigStyle) {
    hostDialog.style.position = hostOrigStyle.position
    hostDialog.style.margin = hostOrigStyle.margin
    hostDialog.style.left = hostOrigStyle.left
    hostDialog.style.top = hostOrigStyle.top
    hostDialog.style.width = hostOrigStyle.width
    hostDialog.style.maxHeight = hostOrigStyle.maxHeight
  }
  hostDialog.style.maxWidth = `${w}px`
  rootHeightPx.value = h
  emit('layout', { maxWidth: `${w}px` })
}

function pinDialogToFixed() {
  if (!hostDialog || !rootEl.value) return false
  if (!pinnedRect) {
    const dlgRect = hostDialog.getBoundingClientRect()
    const rootRect = rootEl.value.getBoundingClientRect()
    pinnedRect = clampPinnedRect({
      left: dlgRect.left,
      top: dlgRect.top,
      w: dlgRect.width,
      h: rootRect.height,
    })
    applyHostGeometry()
  }
  return true
}

function lockBodyDrag(cursor) {
  bodyOrigSelect = document.body.style.userSelect
  bodyOrigCursor = document.body.style.cursor
  document.body.style.userSelect = 'none'
  document.body.style.cursor = cursor
}

function unlockBodyDrag() {
  document.body.style.userSelect = bodyOrigSelect
  document.body.style.cursor = bodyOrigCursor
}

function onHeaderMouseDown(e) {
  if (e.button !== 0 || isMaximized.value || window.innerWidth <= 760) return
  if (e.target.closest('button, input, select, a, nav')) return
  if (!pinDialogToFixed()) return
  e.preventDefault()
  isDragging.value = true
  dragStart = { mx: e.clientX, my: e.clientY, left: pinnedRect.left, top: pinnedRect.top }
  lockBodyDrag('grabbing')
  window.addEventListener('mousemove', onDragMove)
  window.addEventListener('mouseup', onDragEnd)
  window.addEventListener('blur', onDragEnd)
}

function onDragMove(e) {
  if (!dragStart || !pinnedRect) return
  pinnedRect = clampPinnedRect({
    ...pinnedRect,
    left: dragStart.left + (e.clientX - dragStart.mx),
    top: dragStart.top + (e.clientY - dragStart.my),
  })
  applyHostGeometry()
}

function onDragEnd() {
  if (!dragStart && !isDragging.value) return
  isDragging.value = false
  dragStart = null
  unlockBodyDrag()
  window.removeEventListener('mousemove', onDragMove)
  window.removeEventListener('mouseup', onDragEnd)
  window.removeEventListener('blur', onDragEnd)
}

function onResizeMouseDown(e, dir = 'se') {
  if (e.button !== 0 || isMaximized.value || window.innerWidth <= 760) return
  if (!pinDialogToFixed()) return
  resizeStart = {
    dir,
    mx: e.clientX,
    my: e.clientY,
    left: pinnedRect.left,
    right: pinnedRect.left + pinnedRect.w,
    top: pinnedRect.top,
    w: pinnedRect.w,
    h: pinnedRect.h,
  }
  const curMap = { e: 'ew-resize', w: 'ew-resize', s: 'ns-resize', se: 'nwse-resize' }
  lockBodyDrag(curMap[dir] || 'nwse-resize')
  window.addEventListener('mousemove', onResizeMove)
  window.addEventListener('mouseup', onResizeEnd)
  window.addEventListener('blur', onResizeEnd)
}

function onResizeMove(e) {
  if (!resizeStart || !pinnedRect) return
  const dx = e.clientX - resizeStart.mx
  const dy = e.clientY - resizeStart.my
  let nextLeft = resizeStart.left
  let nextW = resizeStart.w
  let nextH = resizeStart.h

  if (resizeStart.dir.includes('e')) {
    const maxW = Math.max(760, window.innerWidth - resizeStart.left - 12)
    nextW = Math.max(760, Math.min(maxW, resizeStart.w + dx))
  } else if (resizeStart.dir.includes('w')) {
    const maxW = Math.max(760, resizeStart.right - 12)
    nextW = Math.max(760, Math.min(maxW, resizeStart.w - dx))
    nextLeft = resizeStart.right - nextW
  }
  if (resizeStart.dir.includes('s')) {
    const maxH = Math.max(460, window.innerHeight - resizeStart.top - 12)
    nextH = Math.max(460, Math.min(maxH, resizeStart.h + dy))
  }

  customWidth = Math.round(nextW)
  customHeight = Math.round(nextH)
  pinnedRect = { left: Math.round(nextLeft), top: resizeStart.top, w: customWidth, h: customHeight }
  applyHostGeometry()
}

function onResizeEnd() {
  if (!resizeStart) return
  resizeStart = null
  unlockBodyDrag()
  window.removeEventListener('mousemove', onResizeMove)
  window.removeEventListener('mouseup', onResizeEnd)
  window.removeEventListener('blur', onResizeEnd)
  if (pinnedRect) emit('layout', { maxWidth: `${pinnedRect.w}px` })
  saveWinPrefs()
}

function onHeaderDblClick(e) {
  if (e.target.closest('button, input, select, a, nav')) return
  toggleMaximize()
}

function toggleMaximize() {
  if (!isMaximized.value) {
    preMaxState = pinnedRect ? { ...pinnedRect } : null
    isMaximized.value = true
  } else {
    isMaximized.value = false
    pinnedRect = preMaxState ? clampPinnedRect(preMaxState) : null
  }
  applyHostGeometry()
}

function onViewportResize() {
  if (window.innerWidth <= 760) return
  applyHostGeometry()
}

function onKeyDown(e) {
  if (e.key !== 'Escape') return
  if (detailItem.value) {
    e.stopPropagation()
    e.preventDefault()
    detailItem.value = null
  } else if (showFilterPop.value) {
    e.stopPropagation()
    e.preventDefault()
    showFilterPop.value = false
  }
}

function onVisibility() {
  if (document.hidden) clearTimeout(pollTimer)
  else schedule(0)
}

onMounted(() => {
  hostDialog = rootEl.value?.closest('.v-overlay__content') || null
  hostCardText = rootEl.value?.closest('.v-card-text') || null
  if (hostDialog) {
    hostOrigStyle = {
      position: hostDialog.style.position,
      margin: hostDialog.style.margin,
      left: hostDialog.style.left,
      top: hostDialog.style.top,
      width: hostDialog.style.width,
      maxWidth: hostDialog.style.maxWidth,
      maxHeight: hostDialog.style.maxHeight,
    }
    if (hostCardText) {
      cardTextOrigOverflow = hostCardText.style.overflow
      hostCardText.style.overflow = 'hidden'
    }
  }
  window.addEventListener('resize', onViewportResize)
  window.addEventListener('keydown', onKeyDown, true)
  document.addEventListener('visibilitychange', onVisibility)
  refresh()
})
onUnmounted(() => {
  disposed = true
  onDragEnd()
  onResizeEnd()
  if (hostCardText) hostCardText.style.overflow = cardTextOrigOverflow
  if (hostDialog && hostOrigStyle) {
    hostDialog.style.position = hostOrigStyle.position
    hostDialog.style.margin = hostOrigStyle.margin
    hostDialog.style.left = hostOrigStyle.left
    hostDialog.style.top = hostOrigStyle.top
    hostDialog.style.width = hostOrigStyle.width
    hostDialog.style.maxWidth = hostOrigStyle.maxWidth
    hostDialog.style.maxHeight = hostOrigStyle.maxHeight
  }
  window.removeEventListener('resize', onViewportResize)
  window.removeEventListener('keydown', onKeyDown, true)
  document.removeEventListener('visibilitychange', onVisibility)
  clearTimeout(pollTimer)
  if (toastTimer) clearTimeout(toastTimer)
})
</script>

<style scoped>
/* =========================================================
   SequelCalendar v1.4.4 — Apple TV+ / Infuse 暗紫玻璃美学
   90% 深炭中性底与海报 · 8% 白灰字与1px微光边 · 2% 品牌紫
   ========================================================= */
.sc-root,
.sc-root *,
.sc-root *::before,
.sc-root *::after {
  box-sizing: border-box;
}

.sc-root {
  --sc-bg-bar: rgba(18, 17, 26, 0.94);
  --sc-bg-elevated: rgba(24, 22, 34, 0.96);
  --sc-bg-pill: rgba(255, 255, 255, 0.06);
  --sc-border: rgba(255, 255, 255, 0.08);
  --sc-accent: #8b5cf6;
  --sc-accent-light: #a78bfa;
  --sc-accent-glass: rgba(139, 92, 246, 0.2);
  --sc-text-1: rgba(255, 255, 255, 0.92);
  --sc-text-2: rgba(255, 255, 255, 0.56);
  --sc-text-3: rgba(255, 255, 255, 0.36);

  color: var(--sc-text-1);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
  position: relative;
  display: flex;
  flex-direction: column;
  height: min(84vh, calc(100dvh - 64px), 960px);
  min-height: 460px;
  overflow: hidden;
  padding: 6px 10px 6px;
}

/* 第 1 行：极简 48px 顶栏（锁定单行防折行跳变，支持拖动窗口） */
.sc-header {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: nowrap;
  gap: 10px;
  height: 48px;
  padding: 0 14px;
  border-radius: 13px;
  background: var(--sc-bg-bar);
  border: 1px solid var(--sc-border);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.08);
  margin-bottom: 8px;
  cursor: grab;
  user-select: none;
}
.sc-header.dragging {
  cursor: grabbing;
}

.sc-brand {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  overflow: hidden;
}
.sc-title {
  font-size: 16.5px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--sc-text-1);
  white-space: nowrap;
}
.sc-ver {
  border: none;
  background: transparent;
  padding: 2px 4px;
  font-size: 11px;
  color: var(--sc-text-3);
  cursor: pointer;
  flex-shrink: 0;
}
.sc-ver:hover {
  color: var(--sc-text-2);
}
.sc-status-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--sc-bg-pill);
  font-size: 11px;
  color: var(--sc-text-2);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sc-status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #34d399;
  flex-shrink: 0;
}
.sc-status-dot.busy {
  background: #c084fc;
  animation: scPulse 1.3s infinite;
}
.sc-cov-tag {
  color: var(--sc-accent-light);
}

/* 中央核心 4 Tab */
.sc-seg {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  gap: 2px;
  padding: 3px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.05);
  border: 1px solid rgba(255, 255, 255, 0.05);
}
.sc-seg-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 12px;
  border-radius: 7px;
  border: none;
  background: transparent;
  color: var(--sc-text-2);
  font-size: 12.5px;
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
  transition: background-color 0.16s ease, color 0.16s ease;
}
.sc-seg-btn:hover {
  color: var(--sc-text-1);
}
.sc-seg-btn.active {
  background: rgba(139, 92, 246, 0.24);
  color: #fff;
  font-weight: 600;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.12);
}
.sc-seg-num {
  font-size: 11px;
  opacity: 0.62;
  font-variant-numeric: tabular-nums;
}

/* 右侧按钮区 */
.sc-actions {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  gap: 5px;
}
.sc-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 6px 13px;
  border-radius: 9px;
  border: 1px solid transparent;
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
  transition: filter 0.15s ease, background-color 0.15s ease;
}
.sc-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.sc-btn-primary {
  background: var(--sc-accent);
  color: #fff;
  box-shadow: 0 4px 14px -4px rgba(139, 92, 246, 0.55), inset 0 1px 0 rgba(255, 255, 255, 0.2);
}
.sc-btn-primary:hover:not(:disabled) {
  filter: brightness(1.08);
}
.sc-btn-danger {
  background: rgba(239, 68, 68, 0.2);
  color: #fca5a5;
  border-color: rgba(239, 68, 68, 0.35);
}
.sc-btn-ghost {
  background: var(--sc-bg-pill);
  color: var(--sc-text-1);
  border-color: var(--sc-border);
}
.sc-btn-ghost:hover:not(:disabled) {
  background: rgba(255, 255, 255, 0.11);
}
.sc-btn-lg {
  padding: 8px 16px;
  font-size: 13px;
}
.sc-mt12 {
  margin-top: 12px;
}

.sc-icon-btn {
  position: relative;
  width: 32px;
  height: 32px;
  border-radius: 9px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--sc-text-2);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: background-color 0.15s, color 0.15s;
}
.sc-icon-btn:hover {
  background: var(--sc-bg-pill);
  color: var(--sc-text-1);
}
.sc-icon-btn.active {
  background: var(--sc-accent-glass);
  border-color: rgba(167, 139, 250, 0.35);
  color: var(--sc-accent-light);
}
.sc-ico-badge {
  position: absolute;
  top: 2px;
  right: 2px;
  min-width: 14px;
  height: 14px;
  padding: 0 3px;
  border-radius: 999px;
  background: rgba(139, 92, 246, 0.9);
  color: #fff;
  font-size: 9.5px;
  font-weight: 700;
  line-height: 14px;
  text-align: center;
}
.sc-ico-live {
  position: absolute;
  top: 5px;
  right: 5px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #22c55e;
  animation: scPulse 1.3s infinite;
}

/* 后台扫描细条 */
.sc-progress-strip {
  flex: 0 0 auto;
  padding: 7px 14px 9px;
  border-radius: 10px;
  background: rgba(139, 92, 246, 0.1);
  border: 1px solid rgba(167, 139, 250, 0.22);
  margin-bottom: 8px;
}
.sc-progress-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  margin-bottom: 5px;
  flex-wrap: wrap;
}
.sc-progress-stage { font-weight: 600; }
.sc-progress-pct { opacity: 0.68; font-variant-numeric: tabular-nums; }
.sc-link-btn {
  margin-left: auto;
  border: none;
  background: transparent;
  color: var(--sc-accent-light);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.sc-progress-track {
  height: 3px;
  border-radius: 99px;
  background: rgba(255, 255, 255, 0.1);
  overflow: hidden;
}
.sc-progress-fill {
  height: 100%;
  background: var(--sc-accent-light);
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
  background: rgba(255, 255, 255, 0.32);
  animation: none;
}
@keyframes scPulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.4; transform: scale(0.8); }
}
.sc-spin { animation: scSpin 0.9s linear infinite; }
@keyframes scSpin { to { transform: rotate(360deg); } }

/* 日历主体容器 */
.sc-calendar-body {
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

/* 第 2 行：42px 聚合极简过滤条（桌面锁定单行，杜绝加载后折行跳动） */
.sc-toolbar {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  height: 42px;
  padding: 0 2px 8px;
  border-bottom: 1px solid var(--sc-border);
  margin-bottom: 8px;
  flex-wrap: nowrap;
}
.sc-lib-scroll {
  display: flex;
  align-items: center;
  gap: 4px;
  overflow-x: auto;
  scrollbar-width: none;
  flex: 1 1 0;
  min-width: 0;
}
.sc-lib-scroll::-webkit-scrollbar { display: none; }

.sc-lib-pill {
  flex: 0 0 auto;
  display: inline-flex;
  align-items: baseline;
  gap: 3px;
  padding: 5px 10px;
  border-radius: 999px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--sc-text-2);
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 0.14s, color 0.14s, border-color 0.14s;
}
.sc-lib-pill.zero { opacity: 0.38; }
.sc-lib-pill:hover {
  opacity: 1;
  color: var(--sc-text-1);
  background: var(--sc-bg-pill);
}
.sc-lib-pill.active {
  opacity: 1;
  color: #fff;
  font-weight: 600;
  background: rgba(255, 255, 255, 0.1);
  border-color: rgba(255, 255, 255, 0.16);
}
.sc-sup {
  font-size: 10px;
  opacity: 0.56;
  font-variant-numeric: tabular-nums;
}

.sc-toolbar-right {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: nowrap;
}

/* 上下文子切换 */
.sc-sub-seg {
  display: inline-flex;
  align-items: center;
  padding: 2px;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.05);
  border: 1px solid var(--sc-border);
}
.sc-sub-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 9px;
  border-radius: 6px;
  border: none;
  background: transparent;
  color: var(--sc-text-2);
  font-size: 11.5px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.14s;
}
.sc-sub-btn:hover { color: var(--sc-text-1); }
.sc-sub-btn.active {
  background: var(--sc-accent-glass);
  color: #e9d5ff;
  font-weight: 600;
}
.sc-sub-cnt {
  font-size: 10px;
  opacity: 0.65;
  font-variant-numeric: tabular-nums;
}

.sc-active-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 8px;
  border-radius: 999px;
  border: 1px solid rgba(167, 139, 250, 0.45);
  background: var(--sc-accent-glass);
  color: #e9d5ff;
  font-size: 11px;
  font-weight: 600;
  cursor: pointer;
}

/* 可展开极简搜索框 */
.sc-search {
  display: flex;
  align-items: center;
  gap: 6px;
  height: 30px;
  padding: 0 10px;
  border-radius: 999px;
  background: var(--sc-bg-pill);
  border: 1px solid var(--sc-border);
  width: 142px;
  transition: width 0.22s cubic-bezier(0.22, 1, 0.36, 1), border-color 0.16s ease;
}
.sc-search.expanded {
  width: 210px;
  border-color: rgba(167, 139, 250, 0.45);
}
.sc-search-ico { opacity: 0.48; flex-shrink: 0; }
.sc-search-input {
  border: none;
  outline: none;
  background: transparent;
  color: var(--sc-text-1);
  font-size: 12px;
  width: 100%;
}
.sc-search-clear {
  border: none;
  background: transparent;
  color: var(--sc-text-2);
  cursor: pointer;
  display: inline-flex;
}

/* 无边框文字排序 */
.sc-sort-select {
  height: 30px;
  padding: 0 6px;
  border: none;
  background: transparent;
  color: var(--sc-text-2);
  font-size: 12px;
  font-weight: 500;
  outline: none;
  cursor: pointer;
}
.sc-sort-select:hover { color: var(--sc-text-1); }
.sc-sort-select option {
  background: #1a1826;
  color: #f3f4f6;
}

/* 漏斗筛选浮层 */
.sc-pop-anchor { position: relative; }
.sc-filter-btn {
  position: relative;
  width: 30px;
  height: 30px;
  border-radius: 8px;
  border: 1px solid var(--sc-border);
  background: var(--sc-bg-pill);
  color: var(--sc-text-2);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 0.15s;
}
.sc-filter-btn:hover,
.sc-filter-btn.active {
  border-color: rgba(167, 139, 250, 0.45);
  color: var(--sc-accent-light);
  background: var(--sc-accent-glass);
}
.sc-filter-dot {
  position: absolute;
  top: 4px;
  right: 4px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--sc-accent-light);
}

.sc-popover {
  position: absolute;
  top: 38px;
  right: 0;
  z-index: 60;
  width: 280px;
  padding: 14px;
  border-radius: 14px;
  background: var(--sc-bg-elevated);
  backdrop-filter: blur(18px);
  -webkit-backdrop-filter: blur(18px);
  border: 1px solid rgba(255, 255, 255, 0.12);
  box-shadow: 0 18px 42px rgba(0, 0, 0, 0.55);
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.sc-pop-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13px;
  font-weight: 700;
}
.sc-pop-reset {
  border: none;
  background: transparent;
  color: var(--sc-accent-light);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.sc-pop-row {
  display: flex;
  flex-direction: column;
  gap: 7px;
}
.sc-pop-label {
  display: flex;
  justify-content: space-between;
  font-size: 12px;
  color: var(--sc-text-2);
}
.sc-pop-val { color: var(--sc-text-1); font-variant-numeric: tabular-nums; }
.sc-pop-pills {
  display: flex;
  gap: 6px;
}
.sc-pop-pill {
  flex: 1;
  padding: 5px 6px;
  border-radius: 8px;
  border: 1px solid var(--sc-border);
  background: rgba(255, 255, 255, 0.04);
  color: var(--sc-text-2);
  font-size: 11.5px;
  cursor: pointer;
}
.sc-pop-pill.active {
  background: var(--sc-accent-glass);
  border-color: rgba(167, 139, 250, 0.5);
  color: #fff;
  font-weight: 600;
}
.sc-slider {
  width: 100%;
  accent-color: var(--sc-accent);
  cursor: pointer;
}
.sc-pop-num {
  width: 100%;
  padding: 6px 10px;
  border-radius: 8px;
  border: 1px solid rgba(255, 255, 255, 0.12);
  background: rgba(255, 255, 255, 0.05);
  color: var(--sc-text-1);
  font-size: 12.5px;
  outline: none;
}
.sc-pop-foot {
  padding-top: 8px;
  border-top: 1px solid var(--sc-border);
}
.sc-pop-sync {
  width: 100%;
  justify-content: center;
}

/* 海报墙独立滚动区 */
.sc-results {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  scrollbar-gutter: stable;
  padding: 8px 6px 24px 2px;
}

/* 屏蔽系列恢复条 */
.sc-muted-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 14px;
  padding: 8px 12px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid var(--sc-border);
}
.sc-muted-label { font-size: 12px; color: var(--sc-text-2); }
.sc-muted-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid rgba(167, 139, 250, 0.35);
  background: var(--sc-accent-glass);
  color: #e9d5ff;
  font-size: 12px;
  cursor: pointer;
}

/* 本地候补池按需展开按钮 */
.sc-bench-bar {
  display: flex;
  justify-content: center;
  padding: 24px 0 8px;
}
.sc-bench-btn {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 9px 20px;
  border-radius: 999px;
  border: 1px solid rgba(255, 255, 255, 0.14);
  background: rgba(255, 255, 255, 0.05);
  color: var(--sc-text-2);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.18s ease;
}
.sc-bench-btn:hover {
  border-color: rgba(167, 139, 250, 0.45);
  background: var(--sc-accent-glass);
  color: #fff;
}

/* 骨架与空态 */
.sc-skel-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(146px, 1fr));
  gap: 20px 16px;
}
.sc-skel-poster {
  aspect-ratio: 2 / 3;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.06);
  margin-bottom: 9px;
}
.sc-skel-line {
  height: 12px;
  border-radius: 4px;
  background: rgba(255, 255, 255, 0.05);
  margin-bottom: 6px;
}
.sc-skel-line.w80 { width: 80%; }
.sc-skel-line.w50 { width: 50%; }

.sc-empty {
  padding: 64px 20px;
  text-align: center;
  border-radius: 14px;
  background: rgba(255, 255, 255, 0.025);
}
.sc-empty-ico { opacity: 0.32; margin-bottom: 10px; }
.sc-empty-title { font-size: 15px; font-weight: 600; margin-bottom: 6px; }
.sc-empty-sub { font-size: 12.5px; color: var(--sc-text-2); }

/* 运行日志终端 */
.sc-logs-wrap {
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
  border-radius: 14px;
  background: var(--sc-bg-bar);
  border: 1px solid var(--sc-border);
  overflow: hidden;
}
.sc-logs-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 14px;
  border-bottom: 1px solid var(--sc-border);
}
.sc-logs-title { display: flex; align-items: center; gap: 8px; font-size: 13.5px; font-weight: 600; }
.sc-muted { font-size: 12px; color: var(--sc-text-2); font-weight: 400; }
.sc-logs-ops { display: flex; gap: 6px; }
.sc-log-console {
  flex: 1 1 auto;
  overflow-y: auto;
  padding: 10px 14px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12px;
  line-height: 1.65;
  background: rgba(0, 0, 0, 0.25);
}
.sc-log-line {
  display: flex;
  align-items: baseline;
  gap: 10px;
  padding: 2px 0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.04);
}
.sc-log-ts { flex: 0 0 auto; opacity: 0.45; font-variant-numeric: tabular-nums; }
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
.sc-log-msg { word-break: break-word; opacity: 0.9; }

/* 详情弹窗 */
.sc-modal-mask {
  position: fixed;
  inset: 0;
  z-index: 2600;
  background: rgba(8, 8, 14, 0.68);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 18px;
}
.sc-modal {
  position: relative;
  width: 100%;
  max-width: 680px;
  max-height: 86vh;
  overflow-y: auto;
  border-radius: 16px;
  background: #181722;
  border: 1px solid rgba(255, 255, 255, 0.12);
  box-shadow: 0 24px 64px rgba(0, 0, 0, 0.6);
}
.sc-modal-close {
  position: absolute;
  top: 12px;
  right: 12px;
  width: 30px;
  height: 30px;
  border-radius: 50%;
  border: none;
  background: rgba(255, 255, 255, 0.08);
  color: var(--sc-text-1);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}
.sc-modal-body {
  display: flex;
  gap: 22px;
  padding: 24px;
  flex-wrap: wrap;
}
.sc-modal-poster-col { flex: 0 0 176px; }
.sc-modal-poster {
  width: 176px;
  aspect-ratio: 2 / 3;
  border-radius: 11px;
  object-fit: cover;
  box-shadow: 0 10px 28px rgba(0, 0, 0, 0.45);
}
.sc-poster-fallback {
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(255, 255, 255, 0.06);
}
.sc-modal-info {
  flex: 1;
  min-width: 240px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.sc-modal-badges { display: flex; flex-wrap: wrap; gap: 6px; }
.sc-inline-badge {
  font-size: 11px;
  font-weight: 600;
  padding: 3px 8px;
  border-radius: 6px;
}
.sc-inline-badge.tone-hot { background: rgba(239, 68, 68, 0.2); color: #f87171; }
.sc-inline-badge.tone-soon { background: rgba(139, 92, 246, 0.24); color: #d8b4fe; }
.sc-inline-badge.tone-future { background: rgba(59, 130, 246, 0.2); color: #93c5fd; }
.sc-inline-badge.tone-past { background: rgba(245, 158, 11, 0.2); color: #fcd34d; }
.sc-inline-badge.tone-tbd { background: rgba(168, 85, 247, 0.2); color: #d8b4fe; }
.sc-inline-badge.tone-digital { background: rgba(6, 182, 212, 0.2); color: #67e8f9; }
.sc-inline-badge.tone-neutral { background: rgba(255, 255, 255, 0.08); color: var(--sc-text-2); }
.sc-inline-badge.tone-gold { background: rgba(245, 196, 81, 0.16); color: #f5c451; }

.sc-modal-title { margin: 0; font-size: 20px; font-weight: 700; line-height: 1.3; }
.sc-modal-orig { font-size: 12.5px; color: var(--sc-text-3); margin-top: -6px; }
.sc-modal-facts {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 5px 14px;
  font-size: 12.5px;
}
.sc-modal-facts > div { display: contents; }
.sc-fact-k { color: var(--sc-text-3); }
.sc-tmdb-link { color: var(--sc-accent-light); text-decoration: none; font-weight: 600; }
.sc-tmdb-link:hover { text-decoration: underline; }
.sc-modal-overview {
  margin: 4px 0 0;
  font-size: 12.5px;
  line-height: 1.65;
  color: var(--sc-text-2);
  max-height: 124px;
  overflow-y: auto;
}
.sc-modal-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: auto;
  padding-top: 8px;
}
.sc-modal-done {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 14px;
  border-radius: 9px;
  background: rgba(16, 185, 129, 0.16);
  color: #6ee7b7;
  font-size: 13px;
  font-weight: 600;
}

/* Toast */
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
  background: rgba(18, 18, 28, 0.94);
  border: 1px solid rgba(255, 255, 255, 0.14);
  box-shadow: 0 10px 28px rgba(0, 0, 0, 0.45);
}
.sc-toast.toast-success { background: rgba(16, 185, 129, 0.94); }
.sc-toast.toast-error { background: rgba(239, 68, 68, 0.94); }
.sc-fade-enter-active, .sc-fade-leave-active { transition: opacity 0.18s ease; }
.sc-fade-enter-from, .sc-fade-leave-to { opacity: 0; }

/* 左侧、右侧、底边与右下角自由缩放手柄 */
.sc-resize-w {
  position: absolute;
  top: 12px;
  left: 0;
  bottom: 20px;
  width: 6px;
  cursor: ew-resize;
  z-index: 38;
}
.sc-resize-e {
  position: absolute;
  top: 12px;
  right: 0;
  bottom: 20px;
  width: 6px;
  cursor: ew-resize;
  z-index: 38;
}
.sc-resize-s {
  position: absolute;
  left: 12px;
  right: 20px;
  bottom: 0;
  height: 6px;
  cursor: ns-resize;
  z-index: 38;
}
.sc-resize-handle {
  position: absolute;
  right: 2px;
  bottom: 2px;
  width: 18px;
  height: 18px;
  cursor: nwse-resize;
  z-index: 40;
  opacity: 0.48;
  transition: opacity 0.16s ease;
  background: linear-gradient(
    135deg,
    transparent 45%,
    rgba(255, 255, 255, 0.45) 45%,
    rgba(255, 255, 255, 0.45) 56%,
    transparent 56%,
    transparent 70%,
    rgba(255, 255, 255, 0.45) 70%,
    rgba(255, 255, 255, 0.45) 81%,
    transparent 81%
  );
  border-bottom-right-radius: 8px;
}
.sc-resize-handle:hover {
  opacity: 0.98;
}

/* 窄窗/小屏响应式适配 */
@media (max-width: 980px) {
  .sc-header { height: auto; flex-wrap: wrap; padding: 7px 12px; }
  .sc-toolbar { height: auto; flex-wrap: wrap; padding-bottom: 8px; }
  .sc-toolbar-right { flex-wrap: wrap; }
}
@media (max-width: 760px) {
  .sc-root { height: auto !important; min-height: 0; overflow: visible; }
  .sc-results { overflow-y: visible; }
  .sc-header { cursor: default; }
  .sc-resize-w, .sc-resize-e, .sc-resize-s, .sc-resize-handle { display: none; }
}
</style>
