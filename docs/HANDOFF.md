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
| **MediaTidy (`JavOrganizer`)** | `plugins.v3/javorganizer` | **`v1.5.15`** | 115 同名换新、旧版回收重试、无视频目录自下而上清理与入口保护，保留 Gemini 自动切换及 ED2K 定制 |
| **续集日历 (`SequelCalendar`)** | `plugins.v3/sequelcalendar` | **`v1.8.0`** | 「已订阅」以 MoviePilot 实际订阅清单独立生成并展示 Emby 精确入库集数/缺集；新片定档五视图、零票观察与数字版排期，仅手动点击订阅 |
| **站点自动签到 (`CustomSiteLogin`)** | `plugins.v3/customsitelogin` | **`v2.1.1`** | 新增线报酷（new.xianbao.fun）每日签到；保留色花堂（MP CookieCloud/手动多账号）与 Chiphell；未引入颠影 |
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

## 三点五、续集日历（`SequelCalendar v1.8.0`）架构与维护规范

- **定位与红线**：个人 Emby 媒体库专属续集日历。**严禁自动创建 MoviePilot 订阅**——定时任务仅增量扫描并可选推送提醒，**必须仅在用户手动点击卡片/详情页「订阅」按钮后**，才通过 `POST /plugin/SequelCalendar/subscribe` 调用 `SubscribeChain().add()`。
- **默认监控的 7 个 Emby 栏目**：`外语影片`、`外语剧集`、`日韩剧集`、`华语电影`、`华语剧集`、`动画电影`、`动画剧集`（自动排除综艺纪录片/B站视频/演唱会/成人库）。
- **核心文件**（`plugins.v3/sequelcalendar/`）：
  - `emby_reader.py`：只读 Emby HTTP 客户端，自动复用 `MediaServerHelper` / `SystemConfigOper` 已启用的 Emby 配置，一次性分页拉取 `Movie,Series` 与 `Season` 精确季号，并对多文件夹合并剧集回退 `Shows/{series_id}/Seasons` 补齐次目录新季。
  - `store.py`：SQLite WAL 数据与缓存库（运行路径 `/config/plugins/SequelCalendar/sequel_calendar.db`，表：`tmdb_movie_cache`、`tmdb_collection_cache`、`tmdb_tv_cache`、`sequel_items`、`meta_state`、`run_logs`、`relation_cache`、`premiere_cache`、`enrichment_cache`、`pending_dates`、`muted_families`）；列表变更与 `revision` 在同一事务内提交。
  - `cinema.py` 维护七库持有索引 `series_shelves`，按需读取并缓存 `cinema_cache`。
  - `scanner.py`：先扫剧集并提前落盘、再并发扫电影系列并比对 Collection；支持分层 TTL（已完结剧集 & 5 年以上独立老片 30 天、系列电影 3 天、连载剧 24h）及双通道实时日志。
  - `feeds.py`：Wikidata（衍生/同宇宙，过滤 `wd:Q2155186` 播放档期并取真实 `family_name`）+ AniList（动画关联 + 429 退避）+ TMDB Discover 双轨新片定档（未来定档 + 电影 120 天 / 剧集 90 天近期补漏、7 栏目差异门禁、每栏目 45 条候补池、外语电影 `digital_date` 数字版探测）。
  - `__init__.py`：`get_render_mode() -> ("vue", "dist/assets")`，提供 `/config`、`/items`、`/snapshot`、`/progress`、`/detail`、`/cinema`、`/libraries`、`/logs`、`/logs/clear`、`/subscribe`、`/ignore`、`/ignore/family`、`/scan`、`/stop`、`/sync_subscribes`、`/status` REST API；后台节流（20s）对齐 MP `SubscribeOper` 订阅状态。
  - `src/components/Page.vue`、`PosterWall.vue`、`PosterCard.vue`、`ReleaseStrip.vue`、`CinemaPanel.vue`、`Config.vue`、`ConfigEntry.vue`、`settingsSource.js`、`PerfStats.vue`、`calendar.js` 组成 Vue 3 Module Federation 前端：必须通过宿主官方 `emit('layout', { maxWidth })` 控宽，**严禁对 `.v-overlay__content` 写入 `transform`、严禁触发外层 `.v-card-text` 第二滚动条、严禁给卡片群加 `backdrop-filter` 或 `content-visibility: auto`**。
- **前端改动构建要求**（容器与 fnOS 宿主机均无 Node.js）：
  - 修改 `src/` 后，需在有 Node.js 的本机（Windows 下用 `npm.cmd install && npm.cmd run build`）编译生成 `dist/assets/`（含 `remoteEntry.js`），切勿提交 `node_modules/` 与 `package-lock.json`。
  - 同步到 `/config/local_plugins/JavOrganizer/plugins.v3/sequelcalendar`、`/config/plugin-repo/plugins.v3/sequelcalendar`、`/app/app/plugins/sequelcalendar`，并更新两处 `package.v3.json`（保留 `YingdianSign`），提示用户浏览器 `Ctrl + F5` 强刷加载新联邦 JS。
- **单元测试与专项交接文档**：全仓当前共 **167 项后端单测**（`tests/test_sequelcalendar*.py` 等）+ **27 项前端单测**（`npm.cmd test`）；提交推送运行 `docker exec moviepilot-v3 bash /config/local_plugins/sync_javorganizer_github.sh "<msg>"`。Codex 全面核查与界面美化专案规范见 `docs/CODEX_SEQUELCALENDAR_REVIEW_AND_UI.md`。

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
| 2026-12-28 17:52 | OpenCode | 发布并部署 `CustomSiteLogin v2.1.0`（commit `86719ca`，全仓 142 项单测全 PASS、脱敏 clean）：从上游 v3.3.0 移植线报酷（new.xianbao.fun）每日签到（新增 `xianbao.py`；支持 MP CookieCloud 本地/远程与手动 Cookie+数字 UID、首次核验自动绑定 UID、只读核验不提交、每 UID 每日一次持久化防重复、仅记录站点明确返回的积分回执、晚间查漏/汇总卡片与线报酷设置页/每日变化/详情展示）；色花堂与 Chiphell 原有功能及界面不变，未引入颠影；已同步 `/config/plugin-repo` 与 `/app/app/plugins` 并热重载 2.1.0（17:48:31）；生产配置 `enabled_sites` 追加 `xianbao`，注册 09:27/21:27 定时与当天首次启动补跑；17:51 首次核验提示等待同步线报酷登录 Cookie（当前 MP CookieCloud 本地快照缺失，需同步线报酷 Cookie 或手动填写 UID+Cookie）。 |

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

- **2026-12-27（`SequelCalendar v1.3.0`，基于 `ba977c3`）**。仅升级续集日历。NAS 于 09:57:35 热重载成功，仓库、插件市场、运行目录的文件一致。MediaTidy v1.5.14 三处指纹不变，本地市场独有的 YingdianSign 等条目保留。未重启容器。
  - **交互与渲染**。首次访问默认 50 条，保留显式选择全部。按可视网格行挂载卡片，保留月份时间轴、紫色界面、2:3 海报、详情和日志。角标改半透明底色，保留头部、弹窗毛玻璃。图片异步解码，复用 w342 缓存，低像素密度且开启省流时用 w185。
  - **接口与扫描**。原 `/items` 继续兼容。`/snapshot` 一次提供全量精简字段（含忽略条目），前端本地搜索、排序、计数和分页。简介单独请求，日志按需读取。可见页面在扫描时约 2.2 秒、空闲时约 30 秒串行检查进度，数据变化或扫描结束后再刷新快照。设置页异步获取栏目并缓存 5 分钟。批量读写 TMDB 缓存，跳过未变记录，降低进度落盘频率。
  - **手动订阅红线**。扫描、定时任务、后台状态同步均不会创建订阅。仅卡片或详情手动点击后通过 `POST /subscribe` 调用 `SubscribeChain().add()`。同步读取失败保留旧标记，扫描中的手动订阅优先于旧数据。测试仅使用模拟订阅，不触发生产扫描或创建真实订阅。
  - **验证**。容器隔离全仓 100 项单测、前端 5 项测试通过。用真实记录的脱敏排序字段对照 SQLite，240 组筛选、排序与计数一致。NAS 运行代码对生产库只读采样 50 次（不含网络、鉴权和异步同步），完整旧接口组装及序列化中位 41.12 ms，新快照 18.28 ms（537006 字节），进度 0.63 ms。633 个系列批读中位 20.75 ms。上线 WAL 生效，quick_check 正常，1061 条记录、4 条已订阅、0 条忽略。
  - **前端对照**。本机 Edge 无头模式加载新旧联邦构建，模拟 1061 条和图片，全部模式 1380×860，三轮初始双帧中位 228→49 ms，27 次切换双帧中位 165→33 ms，初始卡片 1061→16，滚动时最多挂载 64 张。滚动帧间隔 P95 有波动，不代表用户设备固定帧率。已验证窄屏换列、日志、翻页、手动操作和进度刷新。生产接口匿名访问返回 401，未取用登录凭据。
- **2026-12-27 (`CustomSiteLogin v2.0.2` & `MediaTidy v1.5.15`)**：
  1) `CustomSiteLogin` 基于上游 `v2.0.1` 升级至 `v2.0.2`：合入色花堂新版签到弹窗三步控频/响应跟踪与 `v2.0.0` 瘦身看板（站点一键切换 + 立即执行 + 近 30 天日历 + 22:30 晚间查漏汇总），彻底移除颠影模块并保留色花堂 MP CookieCloud 双来源、`.org`/`.net` 兼容与空 ID 自动生成；
  2) `MediaTidy` 合入上游 `v1.5.6`–`v1.5.7` 升级至 `v1.5.15`：手动整理「仅下载字幕」新增 `manual_rescrape_force_redownload_sub` 强制重下覆盖开关，qB 滞留补救新增 `stranded_rescue_enabled` 独立开关（默认关）并修正本地监控/滞留补救通知误报 115 文案。
- **2026-12-27 (`SequelCalendar emby_reader.py` 跨目录合并剧集季号修复)**：修复 Emby 跨目录合并剧集（如不同清晰度目录导致新季挂在隐藏副 `SeriesId` 下）时批量拉 `Season` 漏季的 Bug；通过 `ChildCount` + 孤儿 `SeriesName` 双重检测自动回退调用 Emby 聚合接口 `Shows/{series_id}/Seasons`，实测消除 10 部跨目录剧集（含《塔尔萨之王》S03/S04、《黑帮领地》S02 等）的已入库误报。

- **2026-12-27 续集日历 SequelCalendar v1.4.0**（基于 `3b69504`，合并工作区 v1.3.1）。保留跨目录合并剧集 `Shows/{id}/Seasons` 回查，`emby_reader.py` 与该提交逐字节一致。MediaTidy 仍为 v1.5.15。仅前端卡片或详情的订阅按钮可经 POST /subscribe 调用 SubscribeChain().add()，新剧 S01，正统新季按实际季号。扫描、提醒、同步、忽略不会创建订阅。
  - 固定高度、独立滚动、虚拟海报行、轻快照本地筛选。导航调整为即将上线、已上映、新片定档、已订阅、已忽略、日志。未定档默认静默，按扫描巡检，日期和海报齐备后可见。手动扫描先发现的定档变化也可由下一次开启提醒的定时扫描发送。可在详情忽略整个系列或宇宙，在已忽略页恢复。单部与整组独立记录。
  - 三阶段分开落盘。先正统，再以 Wikidata VALUES 每批 50–70 个真实 ID 分查 P4969、反向 P144 和共享 P179，动画走 AniList 后精确匹配 TMDB，最后使用 MP 原生 Discover。图谱有效期 30 天，新片按日缓存，七库按媒体类型和 TMDB ID 排重，默认近 14 天至未来 90 天，每栏目最多 20 条。无海报不展示。评分与人数仅筛已上映作品，剧集人数按全剧统计。已为旧版 302 个电影系列和 84 部剧集回填人数缓存，未改订阅或忽略状态。
  - 首轮实测命中 7 库的 3855 部电影和 795 部剧集，正统去除忽略后 1034 条（含背景巡检），图谱候选 279 条，已补齐 73 条，其中 72 条可见。新片 138 条，其中未来 58 条，57 条为零票。图谱和新片与已缓存库内 ID 交集为 0，跨来源重合为 0。前端即将上线 47、已上映 952、新片 138、已订阅 5、已忽略 12。订阅数增加来自识别已有订阅，扫描时段 PostgreSQL 新建 0 条。冷扫描用时 81.4 秒，AniList 在第 28 个源作品后返回 HTTP 错误，TMDB 部分目标无详情。保留成功缓存并分轮续查，发版前进一步降低 AniList 频率，交替优先查询动画剧集和电影。每轮最多 80 次关联详情请求，未覆盖全部来源前请勿将首轮视为全量宇宙。
  - 本机 Chrome 显示全部实测，952 条到 1 条再恢复，窗口均为 1279×1221，首屏挂载 42 张。搜索《法警小队》及清空的双帧时间分别为 25、43 毫秒。滚动采样 157 个帧间隔，P95 为 33.5 毫秒，超过 50 毫秒 3 次。点击版本号可开关本地诊断。以上为首轮浏览器样本，随后补了海报加载占位、全剧人数标识与限流处理。
  - 本机 npm 构建及前端 8 项测试通过，容器全量 116 项测试通过。源码、市场与运行目录同步，保留本地 YingdianSign，MP 自动热重载，无容器重启。发布使用仓库同步脚本做脱敏扫描和 main 推送。
- **2026-12-27 (`SequelCalendar v1.4.1`)**：接棒 Codex 修复抽检出的 5 项数据质量与体验缺陷：
  1) Wikidata `P179` 增加 `FILTER NOT EXISTS { ?group wdt:P31/wdt:P279* wd:Q2155186 / Q1191252 }` 及本地档期正则拦截，彻底消除 `wd:Q30020017`（tvN 周末连续剧）等电视台档期误判为同宇宙的污染，同时升级 `universe_v2:` 缓存前缀自动刷新旧脏缓存；过滤 `P144` 冷门小语种 0 票已播翻拍与 `Untitled ...` 未命名占位片；
  2) 「新片定档」拆分为 `upcoming`（`[明天, 今天+future_days]`，不卡 `vote_count`，每栏目独立保底配额 `per_library`）与 `recent`（`[今天-14天, 今天]`，强制 `vote_count >= 1`，独立配额 `max(4, per_library//3)`）两段独立查询，根治刚播片挤空未来 90 天大片与 0 票短剧混入；
  3) Wikidata 顺手拉取 `?glabelZh`/`?glabelEn` 写入 `family_name`（如 `漫威电影宇宙`），详情弹窗屏蔽按钮展示真实系列/宇宙名；
  4) AniList 新增 HTTP `429 Retry-After` 退避重试、每批改为 3 别名/6.5s 限流、关联详情每轮预算提升至 120；后端输出 `graph_coverage` 并在顶部副标题轻量展示衍生索引覆盖进度；
  5) 统一 `vote_average` 保留 1 位小数，并重编前端 `dist/assets/` 同步三处目录。
  - **v1.4.1 真实库实测验证**：`wd:Q30020017`（tvN 周末剧误报）归 `0`、`Untitled` 占位片归 `0`、多位小数评分归 `0`；新片定档落盘 **156 条**（未来定档 **124 条** + 近期热播 **32 条**，近期热播 0 票短剧归 `0`；外语影片未来 `2→20`、外语剧集 `3→14`、华语剧集 `2→10`）；AniList 全程零 429，衍生图谱增至 **276 条**（覆盖进度 `2413/8705 · 28%` 已写入 `graph_coverage`）；`family_name` 已正常显示 `漫威電影宇宙` / `DC宇宙 (影視系列)` / `全面攻佔系列` / `蝙蝠侠系列电影` 等真实宇宙名。
- **2026-12-27 (`SequelCalendar v1.4.2`)**：合入 Gemini 审校方案与零掉帧工程调优，完成双轨新片回看补漏与 Apple TV+ / Infuse 级版面视觉重构：
  1) **双轨新片回看 + 7 栏目差异门禁 + 数字版微标**：设置页新增可配 `movie_past_days`（默认 120 天）与 `tv_past_days`（默认 90 天）；电影回看使用 `release_date` + `with_release_type=3|4` + `primary_release_date >= 1 年内` 兼顾电影节佳作并防老片重映；落地 7 栏目差异化评分/票数/时长门禁 + `popularity.desc`/`vote_count.desc` 双路召回 + 每栏目 45 条本地候补池（前端点忽略平滑消失不顶位，底部提供「加载更多候补」按钮）；对近期外语电影探测 TMDB `release_dates` type 4/5 写入 `digital_date` 展示「数字版」微标；
  2) **Apple TV+ 级版面重塑（锁死 60fps）**：顶栏从 3 行压为极简 2 行（核心 4 Tab + 右上角忽略/日志/设置/关闭图标 + 筛选漏斗 Popover + 取消冗余分页条），海报墙升级为 5~6 列呼吸感画廊（172px 最小宽、20/26px 间距）、杂志级大数字月份排期头、常态零紫色按钮改为悬停浮现操作条（零卡片 `backdrop-filter` 防滚动掉帧，触屏保留右下角快捷 `+` 按钮）；
  3) **实测与测试**：前端 `node --test` 8/8 PASS + Vite 编译 747ms；后端真实库 `discover` 耗时 **15.8s** 落盘 **264 条**（未来定档 **124 条** + 近期补漏候补池 **140 条**），外语影片近期 14/14 全部探测到数字版发行日（`6.2–8.2` 分，含《一切如你所见》《我演洛奇》《夜店小子》《纸老虎》等），外语剧集 `7.1–8.9` 分、日韩剧集 `6.5–8.9` 分、动画剧集 `6.7–8.8` 分、华语剧集 30 部零误杀。
- **2026-12-27 (`SequelCalendar v1.4.3`)**：放大默认弹窗（`min(92vw, 1520px)` × `min(86vh, 1020px)`）、调紧凑海报尺寸至 `146px`（16/20px 间距，一屏 7–8 列 × 3 行）；新增按住顶栏拖动窗口、右边缘/底边缘/右下角拖拽缩放（`localStorage` 记忆宽高）、双击顶栏/按钮一键最大化还原（卸载自动还原宿主 `.v-overlay__content` 样式）；近期补漏分组头显示 `已展 X / 总 Y 部`。

### 2026-12-27（SequelCalendar `v1.4.4` — Antigravity）
- **彻底根治窗口打开抖动**：
  - 实查 MoviePilot v3 宿主 `PluginDataDialog.vue` 与 `style-Cus64uH0.css` 后，改用官方 `emit('layout', { maxWidth })` 在 `setup` 首帧同步落定弹窗宽度，彻底删除对 `.v-overlay__content` 的 `transform` 内联劫持（消除与 `dialog-transition` / glass 主题 `transform: none !important` 的帧级对撞，并修复详情弹窗/Toast `position: fixed` 被锁死在弹窗内的副作用）。
  - 挂载期间锁定宿主 `.v-card-text` `overflow: hidden`、内收默认高度至 `min(84vh, calc(100dvh - 64px), 960px)`，杜绝外层第二滚动条触发的 `ResizeObserver` 震荡；移除 `PosterCard.vue` 中与固定高度虚拟行冲突的 `content-visibility: auto; contain-intrinsic-size: auto 310px`（改为 `contain: layout style`）。
  - 桌面端顶栏（`48px`）与过滤条（`42px`）锁定单行不折行，`trackedLibraries` 预填默认 7 栏目、`loading` 初始为 `true`，彻底消除开窗首帧空态闪现与数据返回后工具栏折行跳变。
- **桌面级 1:1 拖动与缩放**：拖动顶栏或拖拉左/右/底边与右下角时锚定 `position: fixed` + `left/top`（绝不触碰 `transform`），实现 1:1 跟手缩放（彻底消除中心锚点弹跳与 `dx * 1.6` 偏移），补齐 `window.resize` 视口边界防越界及 `Esc` 优先关闭详情弹窗/筛选浮层。
- **整体验证与细节精修**：
  - 修复 `slicePremiereBench` 忽略计数全局扣减导致跨栏目误藏卡片的 Bug（改为按 `source_library` 独立记录，并允许清空至 0 不误顶第 21 张）。
  - 修复 `新片定档 → 全部` 下近期补漏分组头计数与候补总数不一致、`PerfStats.vue` 残留旧选择器（`.sc-poster`/`.sc-pill`/`.sc-select`）导致海报数恒为 `0/0` 以及位置遮挡缩放手柄、`toggleFamily` 缺少 `busyKey` 防连点锁、`Config.vue` 卸载未清理 `setTimeout` 等问题。
- **验证**：前端 `node --test tests/calendar.test.js` 8/8 通过，Vite 重新构建并同步至仓库、`/config/plugin-repo` 与 `/app/app/plugins/sequelcalendar`；后端 118/118 单测全绿，热重载无报错。

### 2026-12-27（SequelCalendar `v1.5.0` — Codex）

- **基线与范围** 从 `403121d` 上的 v1.4.4 升级。只修改续集日历与发版资料。保留 Emby 跨目录合并季号回退，`emby_reader.py` 与 `3b69504` 字节相同。仍只有用户点击卡片或详情订阅，才通过订阅接口加入 MoviePilot。未触发生产订阅、手动扫描或容器重启。
- **宿主兼容** 旧版固定、最大化和还原混用内联宽度与宿主事件，缩小视口会越界，窄窗还会解除内滚动。现由 Page 和 Config 在 setup 同步发出 `layout`，所有宽度变更均走同一通道。只在移动时固定定位与坐标，保留半像素原点，支持四边及右下角缩放、最大化还原、记忆尺寸。挂载时锁定外层滚动，关闭时恢复被改过的样式与监听器。未给宿主写 transform。联邦组件在执行 setup 前安装同包的作用域样式，避免独立 CSS 慢加载造成无样式首帧。
- **海报墙与一致性** 固定行高、二分选行、滚动跨出缓冲区时同帧重算，新列数缩短长列表时修正末端范围。卡片无背景模糊和可见性跳过。移除旧分页偏好与多余监听。候补按本次忽略的作品键、所在栏目和当前条件计数，切栏目不丢失，恢复后返还名额，清空后仍能加载更多。分组头在各排序下显示已展与候补总数。详情只合并简介，解决响应到达后清空海报的问题。补充失效图片占位、键盘焦点管理、Esc 优先关闭、浮层外点击与滚动隔离。
- **数据与并发** 修复并发点击扫描与停止信号丢失、设置保存中断任务、系列重复点击、错误状态误报成功和无效数值保存。启用状态变更过滤规则或时间窗口后刷新扫描结果。SQLite 读改写事务前置，覆盖进度与列表共用读取快照，摘要变化同步 revision。TMDB 缺失与取消时保留上次记录，不将临时失败缓存为空。电影近期查询同时约束发行窗口与首映日期，影展延迟发行仅对近期查询放宽至一年，未来按热度且不限票数。保留七栏目门禁、数字版、档期拦截和系列名称。429 兼容秒数与 HTTP 日期，保留服务端冷却期限，等待可中断。
- **界面** 曜石紫统一顶栏、排期头、海报暗角、筛选预设、栏目边缘、加载动画、日志级别、详情氛围光和设置卡片。设置使用自定义开关、栏目胶囊、数字步进器、固定底栏和失败重试。无外部字体与 CDN 依赖。
- **验证** Windows `npm.cmd test` 11/11，`npm.cmd run build` 成功。后端专项 32/32，全仓预检 125/125，待发布文件脱敏检查通过。专项在启用 ResourceWarning 后没有未关闭连接告警。独立跟踪 115 测试时发现 `javorganizer/cloud115.py` 有未关闭 SQLite 连接，本轮保持该插件原样，另案处理。
- **浏览器验证边界** 隔离 Chrome 加载实际联邦产物，模拟 MP 宿主、脱敏库内 1,566 条有日期和海报路径的条目、本地替代图片。1280×720、1440×820、1536×864、1920×960、2560×1320 各测 1.25 与 1.5 设备像素比，另测窄屏。桌面 7–8 列，外层无额外纵向滚动，四边拖拉、缩放还原、重新打开与设置返回通过。1536×864、1.25 倍下已上映 1,242 条，75 次滚动与跳转观测无空白，最多挂载 56 张，连续滚动帧间隔中位 16.7 ms、P95 16.8 ms。未测真实图片代理、原生系统 DPI 切换或生产浏览器主题，不将样本视为所有环境帧率保证。
- **部署** 19:56:54 MP 日志确认热加载 v1.5.0 并注册定时服务，未见相关 ERROR。仓库、市场和运行目录一致，市场保留 YingdianSign，MediaTidy 未变。旧页面若仍缓存联邦入口可 Ctrl + F5。

### 2026-12-28（SequelCalendar `v1.6.0` — Codex）

- 基于 `59bc6f8`。电影详情使用宽幅剧照、2∶3 海报、主创与演员、片长、类型及预告外链。先展示本地资料，按需请求已认证的 `/cinema`。无单季简介时明确标注「全剧简介」。操作区固定，点击时间线上的其他候选仅打开详情。
- 新增 `cinema.py`、`series_shelves` 和 `cinema_cache`。完整读取七库且扫描未中止时，按 Emby 实际 TMDB ID 和普通季号与 TMDB 合集、季列表求交，在一个事务内替换系列索引。电视季数表示有该季，不保证逐集齐全。衍生条目单列。快照只带未齐系列计数与唯一缺项键，详情读取对应成员。剧照与演职员按片或剧缓存 7 天，失败冷却 5 分钟，单实例最多 3 个并发查询，同一作品合并请求。
- 「已上映」增加「值得补齐」，优先单缺项，兼顾正统关系、持有比例、最新季、评分样本与数字版，订阅项置后。即将上线和新片定档增加七日排期，从明天起按七天分段，跳过空周。选择日期时复用原有联动计数。窗口内切换和同一浏览器标签页重开时，按作品键与行偏移恢复浏览位置。搜索词和临时日期不落盘。
- 保持宿主 `layout` 控宽、单层海报滚动、虚拟行和纯手动点击订阅。未修改 `scanner.py`、`emby_reader.py`，Emby 跨目录合并季读取与 `3b69504` 一致。未动 MediaTidy 或重启容器。
- 验证通过 Windows `npm.cmd test` 14/14、`npm.cmd run build`、NAS 续集日历后端专项 36/36、全仓后端 129/129 和脱敏检查。隔离 Chrome 在模拟 MP 宿主中加载实际联邦产物与库内数据副本，部分海报采用缓存替代图。已上映 1,242 条，连续滚动采样 100 帧未见空白，最多挂载 64 张。搜索清空、切换和重开恢复到 3,100 px。窄屏至 390 px 与桌面检查未见外层第二滚动条，无写请求。未在生产浏览器主题下测帧率。
- 05:05:19 MP 热加载 1.6.0 并重新注册原定时扫描，未见相关报错。仓库、插件市场及运行目录一致，市场保留 YingdianSign。只读复核七库 3,855 部电影和 795 部剧集后初始化系列索引，共 1,428 组，其中 487 组未齐、313 组只缺一部或一季（含未上映）。实际库校验通过，抽查《匹兹堡医护前线》2/3 季、《阿凡达》3/5 部，订阅标记保持 7 条。

### 2026-12-28（CustomSiteLogin `v2.0.3` — Antigravity）
- 修复 22:30 晚间每日汇总中色花堂账号报 `复核异常 (TypeError)`：`review.py` 调用 `notification.format_sehuatang_block(name, uid, row)` 与 `notification.py` 2 参定义不匹配；现改为 `format_sehuatang_block(name, result, uid=None)` 并在异常时输出 `logger.warning`。
- 顺手修复 AST 核查发现的 `__init__.py` 多站汇总引用缺失的 `notification.format_multi_site_summary`。
- 同步至仓库、`CustomSiteLogin-share`、`/config/plugin-repo` 与 `/app/app/plugins/customsitelogin`，补充晚间汇总回归单测并热重载验证。

### 2026-12-28（SequelCalendar `v1.6.1` — Codex）

- 从 `9eeeeb5` 开始开发，合并发布时保留了 `19f044a` 的 CustomSiteLogin 变更。用户截图中的四个紫点来自 MP 的 PluginDataDialog 和 PluginConfigDialog。宿主先请求 `plugin/page` 或 `plugin/form` 来确认渲染模式，随后才加载联邦组件。旧版使用宿主 switch 事件，来回切换会销毁、重开弹窗并重复显示加载框。
- Page 与 ConfigEntry 统一交给 Page 管理弹窗，设置在原窗口内打开。海报墙在设置期间保持挂载、隐藏并禁用交互，返回不丢搜索、滚动、筛选、位置和大小。仅首次显示日历或保存后返回时主动刷新快照，保留既有后台轮询。设置草稿和已保存配置隔离，预读与点击共享正在执行的读取。配置、可用栏目只在窗口内分别短存 30 秒和 5 分钟，失败可重试，保存以服务端返回为准。
- 保留 MP 两个联邦入口、宿主 layout 控宽和单滚动容器。复用同一份样式和主体代码，移除重复 CSS 引用，前端资源按版本缓存，并行加载联邦辅助模块。首次从 MP 打开插件时，宿主在插件挂载前的加载提示仍可能短暂出现。未修改 MP 宿主、其他插件、订阅逻辑或容器服务。
- Windows 前端 18/18、Vite 构建、容器日历后端 36/36 与候选文件脱敏预检通过。隔离 Chrome 加载正式构建与 1,664 条真实记录副本，模拟 MP 宿主和设置请求。连续往返 12 轮，宿主 switch 事件为 0，日历快照读取 1 次，保持 3,100 px 滚动位置。验证直接从设置进入、未保存返回、保存并扫描、失败重试和 1440/1024/400 px 视口，未触发生产扫描或订阅。
- 06:08:23 MP 热加载 v1.6.1 并注册原扫描任务，未见相关错误。仓库、本地市场与运行目录校验一致，保留 YingdianSign。发布脚本执行全仓测试、脱敏扫描及推送。

### 2026-12-28（SequelCalendar v1.6.1，MoviePilot 开窗加载态修正 — Codex）

- 补正上一节的验证范围。v1.6.1 解决了窗口内的设置往返。用户从「我的插件」关闭再打开时，MP 仍会为每次点击新建 PluginDataDialog，先呈现带标题、四个紫点和悬浮齿轮的小卡片，再等待 `plugin/page/SequelCalendar` 判断渲染模式。Vue 远程模块挂载前还可能依次出现空卡片和宿主默认骨架。这几个阶段均早于 Page.vue。
- 在这台 NAS 通过 MP 官方附加样式设置 `UserCustomCSS` 应用 [开窗样式](./SequelCalendar-open.css)，原值为空。只匹配 `aria-label="续集日历"` 对话框的上述三种加载结构。普通打开直接显示日历，慢于 450 ms 在遮罩上显示轻提示，仍能按 Esc 或点遮罩取消。保留宿主鉴权、失败/重试、@layout 控宽与日历自己的骨架屏，不修改宿主文件、插件、订阅、定时任务或其他设置，未重启容器。仓库、市场和运行目录仍为 v1.6.1。
- 这是本机 MP 设置，刷新一次 MP 网页后生效。迁移或恢复时把上面的 CSS 附加到 MP 附加样式中，保留其他内容。回滚只删除 `SequelCalendar open v1 - begin` 至 `end` 标记块再刷新。MP 更新后如弹窗标签或加载结构有变化，复核选择器。插件市场安装本身不会修改系统样式。
- 已验证设置 API 逐字回读和数据库持久化。隔离 Chrome 使用 NAS 当前 MP 前端、实际对话框服务与日历联邦构建，模拟数据请求和慢加载。在 2560×1272 玻璃主题下冷开一次、关闭后重开 6 次及 3 次设置往返，另测 400×860 窄屏。逐帧观察到三种宿主加载态的可见帧数均为 0。宿主请求失败、重试恢复、Esc、遮罩关闭、其他插件对照均通过。未操作用户已登录的标签页。

### 2026-12-28（SequelCalendar v1.7.0 — Codex）

- 基于 52b0762。旧版新片定档在近期 Discover 和本地入选时两次限制评分人数，影片上映当天可能从未来排期直接消失。加入最近 30 天的无最低票数查询，以及近 90 天的零票独立查询。未来窗口按需最多取 5 页，排除已入库、正统和衍生、无图、无有效片名和日期及杂项，继续保留原分栏目口碑查询和数字版探测。
- 近 14 天与第 15 至 30 天分阶段放宽低样本门槛，零票作品独立占用名额。上轮待观察作品收到首票后可在「全部」继续查看。每日扫描先复用 Discover，榜外观察作品轮流用 TMDB 详情复查，每轮最多 24 部，未轮到或接口异常保留已知状态。90 个自然日从首映、首播或已经到来的更新数字版日期起算。新片请求串行控速。
- 新片定档设「即将上映」「最近上线」「暂无评分」「口碑补漏」「全部」。最近上线优先采用已经到来的数字版日期。暂无评分按热度排列。口碑补漏沿用分栏门槛并至少 6 分、5 票。分组有交叉，全部按媒体类型和 TMDB ID 去重。零票与有票候补分开计算，保留按栏目展开、忽略和恢复。海报标出今日新增和暂无评分，详情显示暂无评分。保留单宿主弹窗、@layout、虚拟滚动及原有 MP 附加样式。
- 07:43:47 NAS 热加载 v1.7.0。只用插件配置接口改了 future_days 从 90 到 120、per_library 从 20 到 40。电影回看 120 天、剧集回看 180 天未改。07:47:16 首轮扫描完成，耗时 195 秒。新片落盘 743 条，1 条已忽略。可见总数 291 → 742，即将上映 123 → 230，最近上线 202，暂无评分 320（首批 255，候补 65），口碑补漏 165。按旧统计口径从今天减 14 天至今天，首映/首播 10 → 99，其中电影 2 → 32。《狼人魔咒》《跨界任务2》《国王》《谜藏真相》均已收录。743 条按类型与 TMDB ID 唯一，与七库电影/剧集缓存、正统和衍生条目无交集，未见缺图或空日期。原正统扫描 5 次 TMDB 读取不完整，1 个关联详情缺失，保留旧缓存。新片阶段无报错。
- Windows npm.cmd test 20/20 和 Vite 构建通过，候选后端专项 37/37。隔离 Chrome 使用 NAS 实际前端产物和扫描后快照检查五视图、计数、零票详情和 350–1920px 视口，未见外层溢出。测试使用缓存图片，部分布局检查用了替代海报。无登录会话的独立图片代理请求返回 401，交付预览只用匹配的三张缓存海报。保留手动点击订阅，现有订阅标记仍为 7 条。仓库、市场与运行目录一致，保留 YingdianSign，未改 MediaTidy、Emby 读取或容器服务。发布使用统一脚本执行全仓测试、脱敏检查并推送。
- 发布复核确认 v1.7.0 对应 GitHub `main` 提交 `d49d668`。统一发布脚本全仓后端单测 132/132 通过，脱敏扫描通过。推送后核对远端提交与 NAS 本地 HEAD 一致，工作区干净。

### 2026-12-28（SequelCalendar v1.7.1 — OpenCode）

- 修复《流人》S06 与电影《克里夫·布斯的惊险再冒险》已入库仍留在「已上映 · 待补齐」：根因是 TMDB 有 5 次读取不完整时最终同步关闭 `prune_missing`，历史正统续集条目一律保留。`__init__.py` 在完整、有效、未中止的 Emby 快照后从 `all_movies`/`all_shows` 构建精确持有键（电影按 TMDB ID；剧集按 TMDB ID + 实际持有正季号，跨目录取并集，不按片名/最大季号/整剧推断）；`scanner.py` 最终同步将该集合传入；`store.py` 在同一事务内独立撤下 `origin='sequel'` 且确认持有的待补齐项，即使 `miss_count > 0` 也生效，同时保留单项忽略、系列静音、已订阅状态及非正统来源键，并同步更新 revision、计数与 `pending_dates`。Emby 读取失败、分页截断、必要栏目不全或扫描中止时不传持有键；早写阶段保护不变。摘要新增 `owned_removed`/`tmdb_misses`，日志记录确认入库撤下数与 TMDB 缺失数。
- 回归与发布：新增 `tests/test_sequelcalendar_owned_cleanup.py`（7 项，覆盖 5 次缺失下撤下已入库 S06/电影并保留 S07 与其他旧候选、跨目录季号并集与断档、电影/剧集同数字 ID、零缺失清理、中止与 Emby 失败保护、重复同步幂等、忽略/订阅/静音与扩展状态保留、计数与待发提醒）；更新既有版本断言与文档/清单。Windows 前端 20/20 与 Vite 构建通过，容器全仓 149/149 后端单测通过、脱敏 clean。提交 `57c187b` 已推送 `main`（含审查记录 `docs/OC_SEQUELCALENDAR_OWNED_SEASON_REVIEW.md`）。
- 部署与实测：同步 `/config/plugin-repo/plugins.v3/sequelcalendar`、`/app/app/plugins/sequelcalendar` 及本地市场 `package.v3.json` 的 SequelCalendar 条目，22:48:57 热重载 v1.7.1。约 22:50 发起一次完整扫描，22:52:29 完成（142.3s，无中止/错误）：`owned_removed=2, tmdb_misses=5`，正统续集 1034→1032，released 882→880，`tv:95480:s6` 与 `movie:1457866` 已从 `sequel_items` 删除，复核 SQL 交集为空；忽略/订阅/静音标记与 MP 订阅未变更。未修改其他插件、未重启容器，保留 YingdianSign。

### 2026-12-29（SequelCalendar v1.7.2 — OpenCode）

- 按 12-29 交接实现「Emby 已确认入库且 MoviePilot 订阅仍有效时只在『已订阅』显示」：`sequel_items` 新增 `is_owned`（迁移默认 0；快照逐条返回 `is_owned` 及 `owned` 布尔别名）；`sync_sequel_items` 在同一事务按 `build_owned_item_keys` 精确键更新全部来源条目的入库标记并递增 revision，同时清理已入库项的 `pending_dates` 并过滤其新增通知；原有清理、忽略/静音/订阅状态保留不变，`remove_owned_extras` 改为优先按精确键匹配（S06 入库不误伤未持有季）。`_build_where`、`get_faceted_counts`、`query_items` 与 `/status` 采用同一归属规则：已入库项不再进入待补齐/即将上线/待定档/日历与对应分面计数，仅在订阅仍有效时进入「已订阅」；静音系列与忽略项按既有口径归入忽略且不计入待办。`calendar.js` 的列表、Tab、类型、栏目、新片范围、候补池与七日排期共用入库归属条件；`Page.vue` 读取逐条入库标记，`CinemaPanel` 关联作品列表同步隐藏已入库项（当前详情除外）。未新增/取消/改写任何 MoviePilot 订阅，创建订阅仍仅限手动点击。
- 回归与发布：新增 `tests/test_sequelcalendar_owned_display.py`（7 项：快照/别名、前后端归属与各 tab 分面对账、搜索与分页、订阅结束/移出库恢复、忽略项、Emby 中止与失败/订阅查询失败保留状态、含 5 次 TMDB 缺失时入库标记与待发提醒清理）；`calendar.test.js` 新增 5 项（25/25 通过，覆盖 S06 入库/未入库 S07、前后对比计数各减 1 且已订阅不变、新片范围/候补池/七日排期排除、订阅结束/忽略/静音、全维度分面对账）；既有 v1.7.1 清理/防误删回归保留。全仓 156/156 后端单测通过，脱敏扫描 clean；提交 `42fad64`（v1.7.2）与 `b23cda6`（关联清理精确键）已推送 `main`。
- 部署与生产核验：同步仓库、`/config/plugin-repo/plugins.v3/sequelcalendar`、`/app/app/plugins/sequelcalendar` 与本地市场 `package.v3.json`（仅更新 SequelCalendar 条目，保留 YingdianSign 等），05:05:30 及最终代码 05:12:44 热重载 v1.7.2（三处文件一致、active）。用最终代码完成一次生产全量扫描（05:13:57，57.5s，无中止/错误）：`owned_removed=0, owned_status_changed=0, tmdb_misses=5`，正统续集 1032 条，revision 85；当前生产库 2467 条中 7 条有效订阅（均未被 Emby 持有，0 条 `is_owned=1`，已入库提醒 0 条），与 v1.7.1 已清理所有已入库项的现状一致，未改动生产订阅。
- 隔离验收（在生产库 sqlite 只读备份的临时副本上执行，未改生产库、未创建真实订阅）：将已订阅的 `tv:224372:s2` 标记为已入库后，`is_owned=1/owned=true`、revision 递增，日历总数 2445→2444、即将上线 290→289、已订阅保持 7，且该键从 released/upcoming/calendar 消失、仅保留在 subscribed；将已订阅的 `movie:1170608` 标记为已入库后，released 2039→2038、movie 类型 1660→1659、外语影片已上映 829→828、相关已订阅计数保持 4 不变；在副本上结束订阅后已入库项同时从 subscribed 与待补齐隐藏，再从 Emby 快照移除后 `is_owned=0` 并按原候选规则回到 upcoming（已订阅需有效订阅才恢复）。验证完成后删除临时副本。

### 2026-12-29（SequelCalendar v1.8.0 — OpenCode）

- 按 12-29 新交接改造成「以 MoviePilot 实际订阅为准」的订阅视图与 Emby 真实入库进度：新增 `subscriptions.py` 与 `subscriptions`/`subscription_progress`/`ignored_overrides` SQLite 缓存表；`sync_subscriptions` 以 MP 订阅 ID 为主键整表对账，另建 `item_key` 索引，精确按 TMDB 电影键或 `tv:{tmdb_id}:s{season}` 关联日历，多条同目标记录合并为一张卡片并保留全部 ID，非 TMDB/缺季号用 `mp:{id}` 保底并标「待匹配」；成功空列表清空视图，失败/不完整读取保留上次可信缓存并写同步错误状态，手动/自动同步均由 `_sub_lock` 串行且网络读取在 SQLite 写事务外。`_sync_flags` 同时维护现有候选行 `is_subscribed` 标记，手动订阅后立即写缓存并刷新进度。`store.snapshot/get_items_api/get_status_api/get_detail_api/get_cinema_api/query/facets` 全部基于同一订阅缓存合并视图：订阅列表独立于发现过滤/来源/窗口/海报/日期/忽略静音，仅订阅清单独有条目只进「已订阅」与（忽略后）忽略管理，不进入发现计数；订阅卡片详情/电影接口可独立打开，刷新时失效订阅自动关闭。`calendar.js`、`Page.vue`、`PosterWall.vue`、`PosterCard.vue`、`CinemaPanel.vue` 增加订阅归属与进度传递/展示，订阅视图不受未来窗口/回看/评分/待定档/来源开关影响，保留搜索、类型、栏目过滤，未映射栏目归入「未匹配栏目」使全部计数可对账。
- 进度：`emby_reader.py` 新增目标 TMDB 定向查询与目标季集信息读取（`Shows/{id}/Episodes`，保留并回退 `Shows/{id}/Seasons` 跨目录合并逻辑），`subscriptions.py` 按 `SeriesId/季/集` 去重、排除虚拟/缺失/无效媒体源/特别篇、按可信起止集号展开多集合并、跨目录与多版本只计一次；TV 用 TMDB 季集数与 MP `total_episode`/`start_episode` 互校（分段/中途订阅不当整季，集号超界/范围不明/冲突不宣称收齐），输出「已入库 X/Y 集」「已收齐 Y/Y 集」「已入库 X 集 · 总集数待定」「未入库/已入库」及「进度待核实」，详情附缺集数及缺集号；新订阅与完整 Emby 扫描刷新进度，失败/中止不覆盖旧值，进度变化递增 revision。
- 回归与发布（隔离结果）：新增 `tests/test_sequelcalendar_subscriptions.py`（11 项：16 目标/9 无候选行独立卡片、精确键/待匹配/多记录合并、三例进度 2/8、3/6、24/30 与缺集、同步生命周期/空列表/失败/不完整读取、忽略与订阅关系、发现选项独立、TV/电影进度与冲突/超界/多集/去重/排除、Emby 查询与回退、目标进度刷新失败保留、同步 API/自动节流）；`calendar.test.js` 增至 27/27（含进度文案与 16 目标在严格筛选下订阅清单不变）；全仓 167/167 后端单测通过、Vite 构建通过、脱敏扫描 clean。代码提交 `3cd2577` 已推送 `main`（含更新后的交接文档）。
- 部署与真实核对（不使用固定实时数字）：同步仓库、`/config/plugin-repo/plugins.v3/sequelcalendar`、`/app/app/plugins/sequelcalendar` 与市场 `package.v3.json` 的 SequelCalendar 条目；06:00:31 / 06:01:26 热重载 v1.8.0，三处文件一致、active；未重启容器、未改无关插件、未创建/取消/改写任何 MP 订阅。06:01 手动 `sync_subscribes` 返回 16 个订阅目标、进度刷新 16 条（0.66s）；与生产 MP `subscribe` 实时清单逐键对账：16 行=16 唯一目标（电影 10/剧集 6），缺失 0、额外 0；API `/items?tab=subscribed` 总数 16（电影 10/剧集 6），`/status` subscribed=16；三例实测：`tv:224377:s1` 已入库 2/8 集（缺 6 集，第 3-8 集）、`tv:243360:s2` 已入库 3/6 集（缺 3 集，第 4-6 集）、`tv:279405:s1` 已入库 24/30 集（缺 6 集，第 25-30 集），三者均在已订阅且不在 released/upcoming/calendar，电影订阅 `movie:1170608` 显示未入库，未入库订阅 `tv:224372:s2` 显示已入库 0/6 集。随后完成一次生产全量扫描（06:03:01，57.2s，无中止/错误；TMDB 缺失 5 条，正统续集 1032 条，revision 91），订阅缓存与 16 条进度保持不变。
- 隔离复核（真实生产快照副本 + 严格参数，不写生产）：把生产 `/snapshot` 的 2356 条合并数据与 16 条订阅分别按默认选项与 `future_days=90 / tv_past_days=14 / movie_past_days=14 / show_undated=false / minRating=9 / minVotes=5000 / relation=related / premiereScope=recent` 运行前端 `selectItems`：两次「已订阅」均为 16 条且键集完全相同（电影 10/剧集 6），栏目计数合计 16，其中「未匹配栏目」9 条仅来自无候选行的订阅卡片；三例文案/缺集与后端一致，搜索「哈利」命中 `tv:224377:s1`，外语剧集订阅过滤 2 条；三个样例在 released/upcoming/calendar/tbd/premiere 的严格结果中零泄漏。

### 2027-01-02（CustomSiteLogin `v2.1.1` — Antigravity）
- 修复 Chiphell 漏签一天后陷入「凌晨 00:00 抢跑死循环」的 Bug：
  - `retry.plan_chiphell` 改为仅对昨日发奖计算 24h 窗口，不再对跨多日旧发奖生成早已过期的历史窗口；
  - `retry_chiphell` 在当日未开始且无今日有效发奖窗口时，若尚未到达 `chiphell_cron` 当日首次触发时间（默认 `09:37`），直接返回 `waiting_schedule` 跳过，杜绝凌晨 00:00–05:51 连续撞站方 HTTP 567 耗光全天 5 次额度导致白天彻底停跑。
- 同步至仓库、`CustomSiteLogin-share`、`/config/plugin-repo` 与 `/app/app/plugins/customsitelogin`，补充回归单测并解锁今日 `chiphell_retry_v1` 实测验证。
