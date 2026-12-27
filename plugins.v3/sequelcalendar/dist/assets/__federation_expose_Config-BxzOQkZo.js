import { importShared } from './__federation_fn_import-JrT3xvdd.js';
import { _ as _export_sfc } from './_plugin-vue_export-helper-pcqpp-6-.js';

const {createElementVNode:_createElementVNode,resolveComponent:_resolveComponent,createVNode:_createVNode,toDisplayString:_toDisplayString,normalizeClass:_normalizeClass,openBlock:_openBlock,createElementBlock:_createElementBlock,createCommentVNode:_createCommentVNode,renderList:_renderList,Fragment:_Fragment,vModelCheckbox:_vModelCheckbox,withDirectives:_withDirectives,vModelText:_vModelText} = await importShared('vue');


const _hoisted_1 = { class: "sc-cfg-root" };
const _hoisted_2 = { class: "sc-cfg-head" };
const _hoisted_3 = { class: "sc-cfg-head-ops" };
const _hoisted_4 = { class: "sc-cfg-section" };
const _hoisted_5 = { class: "sc-lib-grid" };
const _hoisted_6 = ["onClick"];
const _hoisted_7 = { class: "sc-cfg-section" };
const _hoisted_8 = { class: "sc-switch-grid" };
const _hoisted_9 = { class: "sc-switch-row" };
const _hoisted_10 = { class: "sc-switch-row" };
const _hoisted_11 = { class: "sc-switch-row" };
const _hoisted_12 = { class: "sc-switch-row" };
const _hoisted_13 = { class: "sc-switch-row" };
const _hoisted_14 = { class: "sc-cfg-section" };
const _hoisted_15 = { class: "sc-input-grid" };
const _hoisted_16 = { class: "sc-field" };
const _hoisted_17 = { class: "sc-field" };
const _hoisted_18 = { class: "sc-field" };
const _hoisted_19 = { class: "sc-cfg-foot" };
const _hoisted_20 = { class: "sc-cfg-foot-left" };
const _hoisted_21 = ["disabled"];
const _hoisted_22 = ["disabled"];
const _hoisted_23 = { class: "sc-cfg-foot-right" };
const _hoisted_24 = ["disabled"];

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

const saving = ref(false);
const availableLibraries = ref([
  '外语影片',
  '外语剧集',
  '日韩剧集',
  '华语电影',
  '华语剧集',
  '动画电影',
  '动画剧集',
]);
const config = ref({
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
});
const msg = ref({ text: '', type: 'success' });

function toggleLib(lib) {
  const idx = config.value.libraries.indexOf(lib);
  if (idx >= 0) {
    if (config.value.libraries.length <= 1) return
    config.value.libraries.splice(idx, 1);
  } else {
    config.value.libraries.push(lib);
  }
}

async function load() {
  try {
    const res = await props.api.get('plugin/SequelCalendar/config');
    if (res && res.success && res.data) {
      if (Array.isArray(res.data.available_libraries) && res.data.available_libraries.length) {
        availableLibraries.value = res.data.available_libraries;
      }
      if (res.data.config) {
        config.value = {
          ...config.value,
          ...res.data.config,
          libraries: Array.isArray(res.data.config.libraries)
            ? [...res.data.config.libraries]
            : [...config.value.libraries],
        };
      }
    }
  } catch (err) {
    msg.value = { text: `读取配置失败：${err.message || err}`, type: 'error' };
  }
}

async function save(runNow = false, forceRefresh = false) {
  saving.value = true;
  msg.value = { text: '', type: 'success' };
  try {
    const res = await props.api.post('plugin/SequelCalendar/config', {
      ...config.value,
      run_now: runNow,
      force_refresh: forceRefresh,
    });
    if (res && res.success) {
      msg.value = {
        text: runNow
          ? (forceRefresh ? '已保存并启动强制全量 TMDB 刷新，请返回日历查看进度。' : '设置已保存并已启动后台扫描，正在返回日历...')
          : '设置已保存。',
        type: 'success',
      };
      if (runNow) {
        setTimeout(() => emit('switch'), 600);
      }
    } else {
      msg.value = { text: (res && res.message) || '保存失败', type: 'error' };
    }
  } catch (err) {
    msg.value = { text: `保存异常：${err.message || err}`, type: 'error' };
  } finally {
    saving.value = false;
  }
}

onMounted(load);

return (_ctx, _cache) => {
  const _component_v_icon = _resolveComponent("v-icon");

  return (_openBlock(), _createElementBlock("div", _hoisted_1, [
    _createElementVNode("div", _hoisted_2, [
      _cache[15] || (_cache[15] = _createElementVNode("div", null, [
        _createElementVNode("div", { class: "sc-cfg-title" }, "续集日历 · 设置"),
        _createElementVNode("div", { class: "sc-cfg-sub" }, "仅展示日历与提醒，绝不自动建订阅；点击海报卡片「订阅」后才加入 MoviePilot")
      ], -1)),
      _createElementVNode("div", _hoisted_3, [
        _createElementVNode("button", {
          class: "sc-btn sc-btn-ghost",
          onClick: _cache[0] || (_cache[0] = $event => (emit('switch')))
        }, [
          _createVNode(_component_v_icon, {
            icon: "mdi-calendar-star",
            size: "15"
          }),
          _cache[14] || (_cache[14] = _createElementVNode("span", null, "返回日历", -1))
        ]),
        _createElementVNode("button", {
          class: "sc-icon-btn",
          onClick: _cache[1] || (_cache[1] = $event => (emit('close')))
        }, [
          _createVNode(_component_v_icon, {
            icon: "mdi-close",
            size: "18"
          })
        ])
      ])
    ]),
    (msg.value.text)
      ? (_openBlock(), _createElementBlock("div", {
          key: 0,
          class: _normalizeClass(["sc-cfg-msg", 'msg-' + msg.value.type])
        }, _toDisplayString(msg.value.text), 3))
      : _createCommentVNode("", true),
    _createElementVNode("div", _hoisted_4, [
      _cache[16] || (_cache[16] = _createElementVNode("div", { class: "sc-sec-title" }, "监控的 Emby 媒体库", -1)),
      _cache[17] || (_cache[17] = _createElementVNode("div", { class: "sc-sec-sub" }, "点击勾选需要追踪续集/新季的栏目（默认已选 7 个影视动画栏目）", -1)),
      _createElementVNode("div", _hoisted_5, [
        (_openBlock(true), _createElementBlock(_Fragment, null, _renderList(availableLibraries.value, (lib) => {
          return (_openBlock(), _createElementBlock("button", {
            key: lib,
            type: "button",
            class: _normalizeClass(["sc-lib-chip", { selected: config.value.libraries.includes(lib) }]),
            onClick: $event => (toggleLib(lib))
          }, [
            _createVNode(_component_v_icon, {
              icon: config.value.libraries.includes(lib) ? 'mdi-check-circle' : 'mdi-circle-outline',
              size: "15"
            }, null, 8, ["icon"]),
            _createElementVNode("span", null, _toDisplayString(lib), 1)
          ], 10, _hoisted_6))
        }), 128))
      ])
    ]),
    _createElementVNode("div", _hoisted_7, [
      _cache[23] || (_cache[23] = _createElementVNode("div", { class: "sc-sec-title" }, "追踪规则", -1)),
      _createElementVNode("div", _hoisted_8, [
        _createElementVNode("label", _hoisted_9, [
          _cache[18] || (_cache[18] = _createElementVNode("div", null, [
            _createElementVNode("div", { class: "sc-sw-label" }, "启用定时同步"),
            _createElementVNode("div", { class: "sc-sw-desc" }, "按下方 Cron 定时增量刷新续集日历")
          ], -1)),
          _withDirectives(_createElementVNode("input", {
            "onUpdate:modelValue": _cache[2] || (_cache[2] = $event => ((config.value.enabled) = $event)),
            type: "checkbox",
            class: "sc-toggle"
          }, null, 512), [
            [_vModelCheckbox, config.value.enabled]
          ])
        ]),
        _createElementVNode("label", _hoisted_10, [
          _cache[19] || (_cache[19] = _createElementVNode("div", null, [
            _createElementVNode("div", { class: "sc-sw-label" }, "发现新续集时推送提醒"),
            _createElementVNode("div", { class: "sc-sw-desc" }, "仅推送通知提醒查看，绝不自动订阅")
          ], -1)),
          _withDirectives(_createElementVNode("input", {
            "onUpdate:modelValue": _cache[3] || (_cache[3] = $event => ((config.value.notify_new) = $event)),
            type: "checkbox",
            class: "sc-toggle"
          }, null, 512), [
            [_vModelCheckbox, config.value.notify_new]
          ])
        ]),
        _createElementVNode("label", _hoisted_11, [
          _cache[20] || (_cache[20] = _createElementVNode("div", null, [
            _createElementVNode("div", { class: "sc-sw-label" }, "电影只追更新的续集"),
            _createElementVNode("div", { class: "sc-sw-desc" }, "开启后自动跳过早于库内同系列最新一部的老前传")
          ], -1)),
          _withDirectives(_createElementVNode("input", {
            "onUpdate:modelValue": _cache[4] || (_cache[4] = $event => ((config.value.only_newer_movies) = $event)),
            type: "checkbox",
            class: "sc-toggle"
          }, null, 512), [
            [_vModelCheckbox, config.value.only_newer_movies]
          ])
        ]),
        _createElementVNode("label", _hoisted_12, [
          _cache[21] || (_cache[21] = _createElementVNode("div", null, [
            _createElementVNode("div", { class: "sc-sw-label" }, "剧集只追更高的新季"),
            _createElementVNode("div", { class: "sc-sw-desc" }, "只提示高于 Emby 库内最高季号的续订新季")
          ], -1)),
          _withDirectives(_createElementVNode("input", {
            "onUpdate:modelValue": _cache[5] || (_cache[5] = $event => ((config.value.only_newer_seasons) = $event)),
            type: "checkbox",
            class: "sc-toggle"
          }, null, 512), [
            [_vModelCheckbox, config.value.only_newer_seasons]
          ])
        ]),
        _createElementVNode("label", _hoisted_13, [
          _cache[22] || (_cache[22] = _createElementVNode("div", null, [
            _createElementVNode("div", { class: "sc-sw-label" }, "忽略特别篇 (S00)"),
            _createElementVNode("div", { class: "sc-sw-desc" }, "过滤剧集与动画的 Season 0 番外/SP")
          ], -1)),
          _withDirectives(_createElementVNode("input", {
            "onUpdate:modelValue": _cache[6] || (_cache[6] = $event => ((config.value.ignore_specials) = $event)),
            type: "checkbox",
            class: "sc-toggle"
          }, null, 512), [
            [_vModelCheckbox, config.value.ignore_specials]
          ])
        ])
      ])
    ]),
    _createElementVNode("div", _hoisted_14, [
      _cache[27] || (_cache[27] = _createElementVNode("div", { class: "sc-sec-title" }, "调度与性能", -1)),
      _createElementVNode("div", _hoisted_15, [
        _createElementVNode("div", _hoisted_16, [
          _cache[24] || (_cache[24] = _createElementVNode("label", null, "定时扫描 Cron", -1)),
          _withDirectives(_createElementVNode("input", {
            "onUpdate:modelValue": _cache[7] || (_cache[7] = $event => ((config.value.cron) = $event)),
            type: "text",
            placeholder: "30 4 * * *"
          }, null, 512), [
            [_vModelText, config.value.cron]
          ])
        ]),
        _createElementVNode("div", _hoisted_17, [
          _cache[25] || (_cache[25] = _createElementVNode("label", null, "最低 TMDB 评分（0 不过滤）", -1)),
          _withDirectives(_createElementVNode("input", {
            "onUpdate:modelValue": _cache[8] || (_cache[8] = $event => ((config.value.min_vote) = $event)),
            type: "number",
            min: "0",
            max: "10",
            step: "0.5"
          }, null, 512), [
            [
              _vModelText,
              config.value.min_vote,
              void 0,
              { number: true }
            ]
          ])
        ]),
        _createElementVNode("div", _hoisted_18, [
          _cache[26] || (_cache[26] = _createElementVNode("label", null, "TMDB 并发线程数（1-8）", -1)),
          _withDirectives(_createElementVNode("input", {
            "onUpdate:modelValue": _cache[9] || (_cache[9] = $event => ((config.value.max_workers) = $event)),
            type: "number",
            min: "1",
            max: "8",
            step: "1"
          }, null, 512), [
            [
              _vModelText,
              config.value.max_workers,
              void 0,
              { number: true }
            ]
          ])
        ])
      ])
    ]),
    _createElementVNode("div", _hoisted_19, [
      _createElementVNode("div", _hoisted_20, [
        _createElementVNode("button", {
          class: "sc-btn sc-btn-ghost",
          disabled: saving.value,
          onClick: _cache[10] || (_cache[10] = $event => (save(true, false)))
        }, [
          _createVNode(_component_v_icon, {
            icon: "mdi-radar",
            size: "15"
          }),
          _cache[28] || (_cache[28] = _createElementVNode("span", null, "保存并立即扫描", -1))
        ], 8, _hoisted_21),
        _createElementVNode("button", {
          class: "sc-btn sc-btn-ghost",
          disabled: saving.value,
          title: "忽略本地缓存，重新全量拉取 TMDB",
          onClick: _cache[11] || (_cache[11] = $event => (save(true, true)))
        }, [
          _createVNode(_component_v_icon, {
            icon: "mdi-database-refresh-outline",
            size: "15"
          }),
          _cache[29] || (_cache[29] = _createElementVNode("span", null, "强制全量刷新 TMDB", -1))
        ], 8, _hoisted_22)
      ]),
      _createElementVNode("div", _hoisted_23, [
        _createElementVNode("button", {
          class: "sc-btn sc-btn-ghost",
          onClick: _cache[12] || (_cache[12] = $event => (emit('close')))
        }, "取消"),
        _createElementVNode("button", {
          class: "sc-btn sc-btn-primary",
          disabled: saving.value,
          onClick: _cache[13] || (_cache[13] = $event => (save(false, false)))
        }, [
          _createVNode(_component_v_icon, {
            icon: "mdi-content-save-outline",
            size: "15"
          }),
          _createElementVNode("span", null, _toDisplayString(saving.value ? '保存中...' : '保存设置'), 1)
        ], 8, _hoisted_24)
      ])
    ])
  ]))
}
}

};
const Config = /*#__PURE__*/_export_sfc(_sfc_main, [['__scopeId',"data-v-9169a3ac"]]);

export { Config as default };
