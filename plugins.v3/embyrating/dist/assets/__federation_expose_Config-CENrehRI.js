import { importShared } from './__federation_fn_import-JrT3xvdd.js';

const {resolveComponent:_resolveComponent,createVNode:_createVNode,withCtx:_withCtx,createTextVNode:_createTextVNode,createElementVNode:_createElementVNode,toDisplayString:_toDisplayString,openBlock:_openBlock,createBlock:_createBlock,createCommentVNode:_createCommentVNode,createElementBlock:_createElementBlock} = await importShared('vue');


const _hoisted_1 = { class: "embyrating-config" };
const _hoisted_2 = { class: "d-flex flex-wrap ga-2" };
const _hoisted_3 = { class: "text-subtitle-2 font-weight-bold mb-2 d-flex align-center ga-2" };
const _hoisted_4 = { class: "d-flex align-center justify-space-between mb-3" };
const _hoisted_5 = { class: "text-subtitle-2 font-weight-bold d-flex align-center ga-2" };
const _hoisted_6 = { class: "text-subtitle-2 font-weight-bold mb-3 d-flex align-center ga-2" };
const _hoisted_7 = { class: "d-flex ga-2" };

const {ref,onMounted} = await importShared('vue');



const _sfc_main = {
  __name: 'Config',
  props: {
  model: { type: Object, default: () => ({}) },
  api: { type: Object, default: () => ({}) },
},
  emits: ['action', 'switch', 'close'],
  setup(__props, { emit: __emit }) {

const props = __props;

const emit = __emit;

const loading = ref(false);
const loadingLibs = ref(false);
const saving = ref(false);
const running = ref(false);
const error = ref(null);
const success = ref(null);

const serverOptions = ref([]);
const libraryOptions = ref([]);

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
});

const ratingSources = [
  { title: 'TMDB 评分 (tmdb)', value: 'tmdb' },
  { title: '豆瓣评分 (douban)', value: 'douban' },
];

const intervalRules = [
  v => (Number(v) >= 1 && Number(v) <= 365) || '更新间隔需在 1-365 天之间',
];

const cronRules = [
  v =>
    !v ||
    /^\s*([\*\d\/,\-]+)\s+([\*\d\/,\-]+)\s+([\*\d\/,\-]+)\s+([\*\d\/,\-]+)\s+([\*\d\/,\-]+)\s*$/.test(v) ||
    'Cron 表达式格式不正确（标准 5 段，如 0 3 * * *）',
];

function isValidCron(val) {
  if (!val || !String(val).trim()) return true
  return /^\s*([\*\d\/,\-]+)\s+([\*\d\/,\-]+)\s+([\*\d\/,\-]+)\s+([\*\d\/,\-]+)\s+([\*\d\/,\-]+)\s*$/.test(
    val
  )
}

async function loadLibraries(server = '') {
  loadingLibs.value = true;
  try {
    const query = server ? `?server=${encodeURIComponent(server)}` : '';
    const res = await props.api.get(`plugin/EmbyRating/libraries${query}`);
    if (res && res.success && res.data) {
      serverOptions.value = res.data.servers || [];
      if (!config.value.emby_server && res.data.selected_server) {
        config.value.emby_server = res.data.selected_server;
      }
      const libs = res.data.libraries || [];
      libraryOptions.value = libs.map(l => ({
        title: l.collection_type ? `${l.name} (${l.collection_type})` : l.name,
        value: l.name,
      }));
    }
  } catch (err) {
    console.warn('获取 Emby 媒体库失败:', err);
  } finally {
    loadingLibs.value = false;
  }
}

async function onServerChange(val) {
  await loadLibraries(val || '');
}

async function loadConfig() {
  loading.value = true;
  error.value = null;
  try {
    const res = await props.api.get('plugin/EmbyRating/config');
    if (res && res.success && res.data) {
      config.value = {
        ...config.value,
        ...res.data,
        libraries: Array.isArray(res.data.libraries) ? res.data.libraries : [],
      };
    } else if (res && res.message) {
      error.value = res.message;
    }
    await loadLibraries(config.value.emby_server);
  } catch (err) {
    error.value = err?.message || '读取插件配置失败';
  } finally {
    loading.value = false;
  }
}

async function saveConfig() {
  if (!isValidCron(config.value.cron)) {
    error.value = 'Cron 表达式格式不正确（标准 5 段，如 0 3 * * *）';
    return false
  }
  saving.value = true;
  error.value = null;
  success.value = null;
  try {
    const res = await props.api.post('plugin/EmbyRating/config', config.value);
    if (res && res.success) {
      success.value = '配置保存成功！';
      emit('action');
      setTimeout(() => {
        success.value = null;
      }, 3000);
      return true
    }
    error.value = res?.message || '配置保存失败';
    return false
  } catch (err) {
    error.value = err?.message || '配置保存失败';
    return false
  } finally {
    saving.value = false;
  }
}

async function saveAndRunNow() {
  const ok = await saveConfig();
  if (!ok) return
  running.value = true;
  error.value = null;
  try {
    const res = await props.api.post('plugin/EmbyRating/run');
    if (res && res.success) {
      success.value = res.message || '评分同步任务已启动，可切换到「查看双评分库」观察实时进度';
      emit('action');
    } else {
      error.value = res?.message || '启动任务失败';
    }
  } catch (err) {
    error.value = err?.message || '启动任务失败';
  } finally {
    running.value = false;
  }
}

onMounted(() => {
  loadConfig();
});

return (_ctx, _cache) => {
  const _component_v_icon = _resolveComponent("v-icon");
  const _component_v_avatar = _resolveComponent("v-avatar");
  const _component_v_card_title = _resolveComponent("v-card-title");
  const _component_v_card_subtitle = _resolveComponent("v-card-subtitle");
  const _component_v_btn = _resolveComponent("v-btn");
  const _component_v_card_item = _resolveComponent("v-card-item");
  const _component_v_divider = _resolveComponent("v-divider");
  const _component_v_alert = _resolveComponent("v-alert");
  const _component_v_progress_linear = _resolveComponent("v-progress-linear");
  const _component_v_switch = _resolveComponent("v-switch");
  const _component_v_col = _resolveComponent("v-col");
  const _component_v_row = _resolveComponent("v-row");
  const _component_v_card = _resolveComponent("v-card");
  const _component_v_select = _resolveComponent("v-select");
  const _component_v_text_field = _resolveComponent("v-text-field");
  const _component_v_card_text = _resolveComponent("v-card-text");
  const _component_v_card_actions = _resolveComponent("v-card-actions");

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
                  icon: "mdi-star-settings-outline",
                  size: "26"
                })
              ]),
              _: 1
            })
          ]),
          append: _withCtx(() => [
            _createElementVNode("div", _hoisted_2, [
              _createVNode(_component_v_btn, {
                variant: "tonal",
                color: "info",
                size: "small",
                "prepend-icon": "mdi-database-eye-outline",
                onClick: _cache[0] || (_cache[0] = $event => (emit('switch')))
              }, {
                default: _withCtx(() => [...(_cache[18] || (_cache[18] = [
                  _createTextVNode(" 查看双评分库 ", -1)
                ]))]),
                _: 1
              }),
              _createVNode(_component_v_btn, {
                variant: "text",
                size: "small",
                icon: "mdi-close",
                onClick: _cache[1] || (_cache[1] = $event => (emit('close')))
              })
            ])
          ]),
          default: _withCtx(() => [
            _createVNode(_component_v_card_title, { class: "text-h6 font-weight-bold" }, {
              default: _withCtx(() => [...(_cache[16] || (_cache[16] = [
                _createTextVNode(" Emby 评分管理 · 插件配置 ", -1)
              ]))]),
              _: 1
            }),
            _createVNode(_component_v_card_subtitle, null, {
              default: _withCtx(() => [...(_cache[17] || (_cache[17] = [
                _createTextVNode(" Emby API 直连双评分库模式（不写 NFO、不下载图片、不动 /strm 文件） ", -1)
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
                  class: "mb-4",
                  "onClick:close": _cache[2] || (_cache[2] = $event => (error.value = null))
                }, {
                  default: _withCtx(() => [
                    _createTextVNode(_toDisplayString(error.value), 1)
                  ]),
                  _: 1
                }))
              : _createCommentVNode("", true),
            (success.value)
              ? (_openBlock(), _createBlock(_component_v_alert, {
                  key: 1,
                  type: "success",
                  variant: "tonal",
                  closable: "",
                  class: "mb-4",
                  "onClick:close": _cache[3] || (_cache[3] = $event => (success.value = null))
                }, {
                  default: _withCtx(() => [
                    _createTextVNode(_toDisplayString(success.value), 1)
                  ]),
                  _: 1
                }))
              : _createCommentVNode("", true),
            _createVNode(_component_v_alert, {
              type: "info",
              variant: "tonal",
              density: "compact",
              class: "mb-4"
            }, {
              default: _withCtx(() => [...(_cache[19] || (_cache[19] = [
                _createTextVNode(" 插件会在本地 SQLite 中分别保存每部电影/剧集的 ", -1),
                _createElementVNode("strong", null, "TMDB 原分", -1),
                _createTextVNode(" 与 ", -1),
                _createElementVNode("strong", null, "豆瓣评分", -1),
                _createTextVNode("：切换回 TMDB 无需重爬，切换时自动扫描新增影片，豆瓣暂无评分的冷门片默认保留原 TMDB 分数不动。 ", -1)
              ]))]),
              _: 1
            }),
            (loading.value)
              ? (_openBlock(), _createBlock(_component_v_progress_linear, {
                  key: 2,
                  indeterminate: "",
                  color: "primary",
                  class: "mb-4"
                }))
              : _createCommentVNode("", true),
            _createVNode(_component_v_card, {
              variant: "outlined",
              rounded: "lg",
              class: "mb-4 pa-3"
            }, {
              default: _withCtx(() => [
                _createElementVNode("div", _hoisted_3, [
                  _createVNode(_component_v_icon, {
                    icon: "mdi-toggle-switch-outline",
                    size: "18",
                    color: "primary"
                  }),
                  _cache[20] || (_cache[20] = _createTextVNode(" 基础开关 ", -1))
                ]),
                _createVNode(_component_v_row, { dense: "" }, {
                  default: _withCtx(() => [
                    _createVNode(_component_v_col, {
                      cols: "12",
                      md: "4"
                    }, {
                      default: _withCtx(() => [
                        _createVNode(_component_v_switch, {
                          modelValue: config.value.enabled,
                          "onUpdate:modelValue": _cache[4] || (_cache[4] = $event => ((config.value.enabled) = $event)),
                          label: "启用插件",
                          color: "primary",
                          inset: "",
                          density: "compact",
                          "hide-details": ""
                        }, null, 8, ["modelValue"])
                      ]),
                      _: 1
                    }),
                    _createVNode(_component_v_col, {
                      cols: "12",
                      md: "4"
                    }, {
                      default: _withCtx(() => [
                        _createVNode(_component_v_switch, {
                          modelValue: config.value.notify,
                          "onUpdate:modelValue": _cache[5] || (_cache[5] = $event => ((config.value.notify) = $event)),
                          label: "开启汇总通知",
                          color: "primary",
                          inset: "",
                          density: "compact",
                          "hide-details": ""
                        }, null, 8, ["modelValue"])
                      ]),
                      _: 1
                    }),
                    _createVNode(_component_v_col, {
                      cols: "12",
                      md: "4"
                    }, {
                      default: _withCtx(() => [
                        _createVNode(_component_v_switch, {
                          modelValue: config.value.keep_original_on_miss,
                          "onUpdate:modelValue": _cache[6] || (_cache[6] = $event => ((config.value.keep_original_on_miss) = $event)),
                          label: "无豆瓣分时保留原分",
                          color: "primary",
                          inset: "",
                          density: "compact",
                          "hide-details": ""
                        }, null, 8, ["modelValue"])
                      ]),
                      _: 1
                    })
                  ]),
                  _: 1
                })
              ]),
              _: 1
            }),
            _createVNode(_component_v_card, {
              variant: "outlined",
              rounded: "lg",
              class: "mb-4 pa-3"
            }, {
              default: _withCtx(() => [
                _createElementVNode("div", _hoisted_4, [
                  _createElementVNode("div", _hoisted_5, [
                    _createVNode(_component_v_icon, {
                      icon: "mdi-television-classic",
                      size: "18",
                      color: "primary"
                    }),
                    _cache[21] || (_cache[21] = _createTextVNode(" Emby 媒体库范围 ", -1))
                  ]),
                  _createVNode(_component_v_btn, {
                    variant: "text",
                    size: "small",
                    color: "primary",
                    "prepend-icon": "mdi-refresh",
                    loading: loadingLibs.value,
                    onClick: _cache[7] || (_cache[7] = $event => (loadLibraries(config.value.emby_server)))
                  }, {
                    default: _withCtx(() => [...(_cache[22] || (_cache[22] = [
                      _createTextVNode(" 刷新媒体库 ", -1)
                    ]))]),
                    _: 1
                  }, 8, ["loading"])
                ]),
                _createVNode(_component_v_row, { dense: "" }, {
                  default: _withCtx(() => [
                    _createVNode(_component_v_col, {
                      cols: "12",
                      md: "4"
                    }, {
                      default: _withCtx(() => [
                        _createVNode(_component_v_select, {
                          modelValue: config.value.emby_server,
                          "onUpdate:modelValue": [
                            _cache[8] || (_cache[8] = $event => ((config.value.emby_server) = $event)),
                            onServerChange
                          ],
                          items: serverOptions.value,
                          label: "Emby 服务器",
                          variant: "outlined",
                          density: "comfortable",
                          hint: "不选则使用首个已启用 Emby",
                          "persistent-hint": ""
                        }, null, 8, ["modelValue", "items"])
                      ]),
                      _: 1
                    }),
                    _createVNode(_component_v_col, {
                      cols: "12",
                      md: "8"
                    }, {
                      default: _withCtx(() => [
                        _createVNode(_component_v_select, {
                          modelValue: config.value.libraries,
                          "onUpdate:modelValue": _cache[9] || (_cache[9] = $event => ((config.value.libraries) = $event)),
                          items: libraryOptions.value,
                          "item-title": "title",
                          "item-value": "value",
                          label: "管理的 Emby 媒体库（多选）",
                          variant: "outlined",
                          density: "comfortable",
                          multiple: "",
                          chips: "",
                          "closable-chips": "",
                          clearable: "",
                          hint: "建议仅勾选正规影视库（如外语影片、华语电影、外语剧集等），未勾选任何库时不会修改任何评分",
                          "persistent-hint": ""
                        }, null, 8, ["modelValue", "items"])
                      ]),
                      _: 1
                    })
                  ]),
                  _: 1
                })
              ]),
              _: 1
            }),
            _createVNode(_component_v_card, {
              variant: "outlined",
              rounded: "lg",
              class: "mb-4 pa-3"
            }, {
              default: _withCtx(() => [
                _createElementVNode("div", _hoisted_6, [
                  _createVNode(_component_v_icon, {
                    icon: "mdi-star-circle-outline",
                    size: "18",
                    color: "primary"
                  }),
                  _cache[23] || (_cache[23] = _createTextVNode(" 评分源与豆瓣策略 ", -1))
                ]),
                _createVNode(_component_v_row, { dense: "" }, {
                  default: _withCtx(() => [
                    _createVNode(_component_v_col, {
                      cols: "12",
                      md: "4"
                    }, {
                      default: _withCtx(() => [
                        _createVNode(_component_v_select, {
                          modelValue: config.value.rating_source,
                          "onUpdate:modelValue": _cache[10] || (_cache[10] = $event => ((config.value.rating_source) = $event)),
                          items: ratingSources,
                          label: "当前生效评分源",
                          variant: "outlined",
                          density: "comfortable",
                          hint: "后续可在「查看数据」页随时一键自由切换",
                          "persistent-hint": ""
                        }, null, 8, ["modelValue"])
                      ]),
                      _: 1
                    }),
                    _createVNode(_component_v_col, {
                      cols: "12",
                      md: "4"
                    }, {
                      default: _withCtx(() => [
                        _createVNode(_component_v_text_field, {
                          modelValue: config.value.update_interval,
                          "onUpdate:modelValue": _cache[11] || (_cache[11] = $event => ((config.value.update_interval) = $event)),
                          modelModifiers: { number: true },
                          type: "number",
                          min: "1",
                          max: "365",
                          label: "豆瓣评分缓存天数",
                          variant: "outlined",
                          density: "comfortable",
                          rules: intervalRules,
                          hint: "有效期内切换回豆瓣直接复用本地评分库",
                          "persistent-hint": ""
                        }, null, 8, ["modelValue"])
                      ]),
                      _: 1
                    }),
                    _createVNode(_component_v_col, {
                      cols: "12",
                      md: "4"
                    }, {
                      default: _withCtx(() => [
                        _createVNode(_component_v_text_field, {
                          modelValue: config.value.request_interval,
                          "onUpdate:modelValue": _cache[12] || (_cache[12] = $event => ((config.value.request_interval) = $event)),
                          modelModifiers: { number: true },
                          type: "number",
                          step: "0.1",
                          min: "0",
                          max: "10",
                          label: "豆瓣请求间隔（秒）",
                          variant: "outlined",
                          density: "comfortable",
                          hint: "默认 0.8 秒/次，降低连续请求触发风控概率",
                          "persistent-hint": ""
                        }, null, 8, ["modelValue"])
                      ]),
                      _: 1
                    })
                  ]),
                  _: 1
                }),
                _createVNode(_component_v_row, {
                  dense: "",
                  class: "mt-2"
                }, {
                  default: _withCtx(() => [
                    _createVNode(_component_v_col, {
                      cols: "12",
                      md: "4"
                    }, {
                      default: _withCtx(() => [
                        _createVNode(_component_v_text_field, {
                          modelValue: config.value.cron,
                          "onUpdate:modelValue": _cache[13] || (_cache[13] = $event => ((config.value.cron) = $event)),
                          label: "定时增量 Cron（可选）",
                          placeholder: "0 3 * * *",
                          variant: "outlined",
                          density: "comfortable",
                          clearable: "",
                          rules: cronRules,
                          hint: "支持标准 5 段表达式（含 */n、逗号、区间），留空仅手动运行",
                          "persistent-hint": ""
                        }, null, 8, ["modelValue"])
                      ]),
                      _: 1
                    }),
                    _createVNode(_component_v_col, {
                      cols: "12",
                      md: "8"
                    }, {
                      default: _withCtx(() => [
                        _createVNode(_component_v_text_field, {
                          modelValue: config.value.douban_cookie,
                          "onUpdate:modelValue": _cache[14] || (_cache[14] = $event => ((config.value.douban_cookie) = $event)),
                          type: "password",
                          label: "豆瓣 Cookie（可选兜底，默认免 Cookie 接口可留空）",
                          placeholder: "默认使用 MP 内置免 Cookie IMDb + Frodo 豆瓣接口，通常无需填写",
                          variant: "outlined",
                          density: "comfortable",
                          clearable: "",
                          autocomplete: "new-password",
                          hint: "仅当内置免 Cookie 接口未命中时作为网页搜索兜底使用",
                          "persistent-hint": ""
                        }, null, 8, ["modelValue"])
                      ]),
                      _: 1
                    })
                  ]),
                  _: 1
                })
              ]),
              _: 1
            })
          ]),
          _: 1
        }),
        _createVNode(_component_v_divider),
        _createVNode(_component_v_card_actions, { class: "pa-4 d-flex flex-wrap justify-space-between ga-2" }, {
          default: _withCtx(() => [
            _createVNode(_component_v_btn, {
              variant: "tonal",
              color: "secondary",
              "prepend-icon": "mdi-play-circle-outline",
              loading: running.value,
              disabled: saving.value,
              onClick: saveAndRunNow
            }, {
              default: _withCtx(() => [...(_cache[24] || (_cache[24] = [
                _createTextVNode(" 保存并立即同步评分 ", -1)
              ]))]),
              _: 1
            }, 8, ["loading", "disabled"]),
            _createElementVNode("div", _hoisted_7, [
              _createVNode(_component_v_btn, {
                variant: "text",
                onClick: _cache[15] || (_cache[15] = $event => (emit('close')))
              }, {
                default: _withCtx(() => [...(_cache[25] || (_cache[25] = [
                  _createTextVNode("关闭", -1)
                ]))]),
                _: 1
              }),
              _createVNode(_component_v_btn, {
                color: "primary",
                variant: "flat",
                "prepend-icon": "mdi-content-save",
                loading: saving.value,
                onClick: saveConfig
              }, {
                default: _withCtx(() => [...(_cache[26] || (_cache[26] = [
                  _createTextVNode(" 保存配置 ", -1)
                ]))]),
                _: 1
              }, 8, ["loading"])
            ])
          ]),
          _: 1
        })
      ]),
      _: 1
    })
  ]))
}
}

};

export { _sfc_main as default };
