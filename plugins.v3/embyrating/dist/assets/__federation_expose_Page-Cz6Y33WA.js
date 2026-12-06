import { importShared } from './__federation_fn_import-JrT3xvdd.js';

const _export_sfc = (sfc, props) => {
  const target = sfc.__vccOpts || sfc;
  for (const [key, val] of props) {
    target[key] = val;
  }
  return target;
};

const {resolveComponent:_resolveComponent,createVNode:_createVNode,withCtx:_withCtx,toDisplayString:_toDisplayString,createTextVNode:_createTextVNode,openBlock:_openBlock,createBlock:_createBlock,createCommentVNode:_createCommentVNode,createElementVNode:_createElementVNode,normalizeClass:_normalizeClass,createElementBlock:_createElementBlock,withKeys:_withKeys,renderList:_renderList,Fragment:_Fragment} = await importShared('vue');


const _hoisted_1 = { class: "embyrating-page" };
const _hoisted_2 = { class: "d-flex flex-wrap ga-2" };
const _hoisted_3 = { class: "d-flex flex-wrap align-center justify-space-between ga-2 mb-2" };
const _hoisted_4 = { class: "text-body-2 font-weight-medium d-flex align-center ga-2" };
const _hoisted_5 = {
  key: 0,
  class: "text-medium-emphasis"
};
const _hoisted_6 = { class: "text-caption text-medium-emphasis" };
const _hoisted_7 = { class: "text-h5 font-weight-bold my-1" };
const _hoisted_8 = { class: "text-caption text-medium-emphasis" };
const _hoisted_9 = { class: "text-h5 font-weight-bold text-info my-1" };
const _hoisted_10 = { class: "text-caption text-medium-emphasis" };
const _hoisted_11 = { class: "text-h5 font-weight-bold text-success my-1" };
const _hoisted_12 = { class: "text-caption text-medium-emphasis" };
const _hoisted_13 = { class: "text-h5 font-weight-bold text-warning my-1" };
const _hoisted_14 = { class: "text-caption text-medium-emphasis" };
const _hoisted_15 = {
  key: 1,
  class: "text-center py-8 text-medium-emphasis"
};
const _hoisted_16 = { class: "d-flex flex-wrap align-center ga-2" };
const _hoisted_17 = { class: "font-weight-medium" };
const _hoisted_18 = {
  key: 0,
  class: "text-caption text-medium-emphasis"
};
const _hoisted_19 = { class: "d-flex flex-wrap align-center ga-3 mt-1 text-caption" };
const _hoisted_20 = { key: 0 };
const _hoisted_21 = { key: 1 };
const _hoisted_22 = { key: 2 };
const _hoisted_23 = { class: "d-flex flex-wrap align-center ga-2" };
const _hoisted_24 = { class: "d-flex align-center justify-space-between mt-3" };
const _hoisted_25 = { class: "text-caption text-medium-emphasis" };
const _hoisted_26 = { class: "d-flex ga-2" };
const _hoisted_27 = { class: "d-flex justify-end ga-2 mb-3" };
const _hoisted_28 = {
  key: 1,
  class: "text-center py-8 text-medium-emphasis"
};
const _hoisted_29 = { class: "d-flex flex-wrap align-center ga-2" };
const _hoisted_30 = { class: "font-weight-medium" };
const _hoisted_31 = { class: "text-caption mt-1" };
const _hoisted_32 = { class: "d-flex align-center justify-space-between mt-3" };
const _hoisted_33 = { class: "text-caption text-medium-emphasis" };
const _hoisted_34 = { class: "d-flex ga-2" };

const {ref,computed,onMounted,onUnmounted} = await importShared('vue');


const ratingsLimit = 20;
const historyLimit = 20;

const _sfc_main = {
  __name: 'Page',
  props: {
  model: { type: Object, default: () => ({}) },
  api: { type: Object, default: () => ({}) },
},
  emits: ['action', 'switch', 'close'],
  setup(__props, { emit: __emit }) {

const props = __props;

const emit = __emit;

const activeTab = ref('ratings');
const loadingStatus = ref(false);
const loadingRatings = ref(false);
const loadingHistory = ref(false);
const switching = ref(false);
const clearing = ref(false);
const clearDialog = ref(false);
const error = ref(null);
const notice = ref(null);

const currentSource = ref('tmdb');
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
});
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
});

const filters = ref({
  search: '',
  library: null,
  media_type: null,
  douban_status: null,
});

const ratingRows = ref([]);
const ratingsTotal = ref(0);
const ratingsOffset = ref(0);
const ratingsHasMore = ref(false);

const historyRows = ref([]);
const historyTotal = ref(0);
const historyOffset = ref(0);
const historyHasMore = ref(false);

const ratingsPage = computed(() => Math.floor(ratingsOffset.value / ratingsLimit) + 1);

const libraryFilterOptions = computed(() => stats.value.libraries || []);
const mediaTypeOptions = [
  { title: '电影', value: 'MOVIE' },
  { title: '剧集', value: 'TV' },
];
const doubanStatusOptions = [
  { title: '已获取', value: 'ok' },
  { title: '待查询', value: 'pending' },
  { title: '暂无评分', value: 'not_found' },
];

let pollTimer = null;

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

function ensurePolling() {
  if (task.value.running && !pollTimer) {
    pollTimer = setInterval(async () => {
      await fetchStatus();
      if (!task.value.running) {
        stopPolling();
        await fetchRatings();
        await fetchHistory();
      }
    }, 2000);
  } else if (!task.value.running) {
    stopPolling();
  }
}

async function fetchStatus() {
  loadingStatus.value = true;
  try {
    const res = await props.api.get('plugin/EmbyRating/status');
    if (res && res.success && res.data) {
      if (res.data.task) task.value = res.data.task;
      if (res.data.stats) stats.value = res.data.stats;
      if (res.data.config?.rating_source) {
        currentSource.value = res.data.config.rating_source;
      }
      ensurePolling();
    }
  } catch (err) {
    console.warn('获取状态失败:', err);
  } finally {
    loadingStatus.value = false;
  }
}

async function fetchRatings() {
  loadingRatings.value = true;
  try {
    const params = new URLSearchParams({
      limit: String(ratingsLimit),
      offset: String(ratingsOffset.value),
    });
    if (filters.value.search) params.set('search', filters.value.search);
    if (filters.value.library) params.set('library', filters.value.library);
    if (filters.value.media_type) params.set('media_type', filters.value.media_type);
    if (filters.value.douban_status) params.set('douban_status', filters.value.douban_status);
    const res = await props.api.get(`plugin/EmbyRating/ratings?${params.toString()}`);
    if (res && res.success) {
      ratingRows.value = res.data || [];
      ratingsTotal.value = res.pagination?.total || 0;
      ratingsHasMore.value = !!res.pagination?.has_more;
    }
  } catch (err) {
    error.value = err?.message || '查询双评分库失败';
  } finally {
    loadingRatings.value = false;
  }
}

async function fetchHistory() {
  loadingHistory.value = true;
  try {
    const res = await props.api.get(
      `plugin/EmbyRating/history?limit=${historyLimit}&offset=${historyOffset.value}`
    );
    if (res && res.success) {
      historyRows.value = res.data || [];
      historyTotal.value = res.pagination?.total || 0;
      historyHasMore.value = !!res.pagination?.has_more;
    }
  } catch (err) {
    error.value = err?.message || '读取历史记录失败';
  } finally {
    loadingHistory.value = false;
  }
}

async function switchSource(source) {
  switching.value = true;
  error.value = null;
  notice.value = null;
  try {
    const res = await props.api.post(`plugin/EmbyRating/switch?source=${encodeURIComponent(source)}`);
    if (res && res.success) {
      currentSource.value = source;
      notice.value = res.message;
      emit('action');
      await fetchStatus();
    } else {
      error.value = res?.message || '切换评分源失败';
    }
  } catch (err) {
    error.value = err?.message || '切换评分源失败';
  } finally {
    switching.value = false;
  }
}

async function syncNewOnly() {
  switching.value = true;
  error.value = null;
  notice.value = null;
  try {
    const res = await props.api.post('plugin/EmbyRating/sync');
    if (res && res.success) {
      notice.value = res.message;
      await fetchStatus();
    } else {
      error.value = res?.message || '启动增量扫描失败';
    }
  } catch (err) {
    error.value = err?.message || '启动增量扫描失败';
  } finally {
    switching.value = false;
  }
}

async function stopTask() {
  try {
    const res = await props.api.post('plugin/EmbyRating/stop');
    if (res && res.success) {
      notice.value = res.message;
      await fetchStatus();
    }
  } catch (err) {
    error.value = err?.message || '停止任务失败';
  }
}

function searchRatings() {
  ratingsOffset.value = 0;
  fetchRatings();
}

function prevRatingsPage() {
  ratingsOffset.value = Math.max(0, ratingsOffset.value - ratingsLimit);
  fetchRatings();
}

function nextRatingsPage() {
  if (ratingsHasMore.value) {
    ratingsOffset.value += ratingsLimit;
    fetchRatings();
  }
}

function prevHistoryPage() {
  historyOffset.value = Math.max(0, historyOffset.value - historyLimit);
  fetchHistory();
}

function nextHistoryPage() {
  if (historyHasMore.value) {
    historyOffset.value += historyLimit;
    fetchHistory();
  }
}

function exportHistoryJson() {
  const blob = new Blob([JSON.stringify(historyRows.value, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `embyrating-history-${new Date().toISOString().split('T')[0]}.json`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

async function confirmClearHistory() {
  clearing.value = true;
  try {
    const res = await props.api.delete('plugin/EmbyRating/history');
    if (res && res.success) {
      clearDialog.value = false;
      historyOffset.value = 0;
      await fetchHistory();
    } else {
      error.value = res?.message || '清空历史记录失败';
    }
  } catch (err) {
    error.value = err?.message || '清空历史记录失败';
  } finally {
    clearing.value = false;
  }
}

async function refreshAll() {
  await Promise.all([fetchStatus(), fetchRatings(), fetchHistory()]);
}

onMounted(() => {
  refreshAll();
});

onUnmounted(() => {
  stopPolling();
});

return (_ctx, _cache) => {
  const _component_v_icon = _resolveComponent("v-icon");
  const _component_v_avatar = _resolveComponent("v-avatar");
  const _component_v_chip = _resolveComponent("v-chip");
  const _component_v_card_title = _resolveComponent("v-card-title");
  const _component_v_card_subtitle = _resolveComponent("v-card-subtitle");
  const _component_v_btn = _resolveComponent("v-btn");
  const _component_v_card_item = _resolveComponent("v-card-item");
  const _component_v_divider = _resolveComponent("v-divider");
  const _component_v_alert = _resolveComponent("v-alert");
  const _component_v_progress_linear = _resolveComponent("v-progress-linear");
  const _component_v_card = _resolveComponent("v-card");
  const _component_v_col = _resolveComponent("v-col");
  const _component_v_row = _resolveComponent("v-row");
  const _component_v_tab = _resolveComponent("v-tab");
  const _component_v_tabs = _resolveComponent("v-tabs");
  const _component_v_text_field = _resolveComponent("v-text-field");
  const _component_v_select = _resolveComponent("v-select");
  const _component_v_list_item = _resolveComponent("v-list-item");
  const _component_v_list = _resolveComponent("v-list");
  const _component_v_window_item = _resolveComponent("v-window-item");
  const _component_v_window = _resolveComponent("v-window");
  const _component_v_card_text = _resolveComponent("v-card-text");
  const _component_v_spacer = _resolveComponent("v-spacer");
  const _component_v_card_actions = _resolveComponent("v-card-actions");
  const _component_v_dialog = _resolveComponent("v-dialog");

  return (_openBlock(), _createElementBlock("div", _hoisted_1, [
    _createVNode(_component_v_card, {
      variant: "flat",
      rounded: "lg",
      class: "border"
    }, {
      default: _withCtx(() => [
        _createVNode(_component_v_card_item, { class: "pb-3" }, {
          prepend: _withCtx(() => [
            _createVNode(_component_v_avatar, {
              color: "primary",
              variant: "tonal",
              rounded: "lg",
              size: "46"
            }, {
              default: _withCtx(() => [
                _createVNode(_component_v_icon, {
                  icon: "mdi-star-box-multiple-outline",
                  size: "26"
                })
              ]),
              _: 1
            })
          ]),
          append: _withCtx(() => [
            _createElementVNode("div", _hoisted_2, [
              _createVNode(_component_v_btn, {
                size: "small",
                color: "info",
                variant: currentSource.value === 'tmdb' ? 'flat' : 'tonal',
                "prepend-icon": "mdi-movie-open-star-outline",
                disabled: task.value.running || switching.value,
                onClick: _cache[0] || (_cache[0] = $event => (switchSource('tmdb')))
              }, {
                default: _withCtx(() => [...(_cache[17] || (_cache[17] = [
                  _createTextVNode(" 切到 TMDB ", -1)
                ]))]),
                _: 1
              }, 8, ["variant", "disabled"]),
              _createVNode(_component_v_btn, {
                size: "small",
                color: "success",
                variant: currentSource.value === 'douban' ? 'flat' : 'tonal',
                "prepend-icon": "mdi-star-circle",
                disabled: task.value.running || switching.value,
                onClick: _cache[1] || (_cache[1] = $event => (switchSource('douban')))
              }, {
                default: _withCtx(() => [...(_cache[18] || (_cache[18] = [
                  _createTextVNode(" 切到豆瓣 ", -1)
                ]))]),
                _: 1
              }, 8, ["variant", "disabled"]),
              _createVNode(_component_v_btn, {
                size: "small",
                color: "primary",
                variant: "tonal",
                "prepend-icon": "mdi-sync",
                disabled: task.value.running || switching.value,
                onClick: syncNewOnly
              }, {
                default: _withCtx(() => [...(_cache[19] || (_cache[19] = [
                  _createTextVNode(" 增量同步新片 ", -1)
                ]))]),
                _: 1
              }, 8, ["disabled"]),
              (task.value.running)
                ? (_openBlock(), _createBlock(_component_v_btn, {
                    key: 0,
                    size: "small",
                    color: "error",
                    variant: "tonal",
                    "prepend-icon": "mdi-stop-circle-outline",
                    onClick: stopTask
                  }, {
                    default: _withCtx(() => [...(_cache[20] || (_cache[20] = [
                      _createTextVNode(" 停止任务 ", -1)
                    ]))]),
                    _: 1
                  }))
                : _createCommentVNode("", true),
              _createVNode(_component_v_btn, {
                size: "small",
                variant: "tonal",
                "prepend-icon": "mdi-cog-outline",
                onClick: _cache[2] || (_cache[2] = $event => (emit('switch')))
              }, {
                default: _withCtx(() => [...(_cache[21] || (_cache[21] = [
                  _createTextVNode(" 配置 ", -1)
                ]))]),
                _: 1
              }),
              _createVNode(_component_v_btn, {
                size: "small",
                variant: "text",
                icon: "mdi-refresh",
                loading: loadingStatus.value,
                onClick: refreshAll
              }, null, 8, ["loading"]),
              _createVNode(_component_v_btn, {
                size: "small",
                variant: "text",
                icon: "mdi-close",
                onClick: _cache[3] || (_cache[3] = $event => (emit('close')))
              })
            ])
          ]),
          default: _withCtx(() => [
            _createVNode(_component_v_card_title, { class: "text-h6 font-weight-bold d-flex align-center ga-2" }, {
              default: _withCtx(() => [
                _cache[15] || (_cache[15] = _createTextVNode(" Emby 评分管理 · 双评分库 ", -1)),
                _createVNode(_component_v_chip, {
                  size: "x-small",
                  color: currentSource.value === 'douban' ? 'success' : 'info',
                  variant: "tonal"
                }, {
                  default: _withCtx(() => [
                    _createTextVNode(" 当前生效：" + _toDisplayString(currentSource.value === 'douban' ? '豆瓣评分' : 'TMDB 评分'), 1)
                  ]),
                  _: 1
                }, 8, ["color"])
              ]),
              _: 1
            }),
            _createVNode(_component_v_card_subtitle, null, {
              default: _withCtx(() => [...(_cache[16] || (_cache[16] = [
                _createTextVNode(" 纯 Emby API 写入，本地持久化保存 TMDB 与豆瓣双份数据，支持一键切源与增量补新片 ", -1)
              ]))]),
              _: 1
            })
          ]),
          _: 1
        }),
        _createVNode(_component_v_divider),
        _createVNode(_component_v_card_text, { class: "pa-4" }, {
          default: _withCtx(() => [
            (error.value)
              ? (_openBlock(), _createBlock(_component_v_alert, {
                  key: 0,
                  type: "error",
                  variant: "tonal",
                  closable: "",
                  class: "mb-3",
                  "onClick:close": _cache[4] || (_cache[4] = $event => (error.value = null))
                }, {
                  default: _withCtx(() => [
                    _createTextVNode(_toDisplayString(error.value), 1)
                  ]),
                  _: 1
                }))
              : _createCommentVNode("", true),
            (notice.value)
              ? (_openBlock(), _createBlock(_component_v_alert, {
                  key: 1,
                  type: "info",
                  variant: "tonal",
                  closable: "",
                  class: "mb-3",
                  "onClick:close": _cache[5] || (_cache[5] = $event => (notice.value = null))
                }, {
                  default: _withCtx(() => [
                    _createTextVNode(_toDisplayString(notice.value), 1)
                  ]),
                  _: 1
                }))
              : _createCommentVNode("", true),
            (task.value.running || (task.value.message && task.value.message !== '就绪'))
              ? (_openBlock(), _createBlock(_component_v_card, {
                  key: 2,
                  variant: "outlined",
                  rounded: "lg",
                  class: "mb-4 pa-3"
                }, {
                  default: _withCtx(() => [
                    _createElementVNode("div", _hoisted_3, [
                      _createElementVNode("div", _hoisted_4, [
                        _createVNode(_component_v_icon, {
                          icon: task.value.running ? 'mdi-loading' : 'mdi-check-circle-outline',
                          color: task.value.running ? 'primary' : 'success',
                          class: _normalizeClass(task.value.running ? 'spin-icon' : ''),
                          size: "18"
                        }, null, 8, ["icon", "color", "class"]),
                        _createElementVNode("span", null, _toDisplayString(task.value.message), 1),
                        (task.value.running && task.value.current_title)
                          ? (_openBlock(), _createElementBlock("span", _hoisted_5, " （当前：" + _toDisplayString(task.value.current_title) + "） ", 1))
                          : _createCommentVNode("", true)
                      ]),
                      _createElementVNode("div", _hoisted_6, " 进度 " + _toDisplayString(task.value.processed) + "/" + _toDisplayString(task.value.total) + " · 新增 " + _toDisplayString(task.value.new_items) + " · 更新 " + _toDisplayString(task.value.updated) + " · 跳过 " + _toDisplayString(task.value.skipped) + " · 失败 " + _toDisplayString(task.value.failed), 1)
                    ]),
                    (task.value.running)
                      ? (_openBlock(), _createBlock(_component_v_progress_linear, {
                          key: 0,
                          indeterminate: task.value.total === 0,
                          "model-value": task.value.total > 0 ? Math.round((task.value.processed / task.value.total) * 100) : 0,
                          color: "primary",
                          rounded: "",
                          height: "6"
                        }, null, 8, ["indeterminate", "model-value"]))
                      : _createCommentVNode("", true)
                  ]),
                  _: 1
                }))
              : _createCommentVNode("", true),
            _createVNode(_component_v_row, {
              dense: "",
              class: "mb-4"
            }, {
              default: _withCtx(() => [
                _createVNode(_component_v_col, {
                  cols: "12",
                  sm: "6",
                  md: "3"
                }, {
                  default: _withCtx(() => [
                    _createVNode(_component_v_card, {
                      variant: "outlined",
                      rounded: "lg",
                      class: "pa-3 h-100"
                    }, {
                      default: _withCtx(() => [
                        _cache[22] || (_cache[22] = _createElementVNode("div", { class: "text-caption text-medium-emphasis" }, "收录影片总数", -1)),
                        _createElementVNode("div", _hoisted_7, _toDisplayString(stats.value.total), 1),
                        _createElementVNode("div", _hoisted_8, " 电影 " + _toDisplayString(stats.value.movies) + " · 剧集 " + _toDisplayString(stats.value.tvs), 1)
                      ]),
                      _: 1
                    })
                  ]),
                  _: 1
                }),
                _createVNode(_component_v_col, {
                  cols: "12",
                  sm: "6",
                  md: "3"
                }, {
                  default: _withCtx(() => [
                    _createVNode(_component_v_card, {
                      variant: "outlined",
                      rounded: "lg",
                      class: "pa-3 h-100"
                    }, {
                      default: _withCtx(() => [
                        _cache[23] || (_cache[23] = _createElementVNode("div", { class: "text-caption text-medium-emphasis" }, "TMDB 评分库", -1)),
                        _createElementVNode("div", _hoisted_9, _toDisplayString(stats.value.tmdb_count), 1),
                        _createElementVNode("div", _hoisted_10, " 当前使用 TMDB：" + _toDisplayString(stats.value.active_tmdb) + " 部 ", 1)
                      ]),
                      _: 1
                    })
                  ]),
                  _: 1
                }),
                _createVNode(_component_v_col, {
                  cols: "12",
                  sm: "6",
                  md: "3"
                }, {
                  default: _withCtx(() => [
                    _createVNode(_component_v_card, {
                      variant: "outlined",
                      rounded: "lg",
                      class: "pa-3 h-100"
                    }, {
                      default: _withCtx(() => [
                        _cache[24] || (_cache[24] = _createElementVNode("div", { class: "text-caption text-medium-emphasis" }, "豆瓣评分库", -1)),
                        _createElementVNode("div", _hoisted_11, _toDisplayString(stats.value.douban_count), 1),
                        _createElementVNode("div", _hoisted_12, " 当前使用豆瓣：" + _toDisplayString(stats.value.active_douban) + " 部 ", 1)
                      ]),
                      _: 1
                    })
                  ]),
                  _: 1
                }),
                _createVNode(_component_v_col, {
                  cols: "12",
                  sm: "6",
                  md: "3"
                }, {
                  default: _withCtx(() => [
                    _createVNode(_component_v_card, {
                      variant: "outlined",
                      rounded: "lg",
                      class: "pa-3 h-100"
                    }, {
                      default: _withCtx(() => [
                        _cache[25] || (_cache[25] = _createElementVNode("div", { class: "text-caption text-medium-emphasis" }, "豆瓣补查状态", -1)),
                        _createElementVNode("div", _hoisted_13, _toDisplayString(stats.value.douban_pending), 1),
                        _createElementVNode("div", _hoisted_14, " 待查 " + _toDisplayString(stats.value.douban_pending) + " · 暂无评分 " + _toDisplayString(stats.value.douban_not_found), 1)
                      ]),
                      _: 1
                    })
                  ]),
                  _: 1
                })
              ]),
              _: 1
            }),
            _createVNode(_component_v_tabs, {
              modelValue: activeTab.value,
              "onUpdate:modelValue": _cache[6] || (_cache[6] = $event => ((activeTab).value = $event)),
              color: "primary",
              density: "comfortable",
              class: "mb-3"
            }, {
              default: _withCtx(() => [
                _createVNode(_component_v_tab, {
                  value: "ratings",
                  "prepend-icon": "mdi-table-star"
                }, {
                  default: _withCtx(() => [
                    _createTextVNode(" 双评分库 (" + _toDisplayString(ratingsTotal.value) + ") ", 1)
                  ]),
                  _: 1
                }),
                _createVNode(_component_v_tab, {
                  value: "history",
                  "prepend-icon": "mdi-history"
                }, {
                  default: _withCtx(() => [
                    _createTextVNode(" 变更历史 (" + _toDisplayString(historyTotal.value) + ") ", 1)
                  ]),
                  _: 1
                })
              ]),
              _: 1
            }, 8, ["modelValue"]),
            _createVNode(_component_v_window, {
              modelValue: activeTab.value,
              "onUpdate:modelValue": _cache[12] || (_cache[12] = $event => ((activeTab).value = $event))
            }, {
              default: _withCtx(() => [
                _createVNode(_component_v_window_item, { value: "ratings" }, {
                  default: _withCtx(() => [
                    _createVNode(_component_v_row, {
                      dense: "",
                      class: "mb-3"
                    }, {
                      default: _withCtx(() => [
                        _createVNode(_component_v_col, {
                          cols: "12",
                          md: "4"
                        }, {
                          default: _withCtx(() => [
                            _createVNode(_component_v_text_field, {
                              modelValue: filters.value.search,
                              "onUpdate:modelValue": _cache[7] || (_cache[7] = $event => ((filters.value.search) = $event)),
                              label: "搜索标题 / IMDb / 豆瓣 ID",
                              variant: "outlined",
                              density: "compact",
                              clearable: "",
                              "hide-details": "",
                              "prepend-inner-icon": "mdi-magnify",
                              onKeyup: _withKeys(searchRatings, ["enter"])
                            }, null, 8, ["modelValue"])
                          ]),
                          _: 1
                        }),
                        _createVNode(_component_v_col, {
                          cols: "6",
                          md: "3"
                        }, {
                          default: _withCtx(() => [
                            _createVNode(_component_v_select, {
                              modelValue: filters.value.library,
                              "onUpdate:modelValue": [
                                _cache[8] || (_cache[8] = $event => ((filters.value.library) = $event)),
                                searchRatings
                              ],
                              items: libraryFilterOptions.value,
                              label: "媒体库",
                              variant: "outlined",
                              density: "compact",
                              clearable: "",
                              "hide-details": ""
                            }, null, 8, ["modelValue", "items"])
                          ]),
                          _: 1
                        }),
                        _createVNode(_component_v_col, {
                          cols: "6",
                          md: "2"
                        }, {
                          default: _withCtx(() => [
                            _createVNode(_component_v_select, {
                              modelValue: filters.value.media_type,
                              "onUpdate:modelValue": [
                                _cache[9] || (_cache[9] = $event => ((filters.value.media_type) = $event)),
                                searchRatings
                              ],
                              items: mediaTypeOptions,
                              label: "类型",
                              variant: "outlined",
                              density: "compact",
                              clearable: "",
                              "hide-details": ""
                            }, null, 8, ["modelValue"])
                          ]),
                          _: 1
                        }),
                        _createVNode(_component_v_col, {
                          cols: "8",
                          md: "2"
                        }, {
                          default: _withCtx(() => [
                            _createVNode(_component_v_select, {
                              modelValue: filters.value.douban_status,
                              "onUpdate:modelValue": [
                                _cache[10] || (_cache[10] = $event => ((filters.value.douban_status) = $event)),
                                searchRatings
                              ],
                              items: doubanStatusOptions,
                              label: "豆瓣状态",
                              variant: "outlined",
                              density: "compact",
                              clearable: "",
                              "hide-details": ""
                            }, null, 8, ["modelValue"])
                          ]),
                          _: 1
                        }),
                        _createVNode(_component_v_col, {
                          cols: "4",
                          md: "1"
                        }, {
                          default: _withCtx(() => [
                            _createVNode(_component_v_btn, {
                              block: "",
                              color: "primary",
                              variant: "tonal",
                              height: "40",
                              onClick: searchRatings
                            }, {
                              default: _withCtx(() => [...(_cache[26] || (_cache[26] = [
                                _createTextVNode(" 筛选 ", -1)
                              ]))]),
                              _: 1
                            })
                          ]),
                          _: 1
                        })
                      ]),
                      _: 1
                    }),
                    (loadingRatings.value)
                      ? (_openBlock(), _createBlock(_component_v_progress_linear, {
                          key: 0,
                          indeterminate: "",
                          color: "primary",
                          class: "mb-2"
                        }))
                      : _createCommentVNode("", true),
                    (!loadingRatings.value && ratingRows.value.length === 0)
                      ? (_openBlock(), _createElementBlock("div", _hoisted_15, " 暂无本地评分记录。请先在「配置」页勾选 Emby 媒体库，并点击上方「切到 TMDB / 切到豆瓣 / 增量同步新片」。 "))
                      : (_openBlock(), _createBlock(_component_v_list, {
                          key: 2,
                          lines: "two",
                          class: "bg-transparent pa-0"
                        }, {
                          default: _withCtx(() => [
                            (_openBlock(true), _createElementBlock(_Fragment, null, _renderList(ratingRows.value, (row) => {
                              return (_openBlock(), _createBlock(_component_v_list_item, {
                                key: `${row.emby_server}-${row.item_id}`,
                                class: "border rounded-lg mb-2 px-3 py-2"
                              }, {
                                title: _withCtx(() => [
                                  _createElementVNode("div", _hoisted_16, [
                                    _createElementVNode("span", _hoisted_17, _toDisplayString(row.title), 1),
                                    (row.year)
                                      ? (_openBlock(), _createElementBlock("span", _hoisted_18, "(" + _toDisplayString(row.year) + ")", 1))
                                      : _createCommentVNode("", true),
                                    _createVNode(_component_v_chip, {
                                      size: "x-small",
                                      variant: "tonal",
                                      color: "secondary"
                                    }, {
                                      default: _withCtx(() => [
                                        _createTextVNode(_toDisplayString(row.media_type === 'TV' ? '剧集' : '电影'), 1)
                                      ]),
                                      _: 2
                                    }, 1024),
                                    (row.library_name)
                                      ? (_openBlock(), _createBlock(_component_v_chip, {
                                          key: 1,
                                          size: "x-small",
                                          variant: "outlined"
                                        }, {
                                          default: _withCtx(() => [
                                            _createTextVNode(_toDisplayString(row.library_name), 1)
                                          ]),
                                          _: 2
                                        }, 1024))
                                      : _createCommentVNode("", true)
                                  ])
                                ]),
                                subtitle: _withCtx(() => [
                                  _createElementVNode("div", _hoisted_19, [
                                    (row.imdb_id)
                                      ? (_openBlock(), _createElementBlock("span", _hoisted_20, "IMDb: " + _toDisplayString(row.imdb_id), 1))
                                      : _createCommentVNode("", true),
                                    (row.tmdb_id)
                                      ? (_openBlock(), _createElementBlock("span", _hoisted_21, "TMDB: " + _toDisplayString(row.tmdb_id), 1))
                                      : _createCommentVNode("", true),
                                    (row.douban_id)
                                      ? (_openBlock(), _createElementBlock("span", _hoisted_22, "豆瓣 ID: " + _toDisplayString(row.douban_id), 1))
                                      : _createCommentVNode("", true),
                                    _createElementVNode("span", null, "Emby 当前: " + _toDisplayString(row.last_applied_rating ?? '-'), 1)
                                  ])
                                ]),
                                append: _withCtx(() => [
                                  _createElementVNode("div", _hoisted_23, [
                                    _createVNode(_component_v_chip, {
                                      size: "small",
                                      color: "info",
                                      variant: "tonal"
                                    }, {
                                      default: _withCtx(() => [
                                        _createTextVNode(" TMDB: " + _toDisplayString(row.tmdb_rating ?? '-'), 1)
                                      ]),
                                      _: 2
                                    }, 1024),
                                    _createVNode(_component_v_chip, {
                                      size: "small",
                                      color: row.douban_rating ? 'success' : (row.douban_status === 'not_found' ? 'grey' : 'warning'),
                                      variant: "tonal"
                                    }, {
                                      default: _withCtx(() => [
                                        _createTextVNode(" 豆瓣: " + _toDisplayString(row.douban_rating ?? (row.douban_status === 'not_found' ? '暂无' : '待查')), 1)
                                      ]),
                                      _: 2
                                    }, 1032, ["color"]),
                                    _createVNode(_component_v_chip, {
                                      size: "x-small",
                                      color: row.active_source === 'douban' ? 'success' : 'info',
                                      variant: "flat"
                                    }, {
                                      default: _withCtx(() => [
                                        _createTextVNode(_toDisplayString(row.active_source === 'douban' ? '正用豆瓣' : '正用TMDB'), 1)
                                      ]),
                                      _: 2
                                    }, 1032, ["color"])
                                  ])
                                ]),
                                _: 2
                              }, 1024))
                            }), 128))
                          ]),
                          _: 1
                        })),
                    _createElementVNode("div", _hoisted_24, [
                      _createElementVNode("div", _hoisted_25, " 第 " + _toDisplayString(ratingsPage.value) + " 页 · 共 " + _toDisplayString(ratingsTotal.value) + " 条 ", 1),
                      _createElementVNode("div", _hoisted_26, [
                        _createVNode(_component_v_btn, {
                          size: "small",
                          variant: "tonal",
                          disabled: ratingsOffset.value === 0,
                          onClick: prevRatingsPage
                        }, {
                          default: _withCtx(() => [...(_cache[27] || (_cache[27] = [
                            _createTextVNode(" 上一页 ", -1)
                          ]))]),
                          _: 1
                        }, 8, ["disabled"]),
                        _createVNode(_component_v_btn, {
                          size: "small",
                          variant: "tonal",
                          disabled: !ratingsHasMore.value,
                          onClick: nextRatingsPage
                        }, {
                          default: _withCtx(() => [...(_cache[28] || (_cache[28] = [
                            _createTextVNode(" 下一页 ", -1)
                          ]))]),
                          _: 1
                        }, 8, ["disabled"])
                      ])
                    ])
                  ]),
                  _: 1
                }),
                _createVNode(_component_v_window_item, { value: "history" }, {
                  default: _withCtx(() => [
                    _createElementVNode("div", _hoisted_27, [
                      _createVNode(_component_v_btn, {
                        size: "small",
                        variant: "tonal",
                        "prepend-icon": "mdi-download",
                        disabled: historyRows.value.length === 0,
                        onClick: exportHistoryJson
                      }, {
                        default: _withCtx(() => [...(_cache[29] || (_cache[29] = [
                          _createTextVNode(" 导出当前页 JSON ", -1)
                        ]))]),
                        _: 1
                      }, 8, ["disabled"]),
                      _createVNode(_component_v_btn, {
                        size: "small",
                        color: "error",
                        variant: "tonal",
                        "prepend-icon": "mdi-delete-outline",
                        disabled: historyTotal.value === 0,
                        onClick: _cache[11] || (_cache[11] = $event => (clearDialog.value = true))
                      }, {
                        default: _withCtx(() => [...(_cache[30] || (_cache[30] = [
                          _createTextVNode(" 清空历史 ", -1)
                        ]))]),
                        _: 1
                      }, 8, ["disabled"])
                    ]),
                    (loadingHistory.value)
                      ? (_openBlock(), _createBlock(_component_v_progress_linear, {
                          key: 0,
                          indeterminate: "",
                          color: "primary",
                          class: "mb-2"
                        }))
                      : _createCommentVNode("", true),
                    (!loadingHistory.value && historyRows.value.length === 0)
                      ? (_openBlock(), _createElementBlock("div", _hoisted_28, " 暂无评分写入历史。 "))
                      : (_openBlock(), _createBlock(_component_v_list, {
                          key: 2,
                          lines: "two",
                          class: "bg-transparent pa-0"
                        }, {
                          default: _withCtx(() => [
                            (_openBlock(true), _createElementBlock(_Fragment, null, _renderList(historyRows.value, (item) => {
                              return (_openBlock(), _createBlock(_component_v_list_item, {
                                key: item.id || `${item.title}-${item.timestamp}`,
                                class: "border rounded-lg mb-2 px-3 py-2"
                              }, {
                                title: _withCtx(() => [
                                  _createElementVNode("div", _hoisted_29, [
                                    _createVNode(_component_v_icon, {
                                      icon: item.status === 'success' ? 'mdi-check-circle' : 'mdi-alert-circle',
                                      color: item.status === 'success' ? 'success' : 'error',
                                      size: "18"
                                    }, null, 8, ["icon", "color"]),
                                    _createElementVNode("span", _hoisted_30, _toDisplayString(item.title), 1),
                                    (item.library_name)
                                      ? (_openBlock(), _createBlock(_component_v_chip, {
                                          key: 0,
                                          size: "x-small",
                                          variant: "outlined"
                                        }, {
                                          default: _withCtx(() => [
                                            _createTextVNode(_toDisplayString(item.library_name), 1)
                                          ]),
                                          _: 2
                                        }, 1024))
                                      : _createCommentVNode("", true)
                                  ])
                                ]),
                                subtitle: _withCtx(() => [
                                  _createElementVNode("div", _hoisted_31, _toDisplayString(item.description) + " · " + _toDisplayString(item.timestamp), 1)
                                ]),
                                append: _withCtx(() => [
                                  _createVNode(_component_v_chip, {
                                    size: "small",
                                    color: item.rating_source === 'douban' ? 'success' : 'info',
                                    variant: "tonal"
                                  }, {
                                    default: _withCtx(() => [
                                      _createTextVNode(_toDisplayString(item.rating_source === 'douban' ? '豆瓣' : 'TMDB') + ": " + _toDisplayString(item.rating ?? '-'), 1)
                                    ]),
                                    _: 2
                                  }, 1032, ["color"])
                                ]),
                                _: 2
                              }, 1024))
                            }), 128))
                          ]),
                          _: 1
                        })),
                    _createElementVNode("div", _hoisted_32, [
                      _createElementVNode("div", _hoisted_33, " 共 " + _toDisplayString(historyTotal.value) + " 条 ", 1),
                      _createElementVNode("div", _hoisted_34, [
                        _createVNode(_component_v_btn, {
                          size: "small",
                          variant: "tonal",
                          disabled: historyOffset.value === 0,
                          onClick: prevHistoryPage
                        }, {
                          default: _withCtx(() => [...(_cache[31] || (_cache[31] = [
                            _createTextVNode(" 上一页 ", -1)
                          ]))]),
                          _: 1
                        }, 8, ["disabled"]),
                        _createVNode(_component_v_btn, {
                          size: "small",
                          variant: "tonal",
                          disabled: !historyHasMore.value,
                          onClick: nextHistoryPage
                        }, {
                          default: _withCtx(() => [...(_cache[32] || (_cache[32] = [
                            _createTextVNode(" 下一页 ", -1)
                          ]))]),
                          _: 1
                        }, 8, ["disabled"])
                      ])
                    ])
                  ]),
                  _: 1
                })
              ]),
              _: 1
            }, 8, ["modelValue"])
          ]),
          _: 1
        })
      ]),
      _: 1
    }),
    _createVNode(_component_v_dialog, {
      modelValue: clearDialog.value,
      "onUpdate:modelValue": _cache[14] || (_cache[14] = $event => ((clearDialog).value = $event)),
      "max-width": "400"
    }, {
      default: _withCtx(() => [
        _createVNode(_component_v_card, { rounded: "lg" }, {
          default: _withCtx(() => [
            _createVNode(_component_v_card_title, null, {
              default: _withCtx(() => [...(_cache[33] || (_cache[33] = [
                _createTextVNode("确认清空历史记录？", -1)
              ]))]),
              _: 1
            }),
            _createVNode(_component_v_card_text, null, {
              default: _withCtx(() => [...(_cache[34] || (_cache[34] = [
                _createTextVNode(" 该操作仅清除评分变更日志，不会删除本地保存的 TMDB 与豆瓣双评分库。 ", -1)
              ]))]),
              _: 1
            }),
            _createVNode(_component_v_card_actions, null, {
              default: _withCtx(() => [
                _createVNode(_component_v_spacer),
                _createVNode(_component_v_btn, {
                  variant: "text",
                  onClick: _cache[13] || (_cache[13] = $event => (clearDialog.value = false))
                }, {
                  default: _withCtx(() => [...(_cache[35] || (_cache[35] = [
                    _createTextVNode("取消", -1)
                  ]))]),
                  _: 1
                }),
                _createVNode(_component_v_btn, {
                  color: "error",
                  variant: "flat",
                  loading: clearing.value,
                  onClick: confirmClearHistory
                }, {
                  default: _withCtx(() => [...(_cache[36] || (_cache[36] = [
                    _createTextVNode(" 确认清空 ", -1)
                  ]))]),
                  _: 1
                }, 8, ["loading"])
              ]),
              _: 1
            })
          ]),
          _: 1
        })
      ]),
      _: 1
    }, 8, ["modelValue"])
  ]))
}
}

};
const Page = /*#__PURE__*/_export_sfc(_sfc_main, [['__scopeId',"data-v-e96ae93d"]]);

export { Page as default };
