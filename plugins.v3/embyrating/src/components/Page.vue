<template>
  <div class="embyrating-page">
    <v-card variant="flat" rounded="lg" class="border">
      <!-- 顶部栏与快捷操作 -->
      <v-card-item class="pb-3">
        <template #prepend>
          <v-avatar color="primary" variant="tonal" rounded="lg" size="46">
            <v-icon icon="mdi-star-box-multiple-outline" size="26" />
          </v-avatar>
        </template>
        <v-card-title class="text-h6 font-weight-bold d-flex align-center ga-2">
          Emby 评分管理 · 双评分库
          <v-chip
            size="x-small"
            :color="currentSource === 'douban' ? 'success' : 'info'"
            variant="tonal"
          >
            当前生效：{{ currentSource === 'douban' ? '豆瓣评分' : 'TMDB 评分' }}
          </v-chip>
        </v-card-title>
        <v-card-subtitle>
          纯 Emby API 写入，本地持久化保存 TMDB 与豆瓣双份数据，支持一键切源与增量补新片
        </v-card-subtitle>

        <template #append>
          <div class="d-flex flex-wrap ga-2">
            <v-btn
              size="small"
              color="info"
              :variant="currentSource === 'tmdb' ? 'flat' : 'tonal'"
              prepend-icon="mdi-movie-open-star-outline"
              :disabled="task.running || switching"
              @click="switchSource('tmdb')"
            >
              切到 TMDB
            </v-btn>
            <v-btn
              size="small"
              color="success"
              :variant="currentSource === 'douban' ? 'flat' : 'tonal'"
              prepend-icon="mdi-star-circle"
              :disabled="task.running || switching"
              @click="switchSource('douban')"
            >
              切到豆瓣
            </v-btn>
            <v-btn
              size="small"
              color="primary"
              variant="tonal"
              prepend-icon="mdi-sync"
              :disabled="task.running || switching"
              @click="syncNewOnly"
            >
              增量同步新片
            </v-btn>
            <v-btn
              v-if="task.running"
              size="small"
              color="error"
              variant="tonal"
              prepend-icon="mdi-stop-circle-outline"
              @click="stopTask"
            >
              停止任务
            </v-btn>
            <v-btn
              size="small"
              variant="tonal"
              prepend-icon="mdi-cog-outline"
              @click="emit('switch')"
            >
              配置
            </v-btn>
            <v-btn
              size="small"
              variant="text"
              icon="mdi-refresh"
              :loading="loadingStatus"
              @click="refreshAll"
            />
            <v-btn
              size="small"
              variant="text"
              icon="mdi-close"
              @click="emit('close')"
            />
          </div>
        </template>
      </v-card-item>

      <v-divider />

      <v-card-text class="pa-4">
        <v-alert
          v-if="error"
          type="error"
          variant="tonal"
          closable
          class="mb-3"
          @click:close="error = null"
        >
          {{ error }}
        </v-alert>
        <v-alert
          v-if="notice"
          type="info"
          variant="tonal"
          closable
          class="mb-3"
          @click:close="notice = null"
        >
          {{ notice }}
        </v-alert>

        <!-- 实时任务进度条 -->
        <v-card
          v-if="task.running || (task.message && task.message !== '就绪')"
          variant="outlined"
          rounded="lg"
          class="mb-4 pa-3"
        >
          <div class="d-flex flex-wrap align-center justify-space-between ga-2 mb-2">
            <div class="text-body-2 font-weight-medium d-flex align-center ga-2">
              <v-icon
                :icon="task.running ? 'mdi-loading' : 'mdi-check-circle-outline'"
                :color="task.running ? 'primary' : 'success'"
                :class="task.running ? 'spin-icon' : ''"
                size="18"
              />
              <span>{{ task.message }}</span>
              <span v-if="task.running && task.current_title" class="text-medium-emphasis">
                （当前：{{ task.current_title }}）
              </span>
            </div>
            <div class="text-caption text-medium-emphasis">
              进度 {{ task.processed }}/{{ task.total }} · 新增 {{ task.new_items }} · 更新 {{ task.updated }} · 跳过 {{ task.skipped }} · 失败 {{ task.failed }}
            </div>
          </div>
          <v-progress-linear
            v-if="task.running"
            :indeterminate="task.total === 0"
            :model-value="task.total > 0 ? Math.round((task.processed / task.total) * 100) : 0"
            color="primary"
            rounded
            height="6"
          />
        </v-card>

        <!-- 统计概览卡片 -->
        <v-row dense class="mb-4">
          <v-col cols="12" sm="6" md="3">
            <v-card variant="outlined" rounded="lg" class="pa-3 h-100">
              <div class="text-caption text-medium-emphasis">收录影片总数</div>
              <div class="text-h5 font-weight-bold my-1">{{ stats.total }}</div>
              <div class="text-caption text-medium-emphasis">
                电影 {{ stats.movies }} · 剧集 {{ stats.tvs }}
              </div>
            </v-card>
          </v-col>
          <v-col cols="12" sm="6" md="3">
            <v-card variant="outlined" rounded="lg" class="pa-3 h-100">
              <div class="text-caption text-medium-emphasis">TMDB 评分库</div>
              <div class="text-h5 font-weight-bold text-info my-1">{{ stats.tmdb_count }}</div>
              <div class="text-caption text-medium-emphasis">
                当前使用 TMDB：{{ stats.active_tmdb }} 部
              </div>
            </v-card>
          </v-col>
          <v-col cols="12" sm="6" md="3">
            <v-card variant="outlined" rounded="lg" class="pa-3 h-100">
              <div class="text-caption text-medium-emphasis">豆瓣评分库</div>
              <div class="text-h5 font-weight-bold text-success my-1">{{ stats.douban_count }}</div>
              <div class="text-caption text-medium-emphasis">
                当前使用豆瓣：{{ stats.active_douban }} 部
              </div>
            </v-card>
          </v-col>
          <v-col cols="12" sm="6" md="3">
            <v-card variant="outlined" rounded="lg" class="pa-3 h-100">
              <div class="text-caption text-medium-emphasis">豆瓣补查状态</div>
              <div class="text-h5 font-weight-bold text-warning my-1">{{ stats.douban_pending }}</div>
              <div class="text-caption text-medium-emphasis">
                待查 {{ stats.douban_pending }} · 暂无评分 {{ stats.douban_not_found }}
              </div>
            </v-card>
          </v-col>
        </v-row>

        <!-- 双页签：双评分库 / 变更历史 -->
        <v-tabs v-model="activeTab" color="primary" density="comfortable" class="mb-3">
          <v-tab value="ratings" prepend-icon="mdi-table-star">
            双评分库 ({{ ratingsTotal }})
          </v-tab>
          <v-tab value="history" prepend-icon="mdi-history">
            变更历史 ({{ historyTotal }})
          </v-tab>
        </v-tabs>

        <v-window v-model="activeTab">
          <!-- Tab 1: 双评分库 -->
          <v-window-item value="ratings">
            <v-row dense class="mb-3">
              <v-col cols="12" md="4">
                <v-text-field
                  v-model="filters.search"
                  label="搜索标题 / IMDb / 豆瓣 ID"
                  variant="outlined"
                  density="compact"
                  clearable
                  hide-details
                  prepend-inner-icon="mdi-magnify"
                  @keyup.enter="searchRatings"
                />
              </v-col>
              <v-col cols="6" md="3">
                <v-select
                  v-model="filters.library"
                  :items="libraryFilterOptions"
                  label="媒体库"
                  variant="outlined"
                  density="compact"
                  clearable
                  hide-details
                  @update:model-value="searchRatings"
                />
              </v-col>
              <v-col cols="6" md="2">
                <v-select
                  v-model="filters.media_type"
                  :items="mediaTypeOptions"
                  label="类型"
                  variant="outlined"
                  density="compact"
                  clearable
                  hide-details
                  @update:model-value="searchRatings"
                />
              </v-col>
              <v-col cols="8" md="2">
                <v-select
                  v-model="filters.douban_status"
                  :items="doubanStatusOptions"
                  label="豆瓣状态"
                  variant="outlined"
                  density="compact"
                  clearable
                  hide-details
                  @update:model-value="searchRatings"
                />
              </v-col>
              <v-col cols="4" md="1">
                <v-btn
                  block
                  color="primary"
                  variant="tonal"
                  height="40"
                  @click="searchRatings"
                >
                  筛选
                </v-btn>
              </v-col>
            </v-row>

            <v-progress-linear v-if="loadingRatings" indeterminate color="primary" class="mb-2" />

            <div v-if="!loadingRatings && ratingRows.length === 0" class="text-center py-8 text-medium-emphasis">
              暂无本地评分记录。请先在「配置」页勾选 Emby 媒体库，并点击上方「切到 TMDB / 切到豆瓣 / 增量同步新片」。
            </div>

            <v-list v-else lines="two" class="bg-transparent pa-0">
              <v-list-item
                v-for="row in ratingRows"
                :key="`${row.emby_server}-${row.item_id}`"
                class="border rounded-lg mb-2 px-3 py-2"
              >
                <template #title>
                  <div class="d-flex flex-wrap align-center ga-2">
                    <span class="font-weight-medium">{{ row.title }}</span>
                    <span v-if="row.year" class="text-caption text-medium-emphasis">({{ row.year }})</span>
                    <v-chip size="x-small" variant="tonal" color="secondary">
                      {{ row.media_type === 'TV' ? '剧集' : '电影' }}
                    </v-chip>
                    <v-chip v-if="row.library_name" size="x-small" variant="outlined">
                      {{ row.library_name }}
                    </v-chip>
                  </div>
                </template>
                <template #subtitle>
                  <div class="d-flex flex-wrap align-center ga-3 mt-1 text-caption">
                    <span v-if="row.imdb_id">IMDb: {{ row.imdb_id }}</span>
                    <span v-if="row.tmdb_id">TMDB: {{ row.tmdb_id }}</span>
                    <span v-if="row.douban_id">豆瓣 ID: {{ row.douban_id }}</span>
                    <span>Emby 当前: {{ row.last_applied_rating ?? '-' }}</span>
                  </div>
                </template>
                <template #append>
                  <div class="d-flex flex-wrap align-center ga-2">
                    <v-chip size="small" color="info" variant="tonal">
                      TMDB: {{ row.tmdb_rating ?? '-' }}
                    </v-chip>
                    <v-chip
                      size="small"
                      :color="row.douban_rating ? 'success' : (row.douban_status === 'not_found' ? 'grey' : 'warning')"
                      variant="tonal"
                    >
                      豆瓣: {{ row.douban_rating ?? (row.douban_status === 'not_found' ? '暂无' : '待查') }}
                    </v-chip>
                    <v-chip
                      size="x-small"
                      :color="row.active_source === 'douban' ? 'success' : 'info'"
                      variant="flat"
                    >
                      {{ row.active_source === 'douban' ? '正用豆瓣' : '正用TMDB' }}
                    </v-chip>
                  </div>
                </template>
              </v-list-item>
            </v-list>

            <div class="d-flex align-center justify-space-between mt-3">
              <div class="text-caption text-medium-emphasis">
                第 {{ ratingsPage }} 页 · 共 {{ ratingsTotal }} 条
              </div>
              <div class="d-flex ga-2">
                <v-btn
                  size="small"
                  variant="tonal"
                  :disabled="ratingsOffset === 0"
                  @click="prevRatingsPage"
                >
                  上一页
                </v-btn>
                <v-btn
                  size="small"
                  variant="tonal"
                  :disabled="!ratingsHasMore"
                  @click="nextRatingsPage"
                >
                  下一页
                </v-btn>
              </div>
            </div>
          </v-window-item>

          <!-- Tab 2: 变更历史 -->
          <v-window-item value="history">
            <div class="d-flex justify-end ga-2 mb-3">
              <v-btn
                size="small"
                variant="tonal"
                prepend-icon="mdi-download"
                :disabled="historyRows.length === 0"
                @click="exportHistoryJson"
              >
                导出当前页 JSON
              </v-btn>
              <v-btn
                size="small"
                color="error"
                variant="tonal"
                prepend-icon="mdi-delete-outline"
                :disabled="historyTotal === 0"
                @click="clearDialog = true"
              >
                清空历史
              </v-btn>
            </div>

            <v-progress-linear v-if="loadingHistory" indeterminate color="primary" class="mb-2" />

            <div v-if="!loadingHistory && historyRows.length === 0" class="text-center py-8 text-medium-emphasis">
              暂无评分写入历史。
            </div>

            <v-list v-else lines="two" class="bg-transparent pa-0">
              <v-list-item
                v-for="item in historyRows"
                :key="item.id || `${item.title}-${item.timestamp}`"
                class="border rounded-lg mb-2 px-3 py-2"
              >
                <template #title>
                  <div class="d-flex flex-wrap align-center ga-2">
                    <v-icon
                      :icon="item.status === 'success' ? 'mdi-check-circle' : 'mdi-alert-circle'"
                      :color="item.status === 'success' ? 'success' : 'error'"
                      size="18"
                    />
                    <span class="font-weight-medium">{{ item.title }}</span>
                    <v-chip v-if="item.library_name" size="x-small" variant="outlined">
                      {{ item.library_name }}
                    </v-chip>
                  </div>
                </template>
                <template #subtitle>
                  <div class="text-caption mt-1">
                    {{ item.description }} · {{ item.timestamp }}
                  </div>
                </template>
                <template #append>
                  <v-chip
                    size="small"
                    :color="item.rating_source === 'douban' ? 'success' : 'info'"
                    variant="tonal"
                  >
                    {{ item.rating_source === 'douban' ? '豆瓣' : 'TMDB' }}: {{ item.rating ?? '-' }}
                  </v-chip>
                </template>
              </v-list-item>
            </v-list>

            <div class="d-flex align-center justify-space-between mt-3">
              <div class="text-caption text-medium-emphasis">
                共 {{ historyTotal }} 条
              </div>
              <div class="d-flex ga-2">
                <v-btn
                  size="small"
                  variant="tonal"
                  :disabled="historyOffset === 0"
                  @click="prevHistoryPage"
                >
                  上一页
                </v-btn>
                <v-btn
                  size="small"
                  variant="tonal"
                  :disabled="!historyHasMore"
                  @click="nextHistoryPage"
                >
                  下一页
                </v-btn>
              </div>
            </div>
          </v-window-item>
        </v-window>
      </v-card-text>
    </v-card>

    <v-dialog v-model="clearDialog" max-width="400">
      <v-card rounded="lg">
        <v-card-title>确认清空历史记录？</v-card-title>
        <v-card-text>
          该操作仅清除评分变更日志，不会删除本地保存的 TMDB 与豆瓣双评分库。
        </v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn variant="text" @click="clearDialog = false">取消</v-btn>
          <v-btn color="error" variant="flat" :loading="clearing" @click="confirmClearHistory">
            确认清空
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'

const props = defineProps({
  model: { type: Object, default: () => ({}) },
  api: { type: Object, default: () => ({}) },
})

const emit = defineEmits(['action', 'switch', 'close'])

const activeTab = ref('ratings')
const loadingStatus = ref(false)
const loadingRatings = ref(false)
const loadingHistory = ref(false)
const switching = ref(false)
const clearing = ref(false)
const clearDialog = ref(false)
const error = ref(null)
const notice = ref(null)

const currentSource = ref('tmdb')
const task = ref({
  running: false,
  total: 0,
  processed: 0,
  new_items: 0,
  updated: 0,
  skipped: 0,
  failed: 0,
  current_title: '',
  message: '就绪',
})
const stats = ref({
  total: 0,
  movies: 0,
  tvs: 0,
  tmdb_count: 0,
  douban_count: 0,
  douban_pending: 0,
  douban_not_found: 0,
  active_douban: 0,
  active_tmdb: 0,
  libraries: [],
})

const filters = ref({
  search: '',
  library: null,
  media_type: null,
  douban_status: null,
})

const ratingRows = ref([])
const ratingsTotal = ref(0)
const ratingsOffset = ref(0)
const ratingsLimit = 20
const ratingsHasMore = ref(false)

const historyRows = ref([])
const historyTotal = ref(0)
const historyOffset = ref(0)
const historyLimit = 20
const historyHasMore = ref(false)

const ratingsPage = computed(() => Math.floor(ratingsOffset.value / ratingsLimit) + 1)

const libraryFilterOptions = computed(() => stats.value.libraries || [])
const mediaTypeOptions = [
  { title: '电影', value: 'MOVIE' },
  { title: '剧集', value: 'TV' },
]
const doubanStatusOptions = [
  { title: '已获取', value: 'ok' },
  { title: '待查询', value: 'pending' },
  { title: '暂无评分', value: 'not_found' },
]

let pollTimer = null

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

function ensurePolling() {
  if (task.value.running && !pollTimer) {
    pollTimer = setInterval(async () => {
      await fetchStatus()
      if (!task.value.running) {
        stopPolling()
        await fetchRatings()
        await fetchHistory()
      }
    }, 2000)
  } else if (!task.value.running) {
    stopPolling()
  }
}

async function fetchStatus() {
  loadingStatus.value = true
  try {
    const res = await props.api.get('plugin/EmbyRating/status')
    if (res && res.success && res.data) {
      if (res.data.task) task.value = res.data.task
      if (res.data.stats) stats.value = res.data.stats
      if (res.data.config?.rating_source) {
        currentSource.value = res.data.config.rating_source
      }
      ensurePolling()
    }
  } catch (err) {
    console.warn('获取状态失败:', err)
  } finally {
    loadingStatus.value = false
  }
}

async function fetchRatings() {
  loadingRatings.value = true
  try {
    const params = new URLSearchParams({
      limit: String(ratingsLimit),
      offset: String(ratingsOffset.value),
    })
    if (filters.value.search) params.set('search', filters.value.search)
    if (filters.value.library) params.set('library', filters.value.library)
    if (filters.value.media_type) params.set('media_type', filters.value.media_type)
    if (filters.value.douban_status) params.set('douban_status', filters.value.douban_status)
    const res = await props.api.get(`plugin/EmbyRating/ratings?${params.toString()}`)
    if (res && res.success) {
      ratingRows.value = res.data || []
      ratingsTotal.value = res.pagination?.total || 0
      ratingsHasMore.value = !!res.pagination?.has_more
    }
  } catch (err) {
    error.value = err?.message || '查询双评分库失败'
  } finally {
    loadingRatings.value = false
  }
}

async function fetchHistory() {
  loadingHistory.value = true
  try {
    const res = await props.api.get(
      `plugin/EmbyRating/history?limit=${historyLimit}&offset=${historyOffset.value}`
    )
    if (res && res.success) {
      historyRows.value = res.data || []
      historyTotal.value = res.pagination?.total || 0
      historyHasMore.value = !!res.pagination?.has_more
    }
  } catch (err) {
    error.value = err?.message || '读取历史记录失败'
  } finally {
    loadingHistory.value = false
  }
}

async function switchSource(source) {
  switching.value = true
  error.value = null
  notice.value = null
  try {
    const res = await props.api.post(`plugin/EmbyRating/switch?source=${encodeURIComponent(source)}`)
    if (res && res.success) {
      currentSource.value = source
      notice.value = res.message
      emit('action')
      await fetchStatus()
    } else {
      error.value = res?.message || '切换评分源失败'
    }
  } catch (err) {
    error.value = err?.message || '切换评分源失败'
  } finally {
    switching.value = false
  }
}

async function syncNewOnly() {
  switching.value = true
  error.value = null
  notice.value = null
  try {
    const res = await props.api.post('plugin/EmbyRating/sync')
    if (res && res.success) {
      notice.value = res.message
      await fetchStatus()
    } else {
      error.value = res?.message || '启动增量扫描失败'
    }
  } catch (err) {
    error.value = err?.message || '启动增量扫描失败'
  } finally {
    switching.value = false
  }
}

async function stopTask() {
  try {
    const res = await props.api.post('plugin/EmbyRating/stop')
    if (res && res.success) {
      notice.value = res.message
      await fetchStatus()
    }
  } catch (err) {
    error.value = err?.message || '停止任务失败'
  }
}

function searchRatings() {
  ratingsOffset.value = 0
  fetchRatings()
}

function prevRatingsPage() {
  ratingsOffset.value = Math.max(0, ratingsOffset.value - ratingsLimit)
  fetchRatings()
}

function nextRatingsPage() {
  if (ratingsHasMore.value) {
    ratingsOffset.value += ratingsLimit
    fetchRatings()
  }
}

function prevHistoryPage() {
  historyOffset.value = Math.max(0, historyOffset.value - historyLimit)
  fetchHistory()
}

function nextHistoryPage() {
  if (historyHasMore.value) {
    historyOffset.value += historyLimit
    fetchHistory()
  }
}

function exportHistoryJson() {
  const blob = new Blob([JSON.stringify(historyRows.value, null, 2)], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `embyrating-history-${new Date().toISOString().split('T')[0]}.json`
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

async function confirmClearHistory() {
  clearing.value = true
  try {
    const res = await props.api.delete('plugin/EmbyRating/history')
    if (res && res.success) {
      clearDialog.value = false
      historyOffset.value = 0
      await fetchHistory()
    } else {
      error.value = res?.message || '清空历史记录失败'
    }
  } catch (err) {
    error.value = err?.message || '清空历史记录失败'
  } finally {
    clearing.value = false
  }
}

async function refreshAll() {
  await Promise.all([fetchStatus(), fetchRatings(), fetchHistory()])
}

onMounted(() => {
  refreshAll()
})

onUnmounted(() => {
  stopPolling()
})
</script>

<style scoped>
.spin-icon {
  animation: embyrating-spin 1.2s linear infinite;
}
@keyframes embyrating-spin {
  from {
    transform: rotate(0deg);
  }
  to {
    transform: rotate(360deg);
  }
}
</style>
