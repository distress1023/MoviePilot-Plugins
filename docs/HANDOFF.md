# MoviePilot-Plugins 多端协作交接本（HANDOFF）

> 本文件仅记录架构、版本状态、已合入定制改动、已知问题与协作规范，**严禁写入任何 API Key、Cookie、Token、密码或内网真实 IP**。  
> 每次开工前先阅读本文件最新状态；每轮有意义的改动、测试或发布后请追加更新记录。

---

## 一、环境与关键路径（NAS 单一真源）

- **主容器 / 数据库容器**：`moviepilot-v3` / `moviepilot-v3-postgresql`（库/用户：`moviepilot`）
- **Git 仓库路径**（`distress1023/MoviePilot-Plugins`，`main` 分支）：
  - 容器内：`/config/local_plugins/JavOrganizer`
- **本地插件市场路径**（修改后 MP v3 自动热重载）：
  - 容器内：`/config/plugin-repo`
- **运行中插件目录**：`/app/app/plugins/javorganizer`
- **插件数据目录**：`/config/plugins/JavOrganizer/`（`history.db`、`cloud115.db`、`cache.db`、`ed2k.db`、`mteam.db`）
- **插件配置表**：PostgreSQL `plugininstance`（`source_plugin_id='JavOrganizer'`，`config_data` JSON）
- **标准测试 + 脱敏扫描 + 提交推送脚本**：
  ```bash
  docker exec moviepilot-v3 bash /config/local_plugins/sync_javorganizer_github.sh "<commit message>"
  ```
- **上游参考仓库**：`https://github.com/wei9527633/MoviePilot-Plugins`（已合入至其 `v1.5.5` 的解析与字幕增强）

---

## 二、当前各插件版本（截至 2026-12-27）

| 插件 | 目录 | 当前版本 | 备注 |
| :--- | :--- | :---: | :--- |
| **MediaTidy (`JavOrganizer`)** | `plugins.v3/javorganizer` | **`v1.5.14`** | 115 同名换新、旧版回收重试、无视频目录自下而上清理与入口保护，保留 Gemini 自动切换及 ED2K 定制 |
| **续集日历 (`SequelCalendar`)** | `plugins.v3/sequelcalendar` | **`v1.2.0`** | 最新 commit `4830ac1`；独立 Vue 3 海报墙日历、三维联动计数、50/100/全部、实时日志、纯手动点订 |
| **CustomSiteLogin** | `plugins.v3/customsitelogin` | **`v1.8.6`** | 已移除颠影；色花堂恢复 MP CookieCloud 并兼容 `.org`/`.net` |
| **EmbyRating** | `plugins.v3/embyrating` | **`v1.1.0`** | Emby API 直连双评分库 |
| **Ed2kFileNotify** | `plugins.v3/ed2kfilenotify` | **`v1.0.0`** | 本地文件 eD2k 链接与通知 |
| **YingdianSign**（仅本地 `plugin-repo`） | `/config/plugin-repo/plugins.v3/yingdiansign` | **`v3.0.5`** | 来源 `marvin-ke/moviepilot-plugins` |

---

## 三、MediaTidy 必须保留的专属改动（切勿用上游直接覆盖）

1. **`ed2k.py` 与界面风格**：保留独立 `ed2k_tab`、`/ed2k*` API、延迟删种保护、10 标签页紫光玻璃固定 `580px` 界面与 `MediaTidy` 名称。
2. **不引入 `tg_bot.py`**：按用户要求保持剔除状态，不合入上游独立 TG 机器人代码。
3. **定制修复清单（`v1.5.1`–`v1.5.10`）**：
   - `v1.5.1`：`parser.py` 支持 `-A/-B/-C/-D/-E/-F` → `-CD1~-CD6` 及兄弟 `-C` 消歧（单文件 `-C` 仍判中字）；`router.py` 渲染文件夹名自动剥离分集号。
   - `v1.5.2`：115 目录遍历连续 `list_files` 失败 3 次自动熔断 + 停用即时中止。
   - `v1.5.3`：修复 `_send_plugin_notify` 抛出 `NameError`。
   - `v1.5.4`：`router.py` 新增 `{actor_dir}` 变量（单女优 `{女优名}`，多女优 `多人合集/{女优1,女优2,女优3}`，超 3 人加 `等`）。
   - `v1.5.5`：合入上游脏文件名番号解析 + 迅雷字幕严格门禁与哈希名正文验真兜底。
   - `v1.5.6`：修复静态方法 `_scan_u115_manual_targets` 误用 `self._enabled`。
   - `v1.5.7`：`cloud115.py` `scan_watch_dirs` 升级支持 3 层嵌套目录。
   - `v1.5.8`：改为 DFS 深度优先 + 单轮上限（`max_candidates=30`）分批边扫边整理。
   - `v1.5.9`：新增 6 小时已扫空/全跳过叶子目录缓存 + `max_dirs=500`，防止分批扫描死循环重扫旧目录。
   - `v1.5.10`：skip cache 持久化到 `cloud115.db` 的 `cloud115_state`（逐叶子增量落盘，重启/热重载不丢）+ `skip_cache_ready` 标记；`risk_cooldown_until` 冷却持久化与冷却期静默（缓存就绪时直接跳过；未就绪时仅静默预扫不移动不通知）；修复 `_notify_115_risk_cooldown` 缺 `timedelta` 导入导致告警抛 `NameError`；风控中断轮不再重复发“本轮完成 0 成功”通知。

---

## 三点五、续集日历（`SequelCalendar v1.2.0`）架构与维护规范

- **定位与红线**：个人 Emby 媒体库专属续集日历。**严禁自动创建 MoviePilot 订阅**——定时任务仅增量扫描并可选推送提醒，**必须仅在用户手动点击卡片/详情页「订阅」按钮后**，才通过 `POST /plugin/SequelCalendar/subscribe` 调用 `SubscribeChain().add()`。
- **默认监控的 7 个 Emby 栏目**：`外语影片`、`外语剧集`、`日韩剧集`、`华语电影`、`华语剧集`、`动画电影`、`动画剧集`（自动排除综艺纪录片/B站视频/演唱会/成人库）。
- **核心文件**（`plugins.v3/sequelcalendar/`）：
  - `emby_reader.py`：只读 Emby HTTP 客户端，自动复用 `MediaServerHelper` / `SystemConfigOper` 已启用的 Emby 配置，一次性分页拉取 `Movie,Series` 与 `Season` 精确季号（7 库 ~4,650 部影视实测耗时 ~2.3s）。
  - `store.py`：SQLite 数据与缓存库（运行路径 `/config/plugins/SequelCalendar/sequel_calendar.db`，表：`tmdb_movie_cache`、`tmdb_collection_cache`、`tmdb_tv_cache`、`sequel_items`、`meta_state`、`run_logs`）；实现 `get_faceted_counts()` 三维联动统计、`query_items(page_size=0)` 全量显示与多种排序。
  - `scanner.py`：先扫剧集并提前落盘、再并发扫电影系列并比对 Collection；支持分层 TTL（已完结剧集 & 5 年以上独立老片 30 天、系列电影 3 天、连载剧 24h）及双通道实时日志。
  - `__init__.py`：`get_render_mode() -> ("vue", "dist/assets")`，提供 `/config`、`/items`、`/logs`、`/logs/clear`、`/subscribe`、`/ignore`、`/scan`、`/stop`、`/sync_subscribes`、`/status` REST API；打开日历每 20s 节流自动对齐 MP `SubscribeOper` 订阅状态。
  - `src/components/Page.vue` & `Config.vue`：独立 Vue 3 Module Federation 前端（Vite 5 + `@originjs/vite-plugin-federation`）。
- **前端改动构建要求**（容器与 fnOS 宿主机均无 Node.js）：
  - 修改 `src/` 后，需在有 Node.js 的本机（Windows 下用 `npm.cmd install && npm.cmd run build`）编译生成 `dist/assets/`（含 `remoteEntry.js`），切勿提交 `node_modules/` 与 `package-lock.json`。
  - 同步到 `/config/local_plugins/JavOrganizer/plugins.v3/sequelcalendar`、`/config/plugin-repo/plugins.v3/sequelcalendar`、`/app/app/plugins/sequelcalendar`，并更新两处 `package.v3.json`，提示用户浏览器 `Ctrl + F5` 强刷加载新联邦 JS。
- **单元测试**：`tests/test_sequelcalendar.py`（全仓当前共 **91 项单元测试**，运行 `docker exec moviepilot-v3 bash /config/local_plugins/sync_javorganizer_github.sh "<msg>"` 自动执行全量单测 + 脱敏扫描 + 提交推送）。

---

## 四、当前运行配置摘要（脱敏）

- `target_storage`: `115网盘Plus`
- `cloud115_watch_dirs`: `/最近接收`（`move` 模式）
- `target_115_root`: `/MP下载/岛国动作片`
- `folder_template`: `{actor_dir}/{date}.{stem}`，`file_template`: `{stem}`
- `multi_actor_threshold`: `1`，`multi_actor_label`: `多人合集`，`unknown_actor`: `未知女优`
- `routing_rules`: 仅启用 `domestic => /MP下载/岛国动作片/国产传媒/{brand}`
- `dict_pack_enabled`: `true`，`dict_pack_skip_titles`: `true`

---

## 五、当前运行现场与待办（2026-12-23 07:46）

- **昨晚战绩**：`2026-12-22 21:00` → `2026-12-23 03:37` 已成功整理 **`1,476` 部**（0 失败）；`03:37:04` 触发 115 小时访问上限（`QPH=2365`）冷却 3600s。
- **上午进展**：`v1.5.9` 在 06:42–07:28 完成 3 轮扫描（前两轮各扫 500 个旧目录 0 候选），第 3 轮于 `07:28:16` 首次锁定 **30 部新片**（`SDMF-055` 等）；`07:28:20` 首次移动即触发 115 访问上限风控冷却 3600s（预计 **08:28** 左右恢复）。`07:31`、`07:34` 轮次靠内存缓存秒级重新锁定 30 部，但均因冷却失败；截至 07:45 `history.db` 仍 max id **1860**（成功 1857 / 失败 3），`cloud115.db` 仍 done 1688 / `skipped_exists=17` / `skipped_no_meta=4`。
- **v1.5.10 已发布并部署**：`07:45` 推送 commit `a76e357`（65 项单测 PASS、脱敏 clean）并同步到 `/config/plugin-repo`，`moviepilot-v3` 于 `07:45:40` 热重载成功（`加载插件：JavOrganizer 版本：1.5.10`、4 个服务注册正常，未重启容器）。因热重载清空内存缓存且持久缓存尚未建立，预计需要约 3 轮（500 目录/轮、每轮约 17 分钟）重新预扫并逐目录写入 `cloud115_state.empty_dir_skip_cache`，之后重启/热重载不再重扫。
- **待办**：观察 v1.5.10 在 08:28 冷区解除前后是否顺利消化 30+ 部待整理影片、`history.db` 是否突破 1860；检查 `cloud115_state` 新键（`empty_dir_skip_cache`、`skip_cache_ready`、`risk_cooldown_until`）是否按预期落盘；若再次触发 115 风控，确认冷却期不再每 3 分钟重复通知。
- **已知问题 1（Gemini API Key 失效）**：日志持续报 `Gemini 调用异常 (gemini-4-hydrogen): 401 UNAUTHENTICATED. API key not valid.`（07:28 又出现 2 次），当前自动降级 Google 翻译 / 离线词典包；需提醒用户在 MediaTidy 设置更换有效 Key。
- **已知问题 2（OneSTRM Webhook 403）**：已核实 OneSTRM 配置 `mp` 为 `no`（MP入库监控未启用）；需用户在 OneSTRM 设置页勾选「MP入库监控」并确保 MP 侧 Webhook POST 开启后，`/update_db/moviepilot` 才不再返回 403。
- **已知问题 3（TG 通知偶发超时）**：MP v3 `Telegram` 渠道与 `插件` 开关均已开启，日志仅 2 次短暂 SSL/读取超时且 34 秒内自动恢复；MediaTidy 现在冷却期内不再重复发送开始/完成通知。

---

## 六、开发与发布规范

1. 改动代码后同步更新 `plugins.v3/javorganizer/__init__.py`（`plugin_version`）、`package.v3.json`、`README.md`、`tests/test_core.py`、`tests/test_embyrating.py` 中的版本号与说明。
2. 同步复制到 `/config/plugin-repo/plugins.v3/javorganizer` 与 `/config/plugin-repo/package.v3.json`（排除 `__pycache__`）。
3. 必须通过 `sync_javorganizer_github.sh` 运行单测与脱敏扫描后再推送。
4. 未经用户明确同意，不得修改 `docker-compose.yml`、重启生产容器或提交任何敏感凭据。

---

## 七、交接日志

| 日期 | 端 | 摘要 |
| :--- | :--- | :--- |
| 2026-12-23 | Antigravity | 发布 `MediaTidy v1.5.9`（commit `87d3868`，61 项单测全 PASS）；建立本 `docs/HANDOFF.md` 供多端协作接力。 |
| 2026-12-23 06:47 | OpenCode | 接手核查 v1.5.9：热重载成功；第 1 轮扫描 06:04–06:21 达 max_dirs=500（500 次 list_files、0 候选）；第 2 轮 06:22 起扫约 175 个目录后，06:29:02 MoviePilot 被外部整栈升级至 3.3.8（非本端操作），06:37:47–59 全部重建启动，v1.5.9 于 06:39:16 重新加载，06:42:18 恢复扫描。重启前 history.db 仍 1860（成功 1857/失败 3），cloud115.db 仍 done 1688 / skipped_exists 17 / skipped_no_meta 4。发现：待跳过旧目录远多于 150，21:00 后 1493 条记录覆盖 1491 个唯一来源目录（均属 /最近接收/无码破解），实测前 676 个目录 0 候选；skip cache 仅内存，重启即清空。已知问题：OneSTRM mp=no（入库监控未启用，需在 OneSTRM 设置页开启）；Gemini 401 持续（01:12 后日志 1059 次）；Telegram 仅 2 次短暂超时且 34 秒内自动恢复。 |
| 2026-12-23 07:28 | OpenCode | v1.5.9 三阶段扫描结果：第 1/2 轮各 500 个目录（0 候选）；第 3 轮 07:28:16 首次锁定 30 部待整理影片（SDMF-055 等）；07:28:20 首次移动触发 115 访问上限风控冷却 3600 秒（预计 08:28 解除）；07:31、07:34 两轮借助内存缓存秒级重新锁定 30 部但均因冷却失败；history 仍 max 1860、cloud115 仍 done 1688 / skipped_exists 17 / skipped_no_meta 4。 |
| 2026-12-23 07:45 | OpenCode | 发布并部署 `MediaTidy v1.5.10`（commit `a76e357`，65 项单测全 PASS、脱敏 clean、已推送 GitHub）：skip cache 持久化到 `cloud115_state`（逐叶子增量落盘，重启/热重载不丢）+ `skip_cache_ready` 标记；持久化 `risk_cooldown_until`，冷却期内缓存就绪则跳过重试与通知、未就绪则仅静默预扫；修复 `_notify_115_risk_cooldown` 缺失 `timedelta` 导入导致风控告警 `NameError` 失效；风控中断轮不再重复发“本轮完成 0 成功”通知。已同步 `/config/plugin-repo`，MP 于 07:45:40 热重载加载 1.5.10 成功，未重启容器。 |
| 2026-12-24 14:55 | OpenCode | 修复「115网盘储存（P115Disk）」加载失败：MoviePilot 3.3.9 重建容器后，`p115client 0.0.9.6.5.1` 需要 `python-concurrenttools==0.1.8`（0.1.9 已移除 `threadpool_map`/`taskgroup_map`）；主进程内缓存了旧 `concurrenttools` 导致重装仍报 `threadpool_map` 导入错误，并残留 `prepared` 安装事务阻断重试。已重启 MoviePilot 后端进程（supervisor 自动拉起，未重启容器、未改 compose），启动恢复自动清理安装事务；`P115Disk 3.0.5` 安装并加载成功（`runtime_status=active`），`storage/list` 实测 200 成功；`P115StrgmSub 1.7.4` 与 `MediaTidy 1.5.10` 同步加载正常，`p115client 未安装` 告警消失。另：12-23 清理 jpg/nfo 残留目录任务收尾 1289 项（删除 1228、跳过 18、delete_failed 43）。 |

- **2026-12-25 (`v1.5.11`)**：在「刮削与翻译 → AI 模型」下拉项新增 `gemini-2.5-pro`、`gemini-2.5-flash`，并从 `DEPRECATED_GEMINI_PREFIXES` 移除 `gemini-2.5`（补齐单元测试）。实测当前用户新建免费 Gemini API Key 调用 `gemini-2.5-pro`/`gemini-2.5-flash` 返回 `404`（不再对新用户开放），`gemini-3.5-flash-lite` 返回 `429`，`gemini-4-hydrogen` 可正常返回译文。
- **2026-12-25 (`v1.5.12`)**：为 Gemini 翻译新增 `503 UNAVAILABLE` / `429 RESOURCE_EXHAUSTED` 自动秒切兜底（`gemini-4-hydrogen` ↔ `gemini-3.5-flash` 互为备选，两路均失败再降级免费 Google 翻译），并在设置页下拉项补充 `gemini-3.5-flash`，新增 3 项自动秒切回归单元测试。
- **2026-12-25 (`v1.5.13`)**：1) 升级 `is_cleanable_watch_subfolder`：整理完或扫描到不含视频文件且无真实子目录的残留目录（即便残留封面图/NFO/字幕/txt/torrent 等非视频文件）自动删除（历史批量清理每轮上限 50 个防风控，严格保护含视频或真实子目录的文件夹）；2) 修复 `scan_watch_dirs` 对 `depth >= 2` 且已扫完/达 3 层深度上限的目录未进 6 小时跳过缓存导致反复重扫旧目录的问题；3) 扫描汇总日志接入 MP 主 `logger`；新增 2 项回归单测。

- **2026-12-26 (`SequelCalendar v1.0.0`)**：新增个人 Emby 专属「续集日历」插件（`plugins.v3/sequelcalendar/`），默认追踪 7 个影视动画栏目（外语影片/外语剧集/日韩剧集/华语电影/华语剧集/动画电影/动画剧集），支持 TMDB 电影系列续集与剧集/动画新季探测、SQLite 分层缓存、多维筛选、忽略/恢复与手动点击加入 MP 订阅（绝不自动订阅）。
- **2026-12-27 (`SequelCalendar v1.1.0`)**：重构为独立 Vue 3 Module Federation 前端（2:3 海报墙 + 月份时间轴日历 + 详情弹窗 + 极简筛选搜索 + 终端风实时日志面板），补全扫描阶段主日志与 `run_logs` 持久化日志表，同步编译产物 `dist/assets/`。
- **2026-12-27 (`SequelCalendar v1.2.0`)**：实现三维联动精确计数（顶部 Tab / 类型 / Emby 栏目数字与当前结果 100% 一致）、每页条数可选 `50/页` / `100/页` / `显示全部` + 页码直跳、排序切换、防互斥空页、待定档卡片底部改显库内来源、TMDB 外链、自动对齐 MP 订阅状态及历史日志冷启动兜底。

- **2026-12-27（`MediaTidy v1.5.14`，Codex）**：将 NAS 已验证的两项 115 修复纳入正式版本。基线为 `a45bda0`，对应测试为 `tests/test_115_swap.py` 和 `tests/test_115_cleanup.py`。
  - **同名换新**。移动模式下由 `cloud115_replace_existing` 单独控制，默认关闭，本机已开启。先暂存旧视频，整理并核对新文件 ID、路径和大小，再回收旧版。回收失败将记录写入 `cloud115_state` 的 `pending_replacements:<storage>`，后续扫描复核后重试。保留 qB 和本地同名规则。
  - **目录清理**。移动模式开启清理后从子目录向上复查，保护监控根目录和 `cloud115_keep_dirs` 指定的转存入口。仅回收空目录及符合清理规则的附属文件目录。发现新文件、视频、未知内容或未清理子目录时保留。待清理目录不进入 6 小时跳过缓存，每轮最多尝试 20 个目录，尝试间隔 4 秒，失败后暂停本轮并等待下一轮复核。
  - **现场与发布核验**。此前已核实 51 部换新、旧视频回收及播放链接更新，另分 12 批回收 113 个历史残留目录。本次发布前全量单测 91 项通过，仓库、本地市场及运行目录的 MediaTidy 文件一致。MP 已热重载 v1.5.14 并注册 4 个服务。其他插件和本地市场独有条目均保留。
