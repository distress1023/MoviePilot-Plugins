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

## 二、当前各插件版本（截至 2026-12-23）

| 插件 | 目录 | 当前版本 | 备注 |
| :--- | :--- | :---: | :--- |
| **MediaTidy (`JavOrganizer`)** | `plugins.v3/javorganizer` | **`v1.5.9`** | 最新 commit `87d3868`，61 项单测全 PASS |
| **CustomSiteLogin** | `plugins.v3/customsitelogin` | **`v1.8.6`** | 已移除颠影；色花堂恢复 MP CookieCloud 并兼容 `.org`/`.net` |
| **EmbyRating** | `plugins.v3/embyrating` | **`v1.1.0`** | Emby API 直连双评分库 |
| **Ed2kFileNotify** | `plugins.v3/ed2kfilenotify` | **`v1.0.0`** | 本地文件 eD2k 链接与通知 |
| **YingdianSign**（仅本地 `plugin-repo`） | `/config/plugin-repo/plugins.v3/yingdiansign` | **`v3.0.5`** | 来源 `marvin-ke/moviepilot-plugins` |

---

## 三、MediaTidy 必须保留的专属改动（切勿用上游直接覆盖）

1. **`ed2k.py` 与界面风格**：保留独立 `ed2k_tab`、`/ed2k*` API、延迟删种保护、10 标签页紫光玻璃固定 `580px` 界面与 `MediaTidy` 名称。
2. **不引入 `tg_bot.py`**：按用户要求保持剔除状态，不合入上游独立 TG 机器人代码。
3. **定制修复清单（`v1.5.1`–`v1.5.9`）**：
   - `v1.5.1`：`parser.py` 支持 `-A/-B/-C/-D/-E/-F` → `-CD1~-CD6` 及兄弟 `-C` 消歧（单文件 `-C` 仍判中字）；`router.py` 渲染文件夹名自动剥离分集号。
   - `v1.5.2`：115 目录遍历连续 `list_files` 失败 3 次自动熔断 + 停用即时中止。
   - `v1.5.3`：修复 `_send_plugin_notify` 抛出 `NameError`。
   - `v1.5.4`：`router.py` 新增 `{actor_dir}` 变量（单女优 `{女优名}`，多女优 `多人合集/{女优1,女优2,女优3}`，超 3 人加 `等`）。
   - `v1.5.5`：合入上游脏文件名番号解析 + 迅雷字幕严格门禁与哈希名正文验真兜底。
   - `v1.5.6`：修复静态方法 `_scan_u115_manual_targets` 误用 `self._enabled`。
   - `v1.5.7`：`cloud115.py` `scan_watch_dirs` 升级支持 3 层嵌套目录。
   - `v1.5.8`：改为 DFS 深度优先 + 单轮上限（`max_candidates=30`）分批边扫边整理。
   - `v1.5.9`：新增 6 小时已扫空/全跳过叶子目录缓存 + `max_dirs=500`，防止分批扫描死循环重扫旧目录。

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

## 五、当前运行现场与待办（2026-12-23 06:06）

- **昨晚战绩**：`2026-12-22 21:00` → `2026-12-23 03:37` 已成功整理 **`1,476` 部**（0 失败）；`03:37:04` 触发 115 小时访问上限（`QPH=2365`）冷却 3600s。
- **首要核查**：`v1.5.9` 已于 `06:01:44` 发布并触发热重载。接手后先检查 `moviepilot-v3` 日志、`history.db`（最新 ID 是否继续 > `1860`）以及 `cloud115.db`（重点关注 `skipped_exists=17`、`skipped_no_meta=4`），确认已跳过前 150 个旧空目录并继续消化剩余影片。
- **已知问题 1（Gemini API Key 失效）**：日志持续报 `Gemini 调用异常 (gemini-4-hydrogen): 401 UNAUTHENTICATED. API key not valid.`，当前自动降级 Google 翻译 / 离线词典包；需提醒用户在 MediaTidy 设置更换有效 Key。
- **已知问题 2（OneSTRM Webhook 403）**：补发 Webhook 返回 `HTTP 403 {"message":"MP入库监控服务未启用"}`，需确认 OneSTRM 侧是否启用 MP 入库监控服务。
- **已知问题 3（TG 通知偶发超时）**：MP v3 `Telegram` 渠道与 `插件` 开关均已开启，但日志偶发 `api.telegram.org Read timed out`；且 MediaTidy 仅在每轮开始/全部结束时发送汇总通知。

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
