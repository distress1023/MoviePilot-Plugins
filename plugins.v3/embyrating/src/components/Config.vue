<template>
  <div class="embyrating-config">
    <v-card variant="flat" rounded="lg" class="border">
      <v-card-item class="pb-3">
        <template #prepend>
          <v-avatar color="primary" variant="tonal" rounded="lg" size="46">
            <v-icon icon="mdi-star-settings-outline" size="26" />
          </v-avatar>
        </template>
        <v-card-title class="text-h6 font-weight-bold">
          Emby 评分管理 · 插件配置
        </v-card-title>
        <v-card-subtitle>
          Emby API 直连双评分库模式（不写 NFO、不下载图片、不动 /strm 文件）
        </v-card-subtitle>
        <template #append>
          <div class="d-flex flex-wrap ga-2">
            <v-btn
              variant="tonal"
              color="info"
              size="small"
              prepend-icon="mdi-database-eye-outline"
              @click="emit('switch')"
            >
              查看双评分库
            </v-btn>
            <v-btn
              variant="text"
              size="small"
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
          class="mb-4"
          @click:close="error = null"
        >
          {{ error }}
        </v-alert>
        <v-alert
          v-if="success"
          type="success"
          variant="tonal"
          closable
          class="mb-4"
          @click:close="success = null"
        >
          {{ success }}
        </v-alert>

        <v-alert type="info" variant="tonal" density="compact" class="mb-4">
          插件会在本地 SQLite 中分别保存每部电影/剧集的 <strong>TMDB 原分</strong> 与 <strong>豆瓣评分</strong>：切换回 TMDB 无需重爬，切换时自动扫描新增影片，豆瓣暂无评分的冷门片默认保留原 TMDB 分数不动。
        </v-alert>

        <v-progress-linear v-if="loading" indeterminate color="primary" class="mb-4" />

        <!-- 开关组 -->
        <v-card variant="outlined" rounded="lg" class="mb-4 pa-3">
          <div class="text-subtitle-2 font-weight-bold mb-2 d-flex align-center ga-2">
            <v-icon icon="mdi-toggle-switch-outline" size="18" color="primary" />
            基础开关
          </div>
          <v-row dense>
            <v-col cols="12" md="4">
              <v-switch
                v-model="config.enabled"
                label="启用插件"
                color="primary"
                inset
                density="compact"
                hide-details
              />
            </v-col>
            <v-col cols="12" md="4">
              <v-switch
                v-model="config.notify"
                label="开启汇总通知"
                color="primary"
                inset
                density="compact"
                hide-details
              />
            </v-col>
            <v-col cols="12" md="4">
              <v-switch
                v-model="config.keep_original_on_miss"
                label="无豆瓣分时保留原分"
                color="primary"
                inset
                density="compact"
                hide-details
              />
            </v-col>
          </v-row>
        </v-card>

        <!-- Emby 服务器与媒体库选择 -->
        <v-card variant="outlined" rounded="lg" class="mb-4 pa-3">
          <div class="d-flex align-center justify-space-between mb-3">
            <div class="text-subtitle-2 font-weight-bold d-flex align-center ga-2">
              <v-icon icon="mdi-television-classic" size="18" color="primary" />
              Emby 媒体库范围
            </div>
            <v-btn
              variant="text"
              size="small"
              color="primary"
              prepend-icon="mdi-refresh"
              :loading="loadingLibs"
              @click="loadLibraries(config.emby_server)"
            >
              刷新媒体库
            </v-btn>
          </div>
          <v-row dense>
            <v-col cols="12" md="4">
              <v-select
                v-model="config.emby_server"
                :items="serverOptions"
                label="Emby 服务器"
                variant="outlined"
                density="comfortable"
                hint="不选则使用首个已启用 Emby"
                persistent-hint
                @update:model-value="onServerChange"
              />
            </v-col>
            <v-col cols="12" md="8">
              <v-select
                v-model="config.libraries"
                :items="libraryOptions"
                item-title="title"
                item-value="value"
                label="管理的 Emby 媒体库（多选）"
                variant="outlined"
                density="comfortable"
                multiple
                chips
                closable-chips
                clearable
                hint="建议仅勾选正规影视库（如外语影片、华语电影、外语剧集等），未勾选任何库时不会修改任何评分"
                persistent-hint
              />
            </v-col>
          </v-row>
        </v-card>

        <!-- 评分源与豆瓣接口参数 -->
        <v-card variant="outlined" rounded="lg" class="mb-4 pa-3">
          <div class="text-subtitle-2 font-weight-bold mb-3 d-flex align-center ga-2">
            <v-icon icon="mdi-star-circle-outline" size="18" color="primary" />
            评分源与豆瓣策略
          </div>
          <v-row dense>
            <v-col cols="12" md="4">
              <v-select
                v-model="config.rating_source"
                :items="ratingSources"
                label="当前生效评分源"
                variant="outlined"
                density="comfortable"
                hint="后续可在「查看数据」页随时一键自由切换"
                persistent-hint
              />
            </v-col>
            <v-col cols="12" md="4">
              <v-text-field
                v-model.number="config.update_interval"
                type="number"
                min="1"
                max="365"
                label="豆瓣评分缓存天数"
                variant="outlined"
                density="comfortable"
                :rules="intervalRules"
                hint="有效期内切换回豆瓣直接复用本地评分库"
                persistent-hint
              />
            </v-col>
            <v-col cols="12" md="4">
              <v-text-field
                v-model.number="config.request_interval"
                type="number"
                step="0.1"
                min="0"
                max="10"
                label="豆瓣请求间隔（秒）"
                variant="outlined"
                density="comfortable"
                hint="默认 0.8 秒/次，降低连续请求触发风控概率"
                persistent-hint
              />
            </v-col>
          </v-row>
          <v-row dense class="mt-2">
            <v-col cols="12" md="4">
              <v-text-field
                v-model="config.cron"
                label="定时增量 Cron（可选）"
                placeholder="0 3 * * *"
                variant="outlined"
                density="comfortable"
                clearable
                :rules="cronRules"
                hint="支持标准 5 段表达式（含 */n、逗号、区间），留空仅手动运行"
                persistent-hint
              />
            </v-col>
            <v-col cols="12" md="8">
              <v-text-field
                v-model="config.douban_cookie"
                type="password"
                label="豆瓣 Cookie（可选兜底，默认免 Cookie 接口可留空）"
                placeholder="默认使用 MP 内置免 Cookie IMDb + Frodo 豆瓣接口，通常无需填写"
                variant="outlined"
                density="comfortable"
                clearable
                autocomplete="new-password"
                hint="仅当内置免 Cookie 接口未命中时作为网页搜索兜底使用"
                persistent-hint
              />
            </v-col>
          </v-row>
        </v-card>
      </v-card-text>

      <v-divider />

      <v-card-actions class="pa-4 d-flex flex-wrap justify-space-between ga-2">
        <v-btn
          variant="tonal"
          color="secondary"
          prepend-icon="mdi-play-circle-outline"
          :loading="running"
          :disabled="saving"
          @click="saveAndRunNow"
        >
          保存并立即同步评分
        </v-btn>
        <div class="d-flex ga-2">
          <v-btn variant="text" @click="emit('close')">关闭</v-btn>
          <v-btn
            color="primary"
            variant="flat"
            prepend-icon="mdi-content-save"
            :loading="saving"
            @click="saveConfig"
          >
            保存配置
          </v-btn>
        </div>
      </v-card-actions>
    </v-card>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'

const props = defineProps({
  model: { type: Object, default: () => ({}) },
  api: { type: Object, default: () => ({}) },
})

const emit = defineEmits(['action', 'switch', 'close'])

const loading = ref(false)
const loadingLibs = ref(false)
const saving = ref(false)
const running = ref(false)
const error = ref(null)
const success = ref(null)

const serverOptions = ref([])
const libraryOptions = ref([])

const config = ref({
  enabled: false,
  emby_server: '',
  libraries: [],
  rating_source: 'tmdb',
  update_interval: 30,
  request_interval: 0.8,
  keep_original_on_miss: true,
  cron: '',
  notify: false,
  onlyonce: false,
  douban_cookie: '',
})

const ratingSources = [
  { title: 'TMDB 评分 (tmdb)', value: 'tmdb' },
  { title: '豆瓣评分 (douban)', value: 'douban' },
]

const intervalRules = [
  v => (Number(v) >= 1 && Number(v) <= 365) || '更新间隔需在 1-365 天之间',
]

const cronRules = [
  v =>
    !v ||
    /^\s*([\*\d\/,\-]+)\s+([\*\d\/,\-]+)\s+([\*\d\/,\-]+)\s+([\*\d\/,\-]+)\s+([\*\d\/,\-]+)\s*$/.test(v) ||
    'Cron 表达式格式不正确（标准 5 段，如 0 3 * * *）',
]

function isValidCron(val) {
  if (!val || !String(val).trim()) return true
  return /^\s*([\*\d\/,\-]+)\s+([\*\d\/,\-]+)\s+([\*\d\/,\-]+)\s+([\*\d\/,\-]+)\s+([\*\d\/,\-]+)\s*$/.test(
    val
  )
}

async function loadLibraries(server = '') {
  loadingLibs.value = true
  try {
    const query = server ? `?server=${encodeURIComponent(server)}` : ''
    const res = await props.api.get(`plugin/EmbyRating/libraries${query}`)
    if (res && res.success && res.data) {
      serverOptions.value = res.data.servers || []
      if (!config.value.emby_server && res.data.selected_server) {
        config.value.emby_server = res.data.selected_server
      }
      const libs = res.data.libraries || []
      libraryOptions.value = libs.map(l => ({
        title: l.collection_type ? `${l.name} (${l.collection_type})` : l.name,
        value: l.name,
      }))
    }
  } catch (err) {
    console.warn('获取 Emby 媒体库失败:', err)
  } finally {
    loadingLibs.value = false
  }
}

async function onServerChange(val) {
  await loadLibraries(val || '')
}

async function loadConfig() {
  loading.value = true
  error.value = null
  try {
    const res = await props.api.get('plugin/EmbyRating/config')
    if (res && res.success && res.data) {
      config.value = {
        ...config.value,
        ...res.data,
        libraries: Array.isArray(res.data.libraries) ? res.data.libraries : [],
      }
    } else if (res && res.message) {
      error.value = res.message
    }
    await loadLibraries(config.value.emby_server)
  } catch (err) {
    error.value = err?.message || '读取插件配置失败'
  } finally {
    loading.value = false
  }
}

async function saveConfig() {
  if (!isValidCron(config.value.cron)) {
    error.value = 'Cron 表达式格式不正确（标准 5 段，如 0 3 * * *）'
    return false
  }
  saving.value = true
  error.value = null
  success.value = null
  try {
    const res = await props.api.post('plugin/EmbyRating/config', config.value)
    if (res && res.success) {
      success.value = '配置保存成功！'
      emit('action')
      setTimeout(() => {
        success.value = null
      }, 3000)
      return true
    }
    error.value = res?.message || '配置保存失败'
    return false
  } catch (err) {
    error.value = err?.message || '配置保存失败'
    return false
  } finally {
    saving.value = false
  }
}

async function saveAndRunNow() {
  const ok = await saveConfig()
  if (!ok) return
  running.value = true
  error.value = null
  try {
    const res = await props.api.post('plugin/EmbyRating/run')
    if (res && res.success) {
      success.value = res.message || '评分同步任务已启动，可切换到「查看双评分库」观察实时进度'
      emit('action')
    } else {
      error.value = res?.message || '启动任务失败'
    }
  } catch (err) {
    error.value = err?.message || '启动任务失败'
  } finally {
    running.value = false
  }
}

onMounted(() => {
  loadConfig()
})
</script>
