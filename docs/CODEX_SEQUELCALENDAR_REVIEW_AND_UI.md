# 续集日历（`SequelCalendar v1.4.4`）全面核查与界面美化交接文档（给 OpenAI Codex）

> **文档目的**：请你（Codex）先对 `SequelCalendar` 当前 `v1.4.4` 的前后端代码做一次**全面、彻底的深度核查（Audit）**，修掉你发现的所有隐性 Bug、边界问题、性能瑕疵与兼容性隐患；随后在此基础上对**整个插件界面（日历主界面 + 详情弹窗 + 筛选浮层 + 日志面板 + 设置页 `Config.vue`）做一次高审美、原生影音客户端级别的视觉美化升级**，并完成构建、单测、热重载验证与 GitHub 推送。

---

## 一、环境、单一真源与铁律红线

### 1.1 关键路径（飞牛 NAS `ssh fnos`）
- **Git 仓库（单一真源，`distress1023/MoviePilot-Plugins` `main`）**：
  - 容器内：`/config/local_plugins/JavOrganizer`
  - 插件目录：`/config/local_plugins/JavOrganizer/plugins.v3/sequelcalendar/`
  - 协作总交接本：`/config/local_plugins/JavOrganizer/docs/HANDOFF.md`
- **本地插件市场（MP v3 监听热重载）**：`/config/plugin-repo`（注意：`/config/plugin-repo/package.v3.json` 内含仅本地安装的 `YingdianSign`，同步时**必须保留**）
- **运行中插件目录**：`/app/app/plugins/sequelcalendar`
- **运行中 SQLite 库**：`/config/plugins/SequelCalendar/sequel_calendar.db`（当前约 1,680 条记录：正统续集 + 衍生图谱 + 264 条新片定档）
- **容器名**：`moviepilot-v3`（**严禁重启生产容器**，同步文件后会自动热重载）
- **前端构建环境**：fnOS 宿主机与容器内**均无 Node.js**；需在 Windows 本机（Node `v26.x`，PowerShell 下使用 `npm.cmd` 避开脚本策略限制）编译 `dist/assets/` 后同步回 NAS 三处目录。本机已有现成带依赖的临时构建目录可供参考或复用：
  - `C:\Users\Administrator\.gemini\antigravity\brain\6bd0c335-732b-44b0-a744-5c3164297875\scratch\sequelcalendar_v141_fe`

### 1.2 绝对红线（不可违反）
1. **100% 纯手动订阅红线**：定时扫描与页面加载**绝不允许**自动创建任何 MoviePilot 订阅；仅在用户显式点击卡片或详情页「订阅」按钮后，才调用 `POST /plugin/SequelCalendar/subscribe` → `SubscribeChain().add()`。
2. **安全与脱敏红线**：严禁在代码、日志、文档或提交中写入任何明文密码、API Key、Cookie、Token 或内网真实 IP。
3. **Git 洁净红线**：严禁提交 `node_modules/`、`package-lock.json` 或临时备份文件；前端改动必须提交源码 `src/`、`tests/`、`package.json` 及重新编译的 `dist/`。
4. **核心后端修复必须完整保留**：
   - `emby_reader.py`：Emby 多文件夹合并剧集（如 `[2160p]` 与普通目录合并同一剧集）的 `Shows/{series_id}/Seasons` 回退精确季号逻辑，防止已入库最新季误判为未入库。
   - `feeds.py`：Wikidata `wd:Q2155186`（电视台播放档期，如 tvN 周末剧）与 `wd:Q1191252` 过滤、真实宇宙/系列名 `family_name` 提取、`Untitled` 与冷门 0 票翻拍拦截、AniList `429 Retry-After` 退避、7 栏目差异化 `RECENT_GATES`、双轨回看窗口（电影 120 天 / 剧集 90 天）及外语电影 `digital_date` 探测。
5. **MoviePilot v3 宿主弹窗兼容铁律（极其重要，刚踩过抖动坑）**：
   - 宿主组件为 `/public/assets/PluginDataDialog.vue`（`<VDialog scrollable :max-width="Q">` + `<VCard><VCardText class="pa-0"><Page @layout="J" .../></VCardText></VCard>`）及 `PluginConfigDialog.vue`（`<VDialog scrollable :max-width="Q">` 默认 `60rem`）。
   - **必须使用宿主官方 `emit('layout', { maxWidth })`** 控制弹窗宽度，严禁绕过 `@layout` 与 Vuetify `:max-width` 抢内联样式。
   - **严禁给 `.v-overlay__content` 写入 `transform`**（会与 Vuetify `dialog-transition` 及 MP glass 主题的 `transform: none !important` 对撞引发开窗剧烈抖动，且会破坏内部详情弹窗 `.sc-modal-mask` 和 `.sc-toast` 的 `position: fixed` 全屏定位）。
   - **严禁触发外层 `.v-card-text` 第二条垂直滚动条**（挂载期间须保持外层 `overflow: hidden` 且高度内收于视口安全边距内，否则与 `PosterWall` 的 `ResizeObserver` 形成高频抖动循环）。
   - **严禁在重复的海报卡片（`PosterCard.vue`）内部使用 `backdrop-filter`**，也**严禁在固定高度虚拟行里套 `content-visibility: auto`**（必须保 60fps 顺滑滚动与零重排闪烁）。

---

## 二、当前 `v1.4.4` 代码地图

插件根目录：`plugins.v3/sequelcalendar/`

| 文件 | 职责 |
| :--- | :--- |
| `__init__.py` | 插件生命周期、REST API（`/snapshot` `/detail` `/progress` `/logs` `/config` `/libraries` `/subscribe` `/ignore` `/ignore/family` `/scan` `/stop` `/sync_subscribes`）、异步订阅对齐与手动订阅入口 |
| `emby_reader.py` | 直连复用 MP Emby 配置，分页读取 7 栏目 Movie/Series/Season 与多文件夹合并剧集回退精确季号 |
| `scanner.py` | 剧集新季 + 电影 Collection 续集扫描、分层 TTL 缓存、双通道日志 |
| `feeds.py` | Wikidata（衍生/同宇宙）+ AniList（动画关联）+ TMDB Discover 双轨新片定档（未来定档 + 近期补漏双路召回 + 7 栏目质量门禁 + 外语电影 `digital_date` 探测） |
| `store.py` | SQLite WAL 持久层、缓存表、`sequel_items`、`muted_families`、`pending_dates`、`run_logs`、事务化 `revision` 递增 |
| `src/components/Page.vue` | 日历主页面、2 行顶栏/过滤条、漏斗筛选 Popover、详情弹窗、日志终端、宿主窗口无抖动 1:1 拖动与四向缩放引擎 |
| `src/components/PosterWall.vue` | 虚拟滚动海报网格与杂志级月份排期头 |
| `src/components/PosterCard.vue` | 2:3 海报卡片（左上胶囊、右上已订阅勾、底部暗角元数据、Hover 悬浮操作条、触屏快捷 `+`） |
| `src/components/Config.vue` | 插件设置弹窗（监控 7 栏目、追踪规则、双轨回看天数、调度性能与立即扫描） |
| `src/components/PerfStats.vue` | 点击版本号开启的本地性能诊断小浮窗 |
| `src/components/calendar.js` | 本地筛选、排序、三维联动计数、`slicePremiereBench` 分栏目候补切片、海报代理与倒计时徽标计算 |
| `tests/calendar.test.js` | 前端单元测试（当前 8 项） |
| `tests/test_sequelcalendar*.py` | 仓库根目录 `tests/` 下的后端测试套件（全仓共 118 项单测） |

---

## 三、任务一：全面深度核查清单（请逐项过一遍，不留盲区）

请你不要只看表面，按以下 5 个维度把整个插件从头到尾审一遍，发现任何真实问题直接修复并补充单测：

### 3.1 弹窗打开、拖动、缩放与跨分辨率稳定性核查
- 核查 `Page.vue` 在以下真实场景下的表现：
  1. **冷开窗与热开窗**：`Ctrl + F5` 首次打开、关闭再打开、从 `Config.vue` 点「返回日历」切回 `Page.vue`，是否还存在任何首帧跳宽、跳高、标题栏/过滤条折行或内容闪动。
  2. **多分辨率 & Windows DPI 缩放（125% / 150%）**：例如 CSS 视口 `1280×720`、`1440×820`、`1536×864`、`1920×960`、`2560×1320` 下，顶栏和过滤条是否出现裁切、挤压或元素重叠。
  3. **拖动与四向缩放边界**：按住顶栏拖动、左/右/底边/右下角缩放、双击顶栏最大化再还原、缩放后关闭弹窗再重新打开（`localStorage` 记忆恢复）、缩放时浏览器视口变窄等边界情况，确认 `hostDialog` 与 `hostCardText` 内联样式在 `onUnmounted` 时 100% 干净还原，不影响 MoviePilot 其他插件弹窗。
  4. **键盘与浮层交互**：`Esc` 键关闭详情弹窗/筛选 Popover、点击外部关闭 Popover、打开详情弹窗时底层海报是否仍响应滚轮或透点。

### 3.2 虚拟滚动与渲染性能核查
- 核查 `PosterWall.vue` 与 `PosterCard.vue`：
  1. 在 1,200+ 条目（「已上映」Tab）高速拖拽滚动条、滚轮快滚、快速切换 Tab/栏目、边拖动缩放窗口边重排时，是否存在空白帧、行高偏差（卡片底部文字被裁或留白过大）、`ResizeObserver` 过度触发或内存/监听器泄漏。
  2. 检查 `PerfStats.vue` 统计是否准确、是否影响正常点击与滚动。

### 3.3 前端状态、计数与数据流一致性核查
- 核查 `calendar.js` 与 `Page.vue`：
  1. 顶部 4 Tab 数字、7 栏目数字、媒体类型数字、`premiereScope`（即将定档 / 近期补漏 / 全部）数字与实际分组渲染条数及 `已展 X / Y 部` 是否在所有筛选组合（搜索、评分、评分人数、续集/衍生切换、忽略、恢复、屏蔽系列）下严格一致。
  2. 检查 `slicePremiereBench` 分栏目忽略计数、`+ 加载更多候补`、扫描完成后状态重置、`only_newer_movies`/`only_newer_seasons` 变更后的刷新逻辑。
  3. 检查详情弹窗（`openDetail`）竞态、无海报/海报加载失败兜底、长片名/长原名/多来源展示截断与悬停完整提示。
  4. 检查 `Config.vue`：加载失败态、保存后立即返回日历时的配置同步、数字输入框边界值（空值/`NaN`/越界输入）防护。

### 3.4 后端逻辑、SQLite 并发与健壮性核查
- 核查 `__init__.py`、`scanner.py`、`feeds.py`、`store.py`、`emby_reader.py`：
  1. 检查 `feeds.py` 双轨回看窗口（电影 `movie_past_days` / 剧集 `tv_past_days`）、`release_date` 与 `primary_release_date` 窗口配合、7 栏目 `RECENT_GATES` 是否有明显误杀或漏网垃圾片、TMDB 请求限流与异常降级是否安全。
  2. 检查 `store.py` SQLite 连接生命周期（注意此前单测输出过少量 `ResourceWarning: unclosed database`，可一并排查是否来自 `SequelCalendar` 或其他插件）、事务一致性、并发读写安全及 `prune_missing` 误删防护。
  3. 检查 `__init__.py` 中 `_auto_sync_subscribes_throttled`、`/subscribe`、`/ignore`、`/ignore/family`、`/scan`、`/stop` 的并发锁、参数校验与错误提示友好度。

### 3.5 代码整洁度与遗留死代码清理
- 排查 `calendar.js`（例如已取消分页条后 `savedSize` 是否仍需要）、`Page.vue`、`Config.vue`、后端未使用的旧字段或冗余逻辑，顺手清理干净。

---

## 四、任务二：界面全面美化升级指南（向原生影音客户端质感跃迁）

完成全面核查并修复问题后，请你发挥高水准前端视觉与交互审美，对 `SequelCalendar` 做一次整体视觉精雕（**目标质感：Apple TV+ / Infuse / Letterboxd 级别的暗紫曜石影视客户端，彻底摆脱“后台管理系统/AI 模板感”**）。

### 4.1 必须尊重的用户已确认偏好
- **画面密度**：宽屏默认一屏展示约 **7–8 列 × 3 行** 紧凑精致海报（单卡最小宽维持在 `144px–154px` 区间），不要做成巨幅稀疏卡片，也不要拥挤糊字。
- **窗口操控**：保留默认舒展宽窗、顶栏自由拖动、四边/右下角 1:1 自由缩放记忆尺寸、一键最大化/还原，以及开窗**绝对零抖动**。
- **交互克制**：常态海报下方零紫色按钮（只保留极简两行排版），桌面端悬停平滑浮现「订阅 / 忽略」，触屏保留右下角快捷 `+`。

### 4.2 重点美化方向（建议逐模块打磨）
1. **统一全局设计系统（Design System）与 `Config.vue` 视觉大改**：
   - 目前 `Page.vue` 已走暗紫曜石玻璃路线，但 **`Config.vue` 设置页还是旧版普通表单样式**，从日历点进设置页有明显割裂感！
   - 请将 **`Config.vue` 彻底重塑**为与 `Page.vue` 同源的高级暗紫黑曜石卡片风：优雅的分区卡片、定制开关 Toggle（替代浏览器原生粗硬 `<input type="checkbox">`）、精致的媒体库多选胶囊、清晰的数字步进/输入组、底部固定操作栏与统一的微光高光边，并让设置页宽度通过 `emit('layout', { maxWidth: ... })` 同样丝滑无抖动。
2. **日历顶栏与聚合过滤条精雕**：
   - 严守 **90 / 8 / 2 克制配色法则**（90% 深炭微冷紫底与电影海报原画、8% 分级白灰文字与 `1px` 玻璃反光边、仅 2% 柔和薰衣草品牌紫用于主行动点与激活态）。
   - 优化顶栏品牌区、同步状态/衍生覆盖率胶囊、中央 4 Tab 胶囊分段控件、右侧操作图标的尺寸比例、微交互反馈和视觉平衡；让“扫描中”进度条更细腻克制。
   - 优化过滤条左侧 7 栏目胶囊的横向滚动边缘渐变遮罩（左右淡出提示可滚）、右侧上下文子切换、展开式搜索框、无边框排序器与漏斗筛选 Popover（自定义高质感评分滑块轨道与滑块头、快捷评分预设如 `7.0+` / `7.5+` / `8.0+`）。
   - 自定义全局极细暗色滚动条，彻底告别 Windows 默认粗灰滚动条。
3. **海报画廊与「影院排期日历感」升级**：
   - 打磨杂志级大数字月份排期头（更协调的字号/字重/字距、月份与年份排版节奏、细腻的紫光渐隐分割线）。
   - 精雕海报卡片细节：更自然的海报暗角渐变曲线、更协调的左上角时间/数字版胶囊（精致圆点辉光、清晰对比度）、右上角已订阅徽章、Hover 态微光内描边与操作条玻璃质感、无海报时的精致电影占位封面（告别生硬文字块）。
   - 优雅的加载骨架屏（细腻低对比度 shimmer 光扫动画）与精致的空态插画/引导排版。
4. **详情弹窗 & 运行日志终端升级**：
   - **详情弹窗**：升级为更具电影感的排版（例如顶部柔和暗化海报氛围光晕/清晰左右分栏、更有呼吸感的标签行与元数据网格、优雅的简介排版、层次清晰的「加入订阅 / 忽略这部 / 忽略整系列」操作区，支持宽屏舒适阅读）。
   - **日志终端**：美化为精致的暗色开发控制台风格（清晰时间戳、级别色条、消息高亮、顶部状态栏）。
5. **窗口缩放与拖动微交互**：
   - 精修右下角缩放手柄视觉细节（平时克制极淡，悬停微光提示），拖动/缩放过程干净利落无文字误选、无残影。

### 4.3 美化时的性能与兼容底线（不得回退）
- 不得给卡片列表内的每个 `.sc-card` / `.sc-date-pill` / `.sc-hover-actions` 加 `backdrop-filter`（仅允许在 Popover 浮层、详情弹窗遮罩等极少数全局浮层上适度使用）。
- 不得对 `.v-overlay__content` 写入 `transform`。
- 不得引入任何外部字体/CDN 依赖（完全离线自包含在联邦产物中）。
- 不得让编译产物携带未使用的 Vuetify 全量 CSS（保留 `vite.config.js` 的 CSS 过滤规则）。

---

## 五、交付、构建与验证要求

1. **版本升级**：完成核查修复与界面美化后，统一升级版本号至 **`v1.5.0`**（同步更新 `plugins.v3/sequelcalendar/__init__.py`、`package.json`、仓库与 `/config/plugin-repo` 两处 `package.v3.json`（保留 `YingdianSign`）、插件与仓库两处 `README.md`、`tests/test_sequelcalendar.py` 中的版本断言）。
2. **前端验证与构建**：
   - 在本机运行 `npm.cmd test` 确保全部前端单测通过（并为你修复的边界问题补上测试用例）。
   - 运行 `npm.cmd run build` 生成全新 `dist/assets/`，同步更新到仓库、`/config/plugin-repo/plugins.v3/sequelcalendar` 与 `/app/app/plugins/sequelcalendar`。
3. **后端全量测试、热重载验证与推送**：
   - 运行：
     ```bash
     docker exec moviepilot-v3 bash /config/local_plugins/sync_javorganizer_github.sh "<commit message>"
     ```
     确认全仓 118+ 项单测全绿、脱敏扫描 clean、推送至 `origin main`。
   - 检查 `/config/logs/moviepilot.log` 确认 `moviepilot-v3` 成功热重载 `SequelCalendar` 新版本且零报错。
4. **回写协作文档**：
   - 将你的**核查发现清单、修复项、界面美化清单、实测结果与新版本状态**追加记录到 `/config/local_plugins/JavOrganizer/docs/HANDOFF.md`，让 Antigravity / Codex / Claude Code 三端继续无缝衔接。
