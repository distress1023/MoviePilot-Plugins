# Emby 评分管理（MoviePilot v3 双评分库直连版）

通过 Emby API 直接读取已勾选媒体库的影片元数据并写回 `CommunityRating`（社区评分），在插件本地 SQLite 中独立维护 **TMDB 原分** 与 **豆瓣评分** 两套数据，支持随时无损切换并自动扫描补齐新增影片，**全程不触碰 `/strm` 目录、不生成 `.nfo`、不下载海报图片**。

- 本插件由 [DzAvril/MoviePilot-Plugins (v1.6)](https://github.com/DzAvril/MoviePilot-Plugins/tree/main/plugins.v2/embyrating) 迁移重构而来，独立适配 MoviePilot v3（`>=3.3.0,<4`），版本号与更新日志独立维护。

## 核心特性

- **零 `/strm` 写入、零刮削**：只调用 Emby API 更新 `CommunityRating` 字段，先读取完整 DTO 再局部更新并回读校验，绝不覆盖简介、演职员或其它字段，也不在本地产生任何多余图片或 `.nfo`。
- **本地 TMDB / 豆瓣双评分库**：
  - 初次扫到影片或新入库影片时，自动将当前 TMDB 评分备份至本地 SQLite (`emby_ratings.db`)。
  - **切回 TMDB**：优先读取本地备份（缺分且有 TMDB ID 时自动通过 MoviePilot `MediaChain.tmdb_info` 补查），零豆瓣请求秒级还原，并自动把新入库影片收进双库。
  - **切到豆瓣**：复用未过期的本地豆瓣评分，只针对新增或到期条目拉取豆瓣分数；逐条实时落盘，随时中断可断点续传。
- **免 Cookie 豆瓣双通道（防风控）**：
  - 优先通过 MoviePilot v3 内置 `DoubanApi().imdbid(...)` 用 Emby 的 `IMDb ID` 精准直查，其次回退 `movie_search` / `tv_search`（Frodo 移动端接口按片名+年份匹配）；豆瓣 Cookie 改为可选兜底，不再必须填写。
  - 按电影与剧集主条目扫描（不展开到每一集），内置可调请求间隔与温和退避。
- **冷门片保底机制**：查不到豆瓣评分的影片默认**保留原有 TMDB 分数不动**，不覆盖为空。

## 使用方法

1. 在「配置」页从下拉框直接选择你的 Emby 服务器与要管理的媒体库（例如勾选 `外语影片`、`华语电影`、`外语剧集`、`华语剧集` 等，避开成人/音乐库）。
2. 默认保持 `查无豆瓣评分时保留原 TMDB 分数` 开启，点击「保存配置」。
3. 打开「查看数据」页，可在顶部一键点击 **切到豆瓣**、**切到 TMDB** 或 **增量同步新片**；下方「双评分库」页签可检索每部影片的 TMDB 与豆瓣对照分数及当前生效源。

## 更新日志

### v1.1.0
- **架构重构为 Emby API 直连双评分库**：彻底移除本地 NFO 刮削与图片下载逻辑，改为直接通过 Emby HTTP API 读取媒体库列表与影片信息、仅安全回写 `CommunityRating`。
- **新增独立双库与断点续传存储（SQLite）**：`rating_store.py` 持久保存每部影片的 `tmdb_rating`、`douban_rating`、`active_source` 与历史记录；切回 TMDB 无需重爬，切换时自动补齐新增影片，豆瓣未命中时保留原分。
- **新增免 Cookie 豆瓣通道（`douban_provider.py`）**：接入 MP v3 内置 `DoubanApi().imdbid` 与 Frodo `movie_search`/`tv_search`，并加入可配置请求限速。
- **全新 Vue 3 前端**：配置页改为直接从 Emby 拉取媒体库多选；数据页新增实时任务进度条、一键切源/增量同步/停止按钮以及可筛选检索的「双评分库」视图。

### v1.0.0
- MoviePilot v3 首次独立适配发布：迁移至 `ScrapingChain` 刮削与 `MediaServerHelper` 刷新、接入原生 `get_service` 定时调度、修复别名解析/电视剧目录检测/无评分 TMDB 恢复落盘/关闭通知丢历史/电影剧集统计归零/Cron 校验/豆瓣 Cookie 解析与并发安全等 Bug。
