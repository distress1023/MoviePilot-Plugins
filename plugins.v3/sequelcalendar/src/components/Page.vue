<template>
  <div ref="rootEl" class="sc-root sc-shell" :style="rootInlineStyle" @click="closePopoverOutside">
    <!-- Keep the virtual wall mounted and measurable while the settings panel covers it. -->
    <div v-if="calendarMounted" class="sc-calendar-layer" :inert="settingsOpen">
    <!-- 第 1 行：极简 50px 顶栏（按住空白处/标题区可自由拖动窗口，双击可最大化/还原） -->
    <header
      class="sc-header" :inert="!!detailItem"
      :class="{ dragging: isDragging }"
      @mousedown="onHeaderMouseDown"
      @dblclick="onHeaderDblClick"
    >
      <div class="sc-brand">
        <svg class="sc-mark" aria-hidden="true" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">
            <rect x="3" y="6" width="26" height="23" rx="7" fill="currentColor" fill-opacity=".08"/>
            <path d="M10 3v6m12-6v6M4 13h24"/>
            <path d="M14 17l7 4-7 4z" fill="currentColor" stroke-linejoin="round"/>
          </svg>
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
      <nav class="sc-seg" aria-label="日历视图">
        <button
          v-for="t in coreTabs"
          :key="t.key"
          type="button"
          class="sc-seg-btn" :aria-pressed="activeTab === t.key"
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

        <button ref="settingsButton" type="button" class="sc-icon-btn" title="插件设置" aria-label="插件设置"
          @pointerenter="settingsSource.prime" @focus="settingsSource.prime" @click="openSettings">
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
          <span class="sc-muted">{{ progress.running ? '实时更新' : '最近记录' }} · {{ logs.length }} 条</span>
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
        <div v-for="entry in logs" :key="entry.id" class="sc-log-line" :data-level="entry.level?.toUpperCase()">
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
      <div class="sc-toolbar" :class="{ 'has-premieres': activeTab === 'premiere' }" :inert="!!detailItem">
        <!-- 左：7 栏目轻胶囊 -->
        <div ref="rail" class="sc-lib-scroll" @scroll.passive="updateRail" @wheel="scrollRail">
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
          <div v-if="activeTab === 'premiere'" class="sc-sub-seg sc-premiere-tabs" role="group" aria-label="新片定档视图">
            <button
              v-for="sp in premiereScopeTabs"
              :key="sp.key"
              type="button"
              class="sc-sub-btn"
              :class="{ active: premiereScope === sp.key }"
              :aria-pressed="premiereScope === sp.key" :title="sp.title"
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
          <select v-model="currentSort" class="sc-sort-select" title="排序方式">
            <option value="smart">智能排序</option>
            <option v-if="activeTab === 'released'" value="complete">值得补齐</option>
            <option value="date_desc">上映最新</option>
            <option value="date_asc">上映最早</option>
            <option value="vote_desc">评分最高</option>
          </select>

          <!-- 筛选漏斗按钮 + 毛玻璃 Popover 浮层 -->
          <div class="sc-pop-anchor" @click.stop>
            <button
              type="button"
              class="sc-filter-btn" :aria-expanded="showFilterPop"
              :class="{ active: showFilterPop || hasAdvancedFilter }"
              title="类型与评分人数筛选"
              @click="showFilterPop = !showFilterPop"
            >
              <v-icon icon="mdi-tune-variant" size="16" />
              <span v-if="hasAdvancedFilter" class="sc-filter-dot" />
            </button>

            <transition name="sc-fade">
              <div v-if="showFilterPop" class="sc-popover" role="group" aria-label="筛选条件">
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
                  <input v-model.number="minRating" type="range" min="0" max="9" step="0.5" class="sc-slider" aria-label="最低评分" :style="{ '--score': minRating / 9 * 100 + '%' }" />
              <div class="sc-presets">
                <button v-for="n in [0, 7, 7.5, 8]" type="button" :key="n"
                  :aria-pressed="minRating === n" @click="minRating = n">{{ n ? n.toFixed(1) + '+' : '不限' }}</button>
              </div>
                </div>

                <div class="sc-pop-row">
                  <div class="sc-pop-label">
                    <span>最低评分人数（剧集按全剧）</span>
                    <strong class="sc-pop-val">{{ minVotes > 0 ? `≥ ${minVotes}` : '不限' }}</strong>
                  </div>
                  <input v-model.number="minVotes" type="number" min="0" max="50000" step="5" class="sc-pop-num" aria-label="最低评分人数" @change="minVotes = Math.min(50000, Math.max(0, Math.trunc(Number(minVotes) || 0)))" />
                </div>

                <div class="sc-pop-tip">评分条件仅用于已上线的作品</div>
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
      <div ref="results" class="sc-results" :class="{ locked: detailItem }" :inert="!!detailItem">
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
          <div v-for="n in 24" :key="n" class="sc-skel-card">
            <div class="sc-skel-poster" />
            <div class="sc-skel-line w80" />
            <div class="sc-skel-line w50" />
          </div>
        </div>

        <!-- 空态 -->
        <div v-else-if="!displayItems.length && !benchRemaining" class="sc-empty">
          <svg class="sc-empty-art" viewBox="0 0 132 78" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.5">
            <g transform="rotate(-12 67 41)" opacity=".35"><rect x="34" y="13" width="60" height="49" rx="9"/><path d="M35 27h58"/></g>
            <rect x="39" y="17" width="60" height="49" rx="9" fill="#211f31"/>
            <path d="M40 31h57M52 12v11m33-11v11M58 43h7m-7 10h20M16 38h9m-4-5v10m88 11h8m-4-4v8" stroke-linecap="round"/>
            <path d="M106 6q0 8 8 8-8 0-8 8 0-8-8-8 8 0 8-8" fill="currentColor"/>
          </svg>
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
          <div v-if="activeTab === 'subscribed' && subscriptionSync?.error" class="sc-sync-warn">
            订阅同步暂不可用，正在显示上次可信清单：{{ subscriptionSync.error }}
          </div>
          <ReleaseStrip v-if="weeks.length" :weeks="weeks" :value="pickedDate" @pick="pickedDate = $event" />
          <PosterWall ref="wallRef" :explain="currentSort === 'complete'"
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
    <div v-if="detailItem" class="sc-modal-mask" @wheel.stop @click.self="detailItem = null">
      <div ref="dialog" class="sc-modal" :class="{ 'with-series': detailItem.shelf || detailItem.origin === 'related' }" role="dialog" aria-modal="true" aria-labelledby="sc-detail-title" tabindex="-1">
        <button type="button" class="sc-modal-close" aria-label="关闭详情" @click="detailItem = null">
          <v-icon icon="mdi-close" size="18" />
        </button>
        <CinemaPanel :key="detailItem.item_key" :item="detailItem" :day="today"
          :progress="detailItem.progress || null"
          :rows="rows" :today="todayIso" @open="openDetail" />
        <div class="sc-modal-actions">
          <button
            v-if="!detailItem.is_subscribed && !detailItem.is_ignored && !detailItem.family_muted && !detailItem.is_owned"
            type="button"
            class="sc-btn sc-btn-primary sc-btn-lg"
            :disabled="!!busyKey"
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
            :disabled="!!busyKey"
            @click="toggleIgnore(detailItem, true)"
          >
            <v-icon icon="mdi-eye-off-outline" size="15" />
            <span>忽略这部</span>
          </button>
          <button
            v-else
            type="button"
            class="sc-btn sc-btn-ghost sc-btn-lg"
            :disabled="!!busyKey"
            @click="toggleIgnore(detailItem, false)"
          >
            <v-icon icon="mdi-restore" size="15" />
            <span>恢复显示</span>
          </button>

          <button
            v-if="detailItem.family_key" :title="detailItem.family_name"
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

    <PerfStats v-if="showStats" />

    <!-- 底部轻量 Toast -->
    <transition name="sc-fade">
      <div v-if="toast.show" class="sc-toast" :class="'toast-' + toast.type">
        {{ toast.text }}
      </div>
    </transition>

    </div>

    <Config v-if="settingsOpen" ref="settingsPanel" :api="api" :source="settingsSource"
      @saved="settingsSaved" @back="returnToCalendar" @cancel="calendarMounted ? returnToCalendar() : emit('close')" @close="emit('close')"
      @drag="onHeaderMouseDown" @maximize="onHeaderDblClick" />

    <!-- 左侧、右侧、底边与右下角自由缩放窗口手柄 -->
    <template v-if="!isMaximized">
      <div class="sc-resize-n" title="拖动调整高度" @mousedown.stop.prevent="onResizeMouseDown($event, 'n')" />
      <div class="sc-resize-w" title="拖动调整宽度" @mousedown.stop.prevent="onResizeMouseDown($event, 'w')" />
      <div class="sc-resize-e" title="拖动调整宽度" @mousedown.stop.prevent="onResizeMouseDown($event, 'e')" />
      <div class="sc-resize-s" title="拖动调整高度" @mousedown.stop.prevent="onResizeMouseDown($event, 's')" />
      <div class="sc-resize-handle" title="拖动自由缩放窗口大小" @mousedown.stop.prevent="onResizeMouseDown($event, 'se')" />
    </template>
  </div>
</template>

<script setup>
import { ref, onBeforeUnmount, nextTick, shallowRef, computed, onMounted, onUnmounted, watch } from 'vue'
import { fitWindow, resizeWindow, windowSize, lockHost, protectStyles } from './window.js'
import Config from './Config.vue'
import { createSettingsSource } from './settingsSource.js'
import PerfStats from './PerfStats.vue'
import ReleaseStrip from './ReleaseStrip.vue'
import PosterWall from './PosterWall.vue'
import CinemaPanel from './CinemaPanel.vue'
import { releaseWeeks, selectItems, slicePremiereBench } from './calendar.js'

const props = defineProps({
  startInSettings: Boolean,
  initialConfig: Object,
  api: { type: Object, default: () => ({}) },
})
const emit = defineEmits(['action', 'close', 'layout'])

const settingsOpen = ref(props.startInSettings)
const calendarMounted = ref(!props.startInSettings)
const settingsButton = ref(null)
const settingsPanel = ref(null)
const settingsSource = createSettingsSource({ get: path => props.api.get(path) })
let settingsChanged = false
if (props.startInSettings && Array.isArray(props.initialConfig?.libraries) && props.initialConfig.cron) {
  settingsSource.saved(props.initialConfig)
}

function openSettings() {
  if (detailItem.value || settingsOpen.value) return
  showFilterPop.value = false
  settingsOpen.value = true
}

function settingsSaved(config) {
  settingsSource.saved(config)
  settingsChanged = true
}

async function returnToCalendar() {
  if (!settingsOpen.value || settingsPanel.value?.saving) return
  const first = !calendarMounted.value
  settingsOpen.value = false
  calendarMounted.value = true
  if (first || settingsChanged) {
    settingsChanged = false
    refresh()
    if (activeTab.value === 'logs') fetchLogs()
  }
  await nextTick()
  if (!disposed && !settingsOpen.value) settingsButton.value?.focus({ preventScroll: true })
}


const DEFAULT_LIBRARIES = ['外语影片', '外语剧集', '日韩剧集', '华语电影', '华语剧集', '动画电影', '动画剧集']

const rootEl = ref(null)
const rail = ref(null)
const dialog = ref(null)
let railObserver, returnFocus
function updateRail() {
  const el = rail.value
  if (!el) return
  el.classList.toggle('more-left', el.scrollLeft > 1)
  el.classList.toggle('more-right', el.scrollWidth - el.clientWidth - el.scrollLeft > 1)
}
function scrollRail(e) {
  const el = rail.value
  if (!el || e.ctrlKey || Math.abs(e.deltaX) >= Math.abs(e.deltaY) || el.scrollWidth <= el.clientWidth) return
  e.preventDefault()
  el.scrollLeft += e.deltaY
}
watch(rail, el => {
  railObserver?.disconnect()
  if (el) {
    railObserver = new ResizeObserver(updateRail)
    railObserver.observe(el)
    updateRail()
  }
}, { flush: 'post' })
const results = ref(null)
const showStats = ref(false)
const showFilterPop = ref(false)
const searchFocused = ref(false)

const version = ref('1.8.0')
const isDragging = ref(false)
const isMaximized = ref(false)
const graphCoverage = ref(null)
const activeTab = ref('upcoming')
const premiereScope = ref('upcoming')
const filterRelation = ref('all')
const filterType = ref('all')
const filterLibrary = ref('all')
const searchQuery = ref('')
const sortMode = ref('smart')
const completeSort = ref(false)
const currentSort = computed({
  get: () => activeTab.value === 'released' && completeSort.value ? 'complete' : sortMode.value,
  set: value => {
    if (activeTab.value === 'released') completeSort.value = value === 'complete'
    if (value !== 'complete') sortMode.value = value
  },
})
const pickedDate = ref('')
const minRating = ref(0)
const minVotes = ref(0)

// 候补池按需展开状态（按栏目独立记录会话内已忽略数，绝不跨栏目误扣或自动顶位）
const benchExtra = ref(0)
const benchDismissed = ref(new Set())

const loading = ref(true)
const loadingLogs = ref(false)
const startingScan = ref(false)
const syncingSubs = ref(false)
const busyKey = ref('')

const rows = shallowRef([])
const muted = ref({})
const subscriptionSync = ref(null)
const options = ref({ future_days: 120, movie_past_days: 120, tv_past_days: 90, per_library: 40, show_undated: false })
const trackedLibraries = ref([...DEFAULT_LIBRARIES])
const progress = ref({ running: false, stage: '', done: 0, total: 1 })
const lastSummary = ref(null)
const logs = ref([])
const detailItem = ref(null)
watch(() => Boolean(detailItem.value), async open => {
  if (open) returnFocus = document.activeElement
  await nextTick()
  if (!disposed) (open ? dialog.value : returnFocus)?.focus({ preventScroll: true })
})
const today = ref(new Date().setHours(0, 0, 0, 0))

const todayIso = computed(() => {
  const t = today.value
  return new Date(t - new Date(t).getTimezoneOffset() * 60000).toISOString().slice(0, 10)
})

const toast = ref({ show: false, text: '', type: 'info' })
let toastTimer = null
let pollTimer = null

function showToast(text, type = 'info') {
  if (disposed) return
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

function selectView(source) {
  const tab = activeTab.value === 'logs' ? 'upcoming' : activeTab.value
  return selectItems(source, tab, filterType.value, filterLibrary.value, searchQuery.value, currentSort.value, {
    today: todayIso.value,
    future_days: options.value.future_days || 120,
    recent_gates: options.value.recent_gates,
    dismissed: benchDismissed.value,
    tv_past_days: options.value.tv_past_days || 90,
    show_undated: Boolean(options.value.show_undated),
    relation: filterRelation.value,
    premiereScope: premiereScope.value,
    minRating: Number(minRating.value || 0),
    minVotes: Number(minVotes.value || 0),
  })
}
const baseView = computed(() => selectView(rows.value))
const weeks = computed(() => {
  const show = activeTab.value === 'upcoming' || (activeTab.value === 'premiere' && ['upcoming','all'].includes(premiereScope.value))
  return show ? releaseWeeks(baseView.value.list, todayIso.value) : []
})
const filtered = computed(() => pickedDate.value && weeks.value.length
  ? selectView(rows.value.filter(it => it.release_date === pickedDate.value))
  : baseView.value)
watch(weeks, w => {
  const key = pickedDate.value
  if (key && !w.some(week => week.some(d => d.date === key && d.titles.length))) pickedDate.value = ''
})

const tabCounts = computed(() => filtered.value.tabs)
const typeCounts = computed(() => filtered.value.types)
const libraryCounts = computed(() => filtered.value.libraries)
watch(libraryCounts, updateRail, { flush: 'post' })
const premiereScopes = computed(() => filtered.value.premiereScopes)

// 对「新片定档」的近期补漏应用宽进严出本地候补池切片
const benchSliced = computed(() => {
  const list = filtered.value.list
  if (activeTab.value !== 'premiere' || premiereScope.value === 'upcoming') {
    return { visible: list, benchRemaining: 0 }
  }
  return slicePremiereBench(list, options.value.per_library || 40, benchExtra.value, filtered.value.dismissed)
})

const displayItems = computed(() => benchSliced.value.visible)
const benchRemaining = computed(() => benchSliced.value.benchRemaining)

const coreTabs = computed(() => [
  { key: 'upcoming', label: '即将上线', count: tabCounts.value.upcoming ?? 0 },
  { key: 'released', label: '已上映', count: tabCounts.value.released ?? 0 },
  { key: 'premiere', label: '新片定档', count: tabCounts.value.premiere ?? 0 },
  { key: 'subscribed', label: '已订阅', count: tabCounts.value.subscribed ?? 0 },
])

const premiereLabels = {
  upcoming: ['即将上映', '未来已定档的电影与剧集'],
  recent: ['最近上线', '近 30 天 · 首映、首播和数字版上线'],
  unrated: ['暂无评分', '近 90 天 · 暂无评分，按热度排列'],
  acclaimed: ['口碑补漏', '高分未入库 · 至少 6 分和 5 票，按栏目精选'],
  all: ['全部', '全部新片 · 同一作品只计一次'],
}
const premiereScopeTabs = computed(() => Object.entries(premiereLabels).map(([key, [label, title]]) => ({
  key, label, title, count: premiereScopes.value[key] ?? 0,
})))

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

const groupedItems = computed(() => {
  const list = displayItems.value || []
  if (!list.length) return []

  // 非智能排序或非排期类 Tab：干净单组展示
  if (sortMode.value !== 'smart' || (activeTab.value !== 'upcoming' && activeTab.value !== 'premiere')) {
    const titleMap = {
      upcoming: '即将上线',
      released: currentSort.value === 'complete' ? '值得补齐 · 优先只缺一部或一季的系列' : '已上映 · 待补齐',
      premiere: premiereLabels[premiereScope.value][0],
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
        countText: benchRemaining.value ? "已展 " + list.length + " / " + filtered.value.list.length + " 部" : list.length + " 部",
        items: list,
      },
    ]
  }

  if (activeTab.value === 'premiere' && !['upcoming','all'].includes(premiereScope.value)) {
    const scope = premiereScope.value
    return [{
      key: 'premiere-' + scope,
      monthNum: '',
      title: premiereLabels[scope][1],
      tone: scope === 'unrated' ? 'neutral' : 'past',
      countText: benchRemaining.value ? `已展 ${list.length} / ${list.length + benchRemaining.value} 部` : `${list.length} 部`,
      items: list,
    }]
  }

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
      const suffix = activeTab.value === 'premiere' ? '新片定档' : '即将上线'
      pushTo(`up-${ym}`, m, `${y}  /  ${suffix}`, 'soon', it)
    } else if (it.bucket === 'released') {
      const lbl = activeTab.value === 'premiere' ? '已上线 · 未入库' : '已上映 / 已开播 · 待补齐'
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
  if (disposed || document.hidden || !calendarMounted.value) return
  if (polling) { pendingPoll = true; return }
  const interval = progress.value.running ? 2200 : syncing ? 1200 : failed.value ? 5000 : 30000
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
    subscriptionSync.value = d.subscription_sync || null
    if (revision !== d.revision || JSON.stringify(options.value) !== JSON.stringify(d.options || {})) {
      muted.value = d.muted || {}
      options.value = d.options || options.value
      const merged = new Map()
      for (const i of d.items || []) merged.set(i.item_key, { ...i })
      for (const s of d.subscriptions || []) {
        const prev = merged.get(s.item_key)
        merged.set(s.item_key, prev ? { ...prev, ...s } : { ...s })
      }
      rows.value = [...merged.values()].map(i => ({ ...i, is_subscribed: Boolean(i.is_subscribed),
        is_owned: Boolean(i.is_owned ?? i.owned),
        family_muted: Boolean(muted.value[i.family_key]),
        shelf: i.origin === 'sequel' ? d.shelves?.[i.family_key] : undefined }))
      revision = d.revision
      if (detailItem.value) {
        const fresh = rows.value.find(i => i.item_key === detailItem.value.item_key)
        // Close stale details when a subscription disappears or an owned title loses its subscription.
        const keep = fresh && (fresh.is_subscribed || !(fresh.is_owned || fresh.subscription_only))
        if (!keep) detailItem.value = null
        else Object.assign(detailItem.value, fresh)
      }
    }
    trackedLibraries.value = d.tracked_libraries?.length ? d.tracked_libraries : DEFAULT_LIBRARIES
    if (lastSummary.value?.finished_at !== d.last_summary?.finished_at) resetBench()
    lastSummary.value = d.last_summary || null
    graphCoverage.value = d.graph_coverage || null
    if (d.version) version.value = d.version
    updateProgress(d)
    if (!restored) { restored = true; restoreView() }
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
    if (res?.success && res.data) logs.value = res.data.logs || []
  } catch { if (!disposed && id === logSeq) showToast('日志暂时不可用', 'error') }
  finally {
    if (!disposed && id === logSeq) loadingLogs.value = false
  }
}

async function poll() {
  if (disposed || document.hidden || polling || !calendarMounted.value) return
  polling = true
  try {
    const wasRunning = progress.value.running
    const atEpoch = epoch
    const res = await props.api.get('plugin/SequelCalendar/progress')
    if (disposed || atEpoch !== epoch || !res?.success || !res.data) return
    updateProgress(res.data)
    const finished = wasRunning && !progress.value.running
    if (failed.value || finished || res.data.revision !== revision) await refresh()
    if (activeTab.value === 'logs') await fetchLogs()
    if (finished && !disposed) {
      resetBench()
      if (progress.value.error) showToast('扫描未完成，请查看日志', 'error')
      else if (progress.value.aborted) showToast('扫描已停止')
      else showToast('Emby 续集与新片扫描已完成', 'success')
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

function resetBench() {
  benchExtra.value = 0
  benchDismissed.value.clear()
}

// Use stable item keys so a changed column count still brings back the same title.
const wallRef = ref(null)
const memoryKey = 'SequelCalendar.view.16'
const positions = new Map()
let restored = false
function readView() {
  try {
    const m = JSON.parse(sessionStorage.getItem(memoryKey)) || {}
    if (!['upcoming','premiere','released','subscribed','ignored'].includes(m.tab)) return
    activeTab.value = m.tab
    if (DEFAULT_LIBRARIES.includes(m.lib)) filterLibrary.value = m.lib
    if (Object.hasOwn(premiereLabels, m.scope)) premiereScope.value = m.scope
    if (['sequel','related','all'].includes(m.rel)) filterRelation.value = m.rel
    if (['movie','tv','all'].includes(m.type)) filterType.value = m.type
    if (['smart','date_desc','date_asc','vote_desc'].includes(m.sort)) sortMode.value = m.sort
    completeSort.value = !!m.complete
    if (Number.isFinite(m.rating) && m.rating >= 0 && m.rating <= 10) minRating.value = m.rating
    if (Number.isFinite(m.votes) && m.votes >= 0) minVotes.value = m.votes
    for (const [key, pos] of (m.positions || []).slice(-24)) {
      if (typeof key === 'string' && Number.isFinite(pos?.y) && Number.isFinite(pos.delta)) positions.set(key, pos)
    }
  } catch {}
}
readView()
const viewBase = computed(() => JSON.stringify([activeTab.value, filterLibrary.value,
  filterType.value, activeTab.value === 'premiere' ? premiereScope.value : filterRelation.value,
  currentSort.value, minRating.value, minVotes.value, searchQuery.value]))
const viewKey = computed(() => searchQuery.value || pickedDate.value ? '' : viewBase.value)
function remember(key) {
  if (!key || !restored || !wallRef.value) return
  const pos = wallRef.value.anchor()
  if (!pos) return
  positions.delete(key)
  positions.set(key, { ...pos, extra: benchExtra.value })
  if (positions.size > 24) positions.delete(positions.keys().next().value)
}
function persistView() {
  if (!restored || activeTab.value === 'logs') return
  remember(viewKey.value)
  try {
    sessionStorage.setItem(memoryKey, JSON.stringify({ tab: activeTab.value, lib: filterLibrary.value,
      type: filterType.value, rel: filterRelation.value, scope: premiereScope.value,
      sort: sortMode.value, complete: completeSort.value, rating: Number(minRating.value),
      votes: Number(minVotes.value), positions: [...positions] }))
  } catch {}
}
let locationSeq = 0
async function restoreView() {
  const seq = ++locationSeq
  const pos = positions.get(viewKey.value)
  if (activeTab.value === 'premiere' && pos?.extra > 0) benchExtra.value = Math.min(2000, pos.extra)
  await nextTick()
  if (disposed || seq !== locationSeq || !results.value) return
  if (wallRef.value) wallRef.value.restore(pos)
  else results.value.scrollTop = 0
  const pill = rail.value?.querySelector('.sc-lib-pill.active')
  if (pill && rail.value.scrollWidth > rail.value.clientWidth) {
    const offset = pill.getBoundingClientRect().left - rail.value.getBoundingClientRect().left
    if (offset < 0 || offset + pill.offsetWidth > rail.value.clientWidth)
      rail.value.scrollLeft += offset - (rail.value.clientWidth - pill.offsetWidth) / 2
  }
}
watch(viewBase, () => { pickedDate.value = '' }, { flush: 'sync' })
watch([viewBase, pickedDate, viewKey], (_, [, , previous]) => {
  if (!restored) return
  remember(previous)
  restoreView()
})
onBeforeUnmount(persistView)

function switchTab(k) {
  if (k === 'logs') persistView()
  activeTab.value = k
  if (k !== 'logs') { ++logSeq; loadingLogs.value = false }
  showFilterPop.value = false
  if (k === 'logs') fetchLogs()
}

function setPremiereScope(k) {
  premiereScope.value = k
}

function setRelation(k) {
  filterRelation.value = k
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
}

function setLibrary(lib) {
  filterLibrary.value = lib
  if (lib !== 'all') {
    if (isTvLibName(lib) && filterType.value === 'movie') filterType.value = 'all'
    if (isMovieLibName(lib) && filterType.value === 'tv') filterType.value = 'all'
  }
}

function clearAdvancedFilters() {
  filterType.value = 'all'
  minRating.value = 0
  minVotes.value = 0
  showFilterPop.value = false
}

function resetAllFilters() {
  filterType.value = 'all'
  filterLibrary.value = 'all'
  filterRelation.value = 'all'
  searchQuery.value = ''
  completeSort.value = false
  sortMode.value = 'smart'
  minRating.value = 0
  minVotes.value = 0
}

function loadMoreBench() {
  benchExtra.value += 20
}

function openDetail(item) {
  if (!item) return
  showFilterPop.value = false
  const id = ++detailSeq
  detailItem.value = { ...item, overview: null, film: null }
  nextTick(() => dialog.value?.focus({ preventScroll: true }))
  const current = () => !disposed && id === detailSeq && detailItem.value?.item_key === item.item_key
  async function read(path) {
    try {
      const res = await props.api.get('plugin/SequelCalendar/' + path + '?key=' + encodeURIComponent(item.item_key))
      if (current() && res?.success) return res.data
    } catch {}
    return null
  }
  read('detail').then(data => {
    if (!current()) return
    detailItem.value.overview = data?.overview || ''
    detailItem.value.members = data?.members || []
    detailItem.value.branches = data?.branches || []
    if (data?.progress) detailItem.value.progress = data.progress
    if (data?.match_status) detailItem.value.match_status = data.match_status
  })
  read('cinema').then(data => {
    if (current()) detailItem.value.film = data || {}
  })
}

function patchRow(key, fields) {
  rows.value = rows.value.map(i => (i.item_key === key ? { ...i, ...fields } : i))
  if (detailItem.value?.item_key === key) detailItem.value = { ...detailItem.value, ...fields }
}

async function subscribeOne(item) {
  if (!item || busyKey.value || item.is_subscribed || item.family_muted || item.is_ignored) return
  if (item.is_owned || item.subscription_only) return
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
  } catch {
    showToast('暂时无法确认订阅结果，请同步状态后查看', 'error')
  } finally {
    busyKey.value = ''
  }
}

async function toggleIgnore(item, ignored) {
  if (!item || busyKey.value) return
  if (!ignored && !item.is_ignored && item.family_muted) return toggleFamily(item, false)
  busyKey.value = item.item_key
  try {
    const res = await props.api.post('plugin/SequelCalendar/ignore', { key: item.item_key, ignored })
    if (res && res.success) {
      // 近期补漏中点忽略时，按栏目独立记录本会话清理数，绝不跨栏目误扣或顶出新卡
      if (ignored && item.origin === 'premiere' && item.bucket === 'released') {
        benchDismissed.value.add(item.item_key)
      } else benchDismissed.value.delete(item.item_key)
      patchRow(item.item_key, { is_ignored: ignored ? 1 : 0 })
      showToast(res.message || (ignored ? '已忽略' : '已恢复'), 'info')
      if (detailItem.value?.item_key === item.item_key) detailItem.value = null
      refresh()
    } else {
      showToast(res?.message || '操作失败', 'error')
    }
  } catch {
    showToast('操作未完成，请重试', 'error')
  } finally {
    busyKey.value = ''
  }
}

async function toggleFamily(item, ignored) {
  if (!item?.family_key || busyKey.value) return
  busyKey.value = item.family_key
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
      showToast(res?.message || '操作失败', 'error')
    }
  } catch {
    showToast('操作未完成，请重试', 'error')
  } finally {
    busyKey.value = ''
  }
}

function restoreFamily(familyKey, name) {
  return toggleFamily({ family_key: familyKey, family_name: name }, false)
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
    } else showToast(res?.message || '无法启动扫描', 'error')
  } catch {
    showToast('扫描请求失败', 'error')
  } finally {
    startingScan.value = false
  }
}

async function stopScan() {
  try {
    const res = await props.api.post('plugin/SequelCalendar/stop', {})
    showToast(res?.message || '停止请求未确认', res?.success ? 'info' : 'error')
    schedule(500)
  } catch { showToast('停止请求失败', 'error') }
}

async function syncSubscribes() {
  syncingSubs.value = true
  try {
    const res = await props.api.post('plugin/SequelCalendar/sync_subscribes', {})
    if (!res?.success) return showToast(res?.message || '同步失败', 'error')
    showToast(res.message || '已同步订阅状态', 'success')
    showFilterPop.value = false
    await refresh()
  } catch { showToast('同步失败', 'error') } finally {
    syncingSubs.value = false
  }
}

async function clearLogs() {
  try {
    const res = await props.api.post('plugin/SequelCalendar/logs/clear', {})
    if (res?.success) await fetchLogs()
    else showToast('清空日志失败', 'error')
  } catch { showToast('清空日志失败', 'error') }
  showToast('日志已清空', 'info')
}



// ==================== 宿主弹窗无抖动布局、1:1 拖动与自由缩放 ====================
let hostDialog, restoreCard, restorePosition
let savedWindow = null
let pinnedRect = null, preMaxState = null, dragStart = null, resizeStart = null
let restoreBody
const rootHeightPx = ref(0)
const rootInlineStyle = computed(() => ({ height: rootHeightPx.value + 'px' }))
try { savedWindow = JSON.parse(localStorage.getItem('sc_win_size')) } catch {}
const clampPinnedRect = rect => fitWindow(rect, innerWidth, innerHeight)
let lastWidth = 0
function applyHostGeometry() {
  const wide = innerWidth > 760
  if (!wide) {
    isMaximized.value = false
    pinnedRect = preMaxState = null
  }
  if (pinnedRect) pinnedRect = clampPinnedRect(pinnedRect)
  const size = isMaximized.value
    ? clampPinnedRect({ left: 24, top: 30, w: innerWidth, h: innerHeight })
    : pinnedRect || windowSize(savedWindow, innerWidth, innerHeight)
  if (hostDialog && (pinnedRect || isMaximized.value)) {
    Object.assign(hostDialog.style, { position: 'fixed', margin: '0px', left: size.left + 'px', top: size.top + 'px' })
  } else restorePosition?.()
  rootHeightPx.value = size.h
  if (size.w !== lastWidth) {
    lastWidth = size.w
    emit('layout', { maxWidth: size.w + 'px' })
  }
}
// Sync with the host during setup, before Vue's first paint.
applyHostGeometry()

function pinDialogToFixed() {
  if (!hostDialog || !rootEl.value || resizeStart || dragStart) return false
  if (!pinnedRect) {
    const { left, top } = hostDialog.getBoundingClientRect()
    pinnedRect = clampPinnedRect({ left, top, w: lastWidth, h: rootHeightPx.value })
    applyHostGeometry()
  }
  return true
}

function lockBodyDrag(cursor) {
  restoreBody = protectStyles(document.body, ['user-select', 'cursor'])
  document.body.style.userSelect = 'none'
  document.body.style.cursor = cursor
}

function unlockBodyDrag() {
  restoreBody?.()
  restoreBody = null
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
    top: pinnedRect.top,
    w: pinnedRect.w,
    h: pinnedRect.h,
  }
  const curMap = { n: 'ns-resize', e: 'ew-resize', w: 'ew-resize', s: 'ns-resize', se: 'nwse-resize' }
  lockBodyDrag(curMap[dir] || 'nwse-resize')
  window.addEventListener('mousemove', onResizeMove)
  window.addEventListener('mouseup', onResizeEnd)
  window.addEventListener('blur', onResizeEnd)
}

function onResizeMove(e) {
  if (!resizeStart || !pinnedRect) return
  const dx = e.clientX - resizeStart.mx
  const dy = e.clientY - resizeStart.my
  pinnedRect = resizeWindow(resizeStart, dx, dy, innerWidth, innerHeight)
  savedWindow = { w: pinnedRect.w, h: pinnedRect.h }
  applyHostGeometry()
}

function onResizeEnd() {
  if (!resizeStart) return
  resizeStart = null
  unlockBodyDrag()
  window.removeEventListener('mousemove', onResizeMove)
  window.removeEventListener('mouseup', onResizeEnd)
  window.removeEventListener('blur', onResizeEnd)
  if (savedWindow) {
    try { localStorage.setItem('sc_win_size', JSON.stringify(savedWindow)) } catch {}
  }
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
  onDragEnd()
  onResizeEnd()
  applyHostGeometry()
}

function onKeyDown(e) {
  if (settingsOpen.value) {
    if (e.key === 'Escape') {
      e.stopImmediatePropagation()
      e.preventDefault()
      if (calendarMounted.value) returnToCalendar()
      else if (!settingsPanel.value?.saving) emit('close')
    }
    return
  }
  if (e.key === 'Tab' && dialog.value) {
    const nodes = [...dialog.value.querySelectorAll('a, button:not(:disabled)')]
    if (!nodes.length) return
    const first = nodes[0], last = nodes[nodes.length - 1]
    if (e.shiftKey && [first, dialog.value].includes(e.target) || !e.shiftKey && e.target === last) {
      e.preventDefault()
      const target = e.shiftKey ? last : first
      target.focus()
    }
  }
  if (e.key !== 'Escape') return
  if (detailItem.value) {
    e.stopImmediatePropagation()
    e.preventDefault()
    detailItem.value = null
  } else if (showFilterPop.value) {
    e.stopImmediatePropagation()
    e.preventDefault()
    showFilterPop.value = false
  }
}

function onVisibility() {
  if (document.hidden) { clearTimeout(pollTimer); persistView() }
  else schedule(0)
}

function onOutsidePress(event) {
  if (showFilterPop.value && !event.target.closest?.('.sc-pop-anchor')) showFilterPop.value = false
}

onMounted(() => {
  document.addEventListener('pointerdown', onOutsidePress, true)
  hostDialog = rootEl.value?.closest('.v-overlay__content') || null
  restorePosition = protectStyles(hostDialog, ['position', 'margin-top', 'margin-bottom', 'margin-left', 'margin-right', 'top', 'left'])
  restoreCard = lockHost(rootEl.value)
  window.addEventListener('resize', onViewportResize)
  window.addEventListener('keydown', onKeyDown, true)
  document.addEventListener('visibilitychange', onVisibility)
  window.addEventListener('pagehide', persistView)
  if (calendarMounted.value) refresh()
})
onUnmounted(() => {
  disposed = true
  document.removeEventListener('pointerdown', onOutsidePress, true)
  railObserver?.disconnect()
  onDragEnd()
  onResizeEnd()
  restorePosition?.()
  restoreCard?.()
  window.removeEventListener('resize', onViewportResize)
  window.removeEventListener('keydown', onKeyDown, true)
  document.removeEventListener('visibilitychange', onVisibility)
  window.removeEventListener('pagehide', persistView)
  clearTimeout(pollTimer)
  if (toastTimer) clearTimeout(toastTimer)
})
</script>

<style scoped src="./theme.css"></style>
<style scoped>
.sc-root { display: flex; flex-direction: column; position: relative; min-height: 0; container-type: size; overflow: hidden; padding: 0 18px 9px }
.sc-calendar-layer { display:flex; flex-direction:column; flex:1; min-height:0 }
.sc-calendar-layer[inert] { visibility:hidden; pointer-events:none }
.sc-header, .sc-brand, .sc-seg, .sc-seg-btn, .sc-actions, .sc-toolbar, .sc-toolbar-right,
.sc-sub-seg, .sc-sub-btn, .sc-lib-scroll, .sc-lib-pill, .sc-status-pill, .sc-search,
.sc-logs-bar, .sc-logs-title, .sc-logs-ops, .sc-progress-meta, .sc-modal-actions {
  display: flex; align-items: center; gap: 7px; white-space: nowrap
}
.sc-header {
  display: grid; grid-template-columns: minmax(0,1fr) auto minmax(0,1fr); gap: 12px; min-height: 60px;
  flex: none; cursor: grab; user-select: none; border-bottom: 1px solid var(--line)
}
.sc-header.dragging { cursor: grabbing }
.sc-title { font-size: 17px; font-weight: 650; letter-spacing: .02em }
.sc-brand { gap: 8px; min-width: 0 }
.sc-ver { font-size: 10px; color: var(--hint) !important; padding: 1px 0; font-variant-numeric: tabular-nums }
.sc-ver:hover { color: var(--violet) !important }
.sc-status-pill { font-size: 10.5px; color: var(--hint); background: #0a09113b; border: 1px solid var(--line); padding: 4px 9px; border-radius: 20px; gap: 5px; font-variant-numeric: tabular-nums }
.sc-cov-tag { color: var(--violet) }
.sc-status-dot,.sc-live-dot,.sc-ico-live,.sc-filter-dot { display: inline-block; flex: none; width: 6px; height: 6px; border-radius: 50%; background: #68d4b1; box-shadow: 0 0 8px #70efcb44 }
.sc-status-dot.busy,.sc-live-dot:not(.idle),.sc-ico-live { animation: pulse 1.8s ease-in-out infinite }
.sc-live-dot.idle { background: #8b869c; box-shadow: none }
.sc-seg,.sc-sub-seg { padding: 3px; gap: 2px; border-radius: 12px; background: #09081065; border: 1px solid #ffffff0d; box-shadow: inset 0 1px 3px #0002 }
.sc-seg-btn,.sc-sub-btn,.sc-lib-pill,.sc-pop-pill,.sc-presets button {
  padding: 0 13px; height: 30px; justify-content: center; font-size: 13px;
  color: var(--hint) !important; border-radius: 9px; transition: color .15s,background-color .15s
}
.sc-seg-btn:hover,.sc-lib-pill:hover,.sc-sub-btn:hover,.sc-pop-pill:hover,.sc-presets button:hover { color: white !important; background-color: var(--wash) }
.sc-seg-btn.active {
  color: #f9f6ff !important; background: linear-gradient(165deg,#373345,#2c283a);
  box-shadow: inset 0 0 0 1px #e2d4ff17,inset 0 1px 0 #fff1,0 2px 5px #0003; font-weight: 600
}
.sc-seg-num,.sc-sub-cnt,.sc-sup { font: 500 11px/1.3 "Segoe UI",sans-serif; font-variant-numeric: tabular-nums; opacity: .76; vertical-align: baseline }
.active .sc-seg-num,.active .sc-sub-cnt,.active .sc-sup { color: var(--violet); opacity: 1 }
.sc-actions { justify-self: end; gap: 3px }
.sc-actions .sc-btn { margin-right: 6px }
.sc-ico-badge,.sc-ico-live,.sc-filter-dot { position: absolute; top: 1px; right: 0 }
.sc-ico-badge { background: #514268; color: #f7f1ff; padding: 0 3px; min-width: 14px; font-size: 10px; line-height: 14px; border-radius: 6px }
.sc-progress-strip { flex: none; padding-top: 8px }
.sc-progress-meta { font-size: 12px; color: var(--hint) }
.sc-progress-stage { overflow: hidden; text-overflow: ellipsis }
.sc-progress-pct { margin-left: auto; font-variant-numeric: tabular-nums }
.sc-link-btn,.sc-pop-reset { color: var(--violet) !important }
.sc-progress-track { background: #fff1; height: 2px; margin-top: 6px }
.sc-progress-fill { height: 100%; background: linear-gradient(90deg,#7261bf,#d7c3ff); transition: width .3s }
.sc-spin { animation: spin 1s linear infinite }
@keyframes spin { to { transform: rotate(360deg) } }
@keyframes pulse { 50% { opacity: .4 } }

.sc-calendar-body,.sc-logs-wrap { display: flex; flex-direction: column; flex: 1; min-height: 0 }
.sc-toolbar { height: 52px; gap: 13px; flex: none }
.sc-lib-scroll { overflow-x: auto; scrollbar-width: none; overscroll-behavior-x: contain; min-width: 0; flex: 1; gap: 2px; mask-image: linear-gradient(90deg,var(--left,#000),black 22px,black calc(100% - 22px),var(--right,#000)) }
.sc-lib-scroll::-webkit-scrollbar { display: none }
.sc-lib-scroll.more-left { --left: transparent }
.sc-lib-scroll.more-right { --right: transparent }
.sc-lib-pill { font-size: 12.5px; padding: 0 9px; gap: 5px; border-radius: 15px; flex: none }
.sc-lib-pill.zero { opacity: .56 }
.sc-lib-pill.active { background: #b8a2ff17; color: #e0d6ff !important; box-shadow: inset 0 0 0 1px #c1a6ff35 }
.sc-toolbar-right { gap: 9px; flex: none }
.sc-sub-seg { padding: 2px; border-radius: 9px; background: #ffffff08 }
.sc-sub-btn,.sc-presets button,.sc-pop-pill { height: 26px; gap: 5px; font-size: 12px; padding: 0 9px; border-radius: 7px }
.sc-sub-btn.active,.sc-pop-pill.active,.sc-presets button[aria-pressed=true],.sc-active-chip { background: #c4abff1c; color: var(--violet) !important }
.sc-active-chip { font-size: 11px; padding: 4px 7px; border-radius: 6px; max-width: 132px; overflow: hidden; text-overflow: ellipsis }
.sc-search { width: 130px; height: 30px; padding: 0 9px; border: 1px solid var(--line); background: #0b0a123b; border-radius: 9px; color: var(--hint); transition: width .2s ease,border-color .16s }
.sc-search.expanded { width: 192px; border-color: #bea5ff6b }
.sc-search-input,.sc-sort-select,.sc-pop-num { font-size: 12px; color: var(--ink); outline: none; border: 0; background: transparent; min-width: 0 }
.sc-search-input { flex: 1; width: 0; outline: none !important }
.sc-search-input::placeholder { color: #9791a5 }
.sc-search-clear { display: grid; place-items: center }
.sc-sort-select { color: var(--hint); padding: 5px 2px; width: 78px; appearance: auto }
.sc-sort-select option { background: var(--pane) }
.sc-pop-anchor { position: relative }
.sc-filter-btn,.sc-modal-close { width: 31px; height: 31px; position: relative; display: grid; place-items: center; border-radius: 9px; background: var(--wash) !important }
.sc-filter-btn:hover,.sc-filter-btn.active { color: var(--violet); background: #bd9aff22 !important }
.sc-filter-dot { background: var(--lilac) }
.sc-popover {
  z-index: 8; position: absolute; right: 0; top: calc(100% + 7px); width: min(295px,80vw);
  border-radius: 17px; border: 1px solid #e2d8ff29; padding: 17px; max-height: min(58dvh,calc(100cqh - 145px)); overflow: auto;
  background: linear-gradient(157deg,#2d293bf7,#1c1a25fa); box-shadow: inset 0 1px 0 #fff1,0 14px 44px #0008;
  backdrop-filter: blur(18px); overscroll-behavior: contain
}
.sc-pop-head,.sc-pop-label,.sc-pop-pills,.sc-presets { display: flex; gap: 6px; justify-content: space-between; align-items: center }
.sc-pop-head { font-size: 15px; font-weight: 600 }
.sc-pop-row { margin-top: 16px }
.sc-pop-label,.sc-pop-tip,.sc-pop-reset { font-size: 12px; color: var(--hint); margin-bottom: 7px }
.sc-pop-val { color: var(--violet); font-variant-numeric: tabular-nums }
.sc-pop-pill,.sc-presets button { flex: 1; background-color: var(--wash) }
.sc-slider { appearance: none; display: block; width: 100%; height: 4px; border-radius: 8px; margin: 16px 0; background: linear-gradient(90deg,var(--lilac) var(--score),#ffffff17 var(--score)); cursor: pointer }
.sc-slider::-webkit-slider-thumb { appearance: none; width: 14px; height: 14px; background: #dfd4ff; border-radius: 50%; box-shadow: 0 0 0 4px #bb9bff30 }
.sc-slider::-moz-range-thumb { width: 14px; height: 14px; border-radius: 50%; background: #dfd4ff }
.sc-pop-num { width: 100%; padding: 7px 10px; background: #0002; border: 1px solid var(--line); border-radius: 8px }
.sc-pop-tip { margin: 8px 0 15px; font-size: 11px }
.sc-pop-foot { border-top: 1px solid var(--line); padding-top: 12px }
.sc-pop-sync { width: 100% }
.sc-results { position: relative; min-height: 0; flex: 1; overflow: hidden auto; overscroll-behavior: contain; scrollbar-gutter: stable; padding: 0 6px 12px 2px; margin-right: -9px }
.sc-results.locked { overflow: hidden }
.sc-muted-bar { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin: 10px 0 }
.sc-sync-warn { margin: 8px 12px 0; padding: 7px 11px; border-radius: 9px; background: #6b4b2b55; border: 1px solid #d9a85a66; color: #f1cf9b; font-size: 12px }
.sc-muted-chip,.sc-bench-btn { background: var(--wash); color: var(--violet); border-radius: 9px; padding: 6px 12px }
.sc-bench-bar { padding: 18px 0; text-align: center }
.sc-bench-btn { padding: 11px 19px }
.sc-bench-btn:hover,.sc-muted-chip:hover { background: #ad93ff22 }
.sc-empty { flex: 1; text-align: center; padding: clamp(20px,10vh,104px) 18px }
.sc-empty-art { width: 132px; color: var(--violet); margin-bottom: 13px }
.sc-empty-ico { color: var(--violet); margin: 10px }
.sc-empty-title { font-weight: 600; font-size: 16px }
.sc-empty-sub,.sc-muted { color: var(--hint); font-size: 12px; margin-top: 6px }
.sc-mt12 { margin-top: 12px }
.sc-skel-grid { display: grid; grid-template-columns: repeat(auto-fill,minmax(min(146px,45%),1fr)); gap: 20px 16px; margin-top: 48px; position: relative; overflow: hidden }
.sc-skel-grid::after { content: ''; position: absolute; inset: 0; background: linear-gradient(105deg,transparent 35%,#eeeaff08 50%,transparent 65%); animation: shimmer 2.1s ease-in-out infinite; pointer-events: none }
.sc-skel-poster,.sc-skel-line { border-radius: 11px; background: #ece6ff0c }
.sc-skel-poster { aspect-ratio: 2/3 }
.sc-skel-line { height: 11px; margin: 10px 0 0 }
.w80 { width: 80% }
.w50 { width: 50%; opacity: .68 }
@keyframes shimmer { from { transform: translateX(-80%) } to { transform: translateX(80%) } }

.sc-logs-wrap { margin: 14px 0 6px; border-radius: 14px; overflow: hidden; border: 1px solid var(--line); background: #0e0e15 }
.sc-logs-bar { background: linear-gradient(120deg,#242332,#1b1a24); padding: 10px 16px; justify-content: space-between; border-bottom: 1px solid var(--line) }
.sc-logs-title { font-size: 14px; font-weight: 600 }
.sc-muted { font-weight: 400; margin: 0 4px }
.sc-log-console { padding: 8px 16px; overflow: auto; overscroll-behavior: contain; font: 12px/1.75 Consolas,monospace }
.sc-log-line { display: grid; grid-template-columns: auto 68px 1fr; align-items: start; gap: 14px; padding: 8px 3px; border-bottom: 1px solid #ffffff09; --level: #a39be1 }
.sc-log-line[data-level=SUCCESS] { --level: #73dcbd }
.sc-log-line[data-level=WARN] { --level: #f5c77f }
.sc-log-line[data-level=ERROR] { --level: #ff8da1 }
.sc-log-line:hover { background: #ffffff04 }
.sc-log-ts { color: #9894a9; font-variant-numeric: tabular-nums }
.sc-log-lvl { border-left: 2px solid; padding-left: 9px; color: var(--level); font-size: 11px; font-weight: 600 }
.sc-log-msg { overflow-wrap: anywhere; color: #d5d3df; white-space: pre-wrap }
.sc-log-line:is([data-level=ERROR],[data-level=WARN]) .sc-log-msg { color: var(--level) }

.sc-modal-mask {
  position:absolute; inset:0; z-index:2600; background:#080710be; backdrop-filter:blur(8px);
  display:grid; grid-template: minmax(0,1fr) / minmax(0,1fr); place-items:center; padding:clamp(6px,1.6cqw,20px); overscroll-behavior:contain
}
.sc-modal {
  width:min(930px,100%); height:min(550px,100%); max-height:100%; display:flex; flex-direction:column; position:relative;
  border-radius:21px; overflow:hidden; border:1px solid #ffffff24; background:#181721;
  box-shadow:0 25px 92px #0009; outline:none !important
}
.sc-modal.with-series { height:min(760px,100%) }
.sc-modal-close { position:absolute; top:12px; right:12px; border-radius:50%; z-index:1; background:#100f18b8 !important; border:1px solid var(--line) }
.sc-modal-close:hover { color:var(--violet) }
.sc-modal-actions { padding:15px 36px; border-top:1px solid var(--line); gap:9px; flex-wrap:wrap; background:#1e1c28; flex:none }
.sc-modal-actions .sc-btn { min-height:36px; max-width:100%; white-space:normal; overflow-wrap:anywhere; height:auto; padding-block:7px }
.sc-modal-actions .sc-btn[title] { margin-left:auto; text-overflow:ellipsis; overflow:hidden; white-space:nowrap; display:block }
.sc-modal-done { color:#86dbc3 }
@container (max-width:660px) {
  .sc-modal-actions { padding:10px; gap:6px }
  .sc-modal-actions .sc-btn { font-size:12px; padding:5px 8px; min-height:31px }
  .sc-modal-actions .sc-btn[title] { margin-left:0 }
}
.sc-toast { position: absolute; bottom: 26px; left: 50%; transform: translateX(-50%); z-index: 2700; background: #2b2839; padding: 10px 18px; border-radius: 12px; box-shadow: 0 8px 30px #0005; border: 1px solid #ffffff21; pointer-events: none }
.toast-error { color: #ffabb5 }
.toast-success { color: #a2f0cf }
.sc-fade-enter-active,.sc-fade-leave-active { transition: opacity .16s }
.sc-fade-enter-from,.sc-fade-leave-to { opacity: 0 }
[class^=sc-resize-] { position: absolute; z-index: 9; user-select: none }
.sc-resize-e,.sc-resize-w { top: 10px; bottom: 14px; width: 6px; cursor: ew-resize }
.sc-resize-w { left: 0 }
.sc-resize-e { right: 0 }
.sc-resize-s,.sc-resize-n { left: 12px; right: 15px; height: 6px; cursor: ns-resize }
.sc-resize-n { top: 0 }
.sc-resize-s { bottom: 0 }
.sc-resize-handle { right: 0; bottom: 0; height: 17px; width: 17px; cursor: nwse-resize; opacity: .36; transition: opacity .16s; background: linear-gradient(135deg,transparent 38%,#d1bcff 40% 44%,transparent 46% 55%,#d1bcff 56% 60%,transparent 61%) }
.sc-resize-handle:hover { opacity: 1; filter: drop-shadow(0 0 4px #ac95ff) }

@container (max-width: 1190px) {
  .sc-status-pill { font-size: 10px }
  .sc-header { display: flex; justify-content: space-between }
  .sc-seg-btn { padding: 0 10px }
  .sc-active-chip { display: none }
}
@container (max-width: 1010px) {
  .sc-status-pill,.sc-mark { display: none }
  .sc-actions { gap: 0 }
  .sc-header { gap: 5px }
  .sc-ver { font-size: 9px }
  .sc-seg-btn { padding: 0 7px; gap: 4px; font-size: 12px }
  .sc-title { font-size: 15px }
  .sc-search { width: 82px }
  .sc-search.expanded { width: 135px }
  .sc-sub-btn { padding: 0 6px }
}
@container (max-width: 719px) {
  .sc-ver { display: none }
  .sc-header { display: grid; grid-template-columns: 1fr auto; padding: 9px 0; gap: 8px }
  .sc-actions { grid-column: 2; grid-row: 1 }
  .sc-seg { grid-column: span 2; width: 100%; overflow-x: auto }
  .sc-seg-btn { flex: 1 }
  .sc-toolbar { height: auto; padding: 7px 0; flex-direction: column; align-items: stretch; gap: 6px }
  .sc-lib-scroll { flex: none; height: 31px }
  .sc-toolbar-right { justify-content: flex-end; gap: 4px }
  .sc-sub-seg { min-width: 0; overflow: auto; margin-right: auto; scrollbar-width: none }
  .sc-search { width: 78px }
  .sc-search.expanded { width: 106px }
  .sc-log-line { grid-template-columns: auto 1fr; gap: 4px; font-size: 11px }
  .sc-log-msg { grid-column: span 2 }
  .sc-muted,.sc-logs-ops .sc-btn i { display: none }
}
@container (max-width: 430px) {
  .sc-actions .sc-btn { padding: 0 8px }
  .sc-actions .sc-btn span,.sc-seg-num { display: none }
  .sc-sort-select { width: 69px }
  .sc-actions .sc-icon-btn { width: 27px }
  .sc-search { width: 53px }
  .sc-sub-btn { padding: 0 4px }
  .sc-sub-cnt { display:none }
  .sc-search.expanded { width:90px }
  .sc-toolbar-right:has(.sc-search.expanded) .sc-active-chip { display:none }
}
@container (max-width:345px) {
  .sc-actions .sc-icon-btn:nth-last-child(2),.sc-brand .sc-mark { display:none }
  .sc-toolbar-right .sc-active-chip { display:none }
  .sc-toolbar-right .sc-search.expanded { width:76px }
}
/* Keep every release scope reachable without shrinking the library rail. */
.sc-premiere-tabs .sc-sub-btn { white-space: nowrap; flex-shrink: 0 }
.sc-premiere-tabs .sc-sub-btn:focus-visible { outline: 1px solid var(--violet); outline-offset: -1px }
@container (max-width: 1150px) {
  .sc-toolbar.has-premieres { height: auto; flex-direction: column; align-items: stretch; padding: 6px 0; gap: 5px }
  .has-premieres .sc-lib-scroll { height: 30px; flex: none }
  .has-premieres .sc-toolbar-right { gap: 6px; justify-content: flex-end }
  .has-premieres .sc-premiere-tabs { margin-right: auto; overflow-x: auto; min-width: 0; scrollbar-width: none }
}
@container (max-width: 810px) {
  .has-premieres .sc-toolbar-right { flex-wrap: wrap; row-gap: 6px }
  .has-premieres .sc-premiere-tabs { flex: 1 1 100%; justify-content: space-between }
  .has-premieres .sc-sub-btn { justify-content: center; flex: 1 0 auto; padding: 0 3px }
  .has-premieres .sc-search { flex: 1; min-width: 45px }
}
@container (max-width: 510px) {
  .sc-premiere-tabs .sc-sub-cnt { display: none }
  .has-premieres .sc-sub-btn { font-size: 11px }
}
@media (max-width: 760px) {
  .sc-root { padding-inline: 9px }
  .sc-header { cursor: default }
  [class^=sc-resize-] { display: none }
}
</style>
