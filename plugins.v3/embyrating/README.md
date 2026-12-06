# Emby 评分管理（MoviePilot v3 适配版）

修改本地 Emby 媒体目录中的 NFO 评分文件，支持 **TMDB 原生评分** 与 **豆瓣评分** 一键切换、NFO 新建实时监控、目录别名记录与历史分页统计。

- 本插件由 [DzAvril/MoviePilot-Plugins (v1.6)](https://github.com/DzAvril/MoviePilot-Plugins/tree/main/plugins.v2/embyrating) 迁移并深度修复，独立适配 MoviePilot v3（`>=3.3.0,<4`），版本号与更新日志独立维护。

## 核心功能

- **双向评分切换**：在豆瓣评分与原始 TMDB 评分之间安全切换；写入豆瓣评分前自动在 NFO `<EmbyRating>` 节点中备份原始 `<tmdb>` 评分，切回 TMDB 时无损恢复（原片无评分时恢复并移除 `<rating>` 标签）。
- **实时文件监控**：可选启用 NFO 文件监听（支持新建 `created` 与重命名迁入 `moved`），写入自身 NFO 时自动去重防环触发。
- **自动补全刮削**：缺失电影 `.nfo` 或剧集 `tvshow.nfo` 时，调用 MoviePilot v3 原生 `ScrapingChain` 自动识别与刮削。
- **媒体库刷新与汇总通知**：更新完成后通过 `MediaServerHelper` 精准刷新对应 Emby 服务器，并发送按电影/电视剧/评分源分类统计的汇总通知。
- **专属历史与配置面板**：保留原生 Vue 3 Module Federation 配置页与历史记录数据页，支持分页加载、清空与 JSON 导出。

## 使用说明

1. 在 MoviePilot v3 插件市场添加第三方仓库后搜索 **Emby评分管理** 安装并启用。
2. 在「媒体目录」中每行填写一个监控路径，支持以下 3 种格式：
   - 仅路径：`/media/movies`
   - 路径 + 服务器名：`/media/movies#Emby`
   - 路径 + 服务器名 + 别名：`/media/movies#Emby#欧美电影`
3. 选用豆瓣评分时，建议在 Cookie 设置中填写有效的豆瓣 Cookie，或通过 CookieCloud 同步 `douban.com` Cookie；若未命中网页搜索结果，将尝试回退 MoviePilot 内置 `DoubanChain`。
4. 可配置标准 5 段 Cron 表达式（支持 `*/2`、`1-5`、`2,14` 等写法）交由 MoviePilot v3 原生 `get_service` 定时调度，也可通过「立即运行」或远程命令 `/embyrating_update`、`/embyrating_switch_tmdb`、`/embyrating_switch_douban` 手动触发。

## 更新日志

### v1.0.0
- **MoviePilot v3 全面适配**：
  - 刮削逻辑从已移除的 `MediaChain.scrape_metadata` 迁移至 `ScrapingChain().scrape_metadata`，剧集缺失 `tvshow.nfo` 时正确定位剧集根目录并完成补刮。
  - 媒体库刷新迁移至 `MediaServerHelper().get_services(...)`，并发适配 MP v3 `get_service()` 原生 CronTrigger 调度与 `MessageType` 通知枚举。
  - 更新接口、目录导入与 Vue 前端工程（重编 Module Federation `remoteEntry.js`）以适配 MP v3 插件契约。
- **Bug 修复（对比原 v2 1.6）**：
  1. 修复 `_is_tv_show_directory` 中 `item[1:].isdigit()` 对 `Path` 对象下标切片触发 `TypeError` 的问题。
  2. 修复原 NFO 无 TMDB 评分（备份为 `none`）切回 TMDB 时未写盘保存导致 `<rating>` 残留的 Bug，以及 XML 读/解析失败返回 `False` 误报 `0.0` 分的问题。
  3. 修复关闭消息通知（`notify=False`）时历史记录完全不写入的问题，并统一加锁及原子写入防止并发写坏 JSON/NFO。
  4. 修复电影/剧集 `MediaType.value` 为中文枚举值时汇总通知中电影与剧集数量始终为 0 的问题。
  5. 修复 `_media_dirs` 启用 `#服务器名#别名` 3 段格式时服务器名解析出错及最长路径前缀冲突（如 `/media/tv` 与 `/media/tv2`），并同步返回前端 `alias` 字段。
  6. 修复类属性 `senabled` 拼写错误及可变类变量共享状态问题，杜绝多实例串线与文件监控误处理插件自身写回事件。
  7. 修复 `DoubanHelper` 未判空 CookieCloud 返回值、`ck` 解析 `IndexError`、`a_tag.string` 为 `None` 时 `AttributeError`、未编码查询参数与缺失年份优先级匹配的问题。
  8. 修复前端 `Config.vue` 中 Cron 校验不认 `*/n`、逗号及区间写法，以及路径目录不填 `#` 时无法保存的误拦截 Bug。
