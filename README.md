# JavOrganizer - MoviePilot v3 成人电影刮削整理插件（v1.3.3）

> **MoviePilot v3 插件市场地址**：[`https://github.com/distress1023/MoviePilot-Plugins/`](https://github.com/distress1023/MoviePilot-Plugins/)  
> 在 MoviePilot v3「设定 / 环境变量 `PLUGIN_MARKET`」或插件市场中添加上述仓库地址，即可直接在线搜索、安装与更新 **成人电影刮削整理（JavOrganizer）**。

专为 **MoviePilot v3** 打造的成人电影（JAV / 素人 / 无码 / FC2 / 国产传媒）全自动识别、多源刮削、AI 中文翻译、封面裁切角标、字幕同步、115 分流上传与 Emby / OneSTRM 联动插件。

> 本发布包已完成隐私与环境信息脱敏（无任何个人 Cookie、API Key、内网 IP 或账号密码），所有敏感配置均需在 MoviePilot 插件界面中自行填写。

---

## 一、核心功能概览

1. **双入口自动化整理**
   - **qB 本地下载 → MP 原生整理链**：无缝接管 `MediaRecognize`、`TransferRename`、`TransferComplete` 与 `TransferFailed` 自动补救（即使被 TMDB 误判或 MP 整理失败，也能自动上传 115 并完成刮削后处理），不影响普通电影与剧集。
   - **115 云端转存监控**：支持自定义多个 115 监控目录（默认 `/云下载`），采用「115 生活事件 + 15 分钟保底增量快照」双引擎，云端秒移分流，不占本地下行带宽。
   - **115 防风控限流机制**：内置全局单并发串行锁、接口节流间隔与目录列表 10 分钟内存缓存，避免高并发触发 115 风控。
2. **多源聚合刮削**
   - 集成 **R18.dev、DMM/FANZA（含 GraphQL 简介与 Amazon JP 高清图回退）、AVBase、JavBus、JavDB、MGStage、FC2PPVDB、Madou 与 Gfriends 高清演员头像**，按影片类型智能路由、多源字段择优聚合与本地 SQLite 缓存。
3. **AI 中文翻译**
   - 支持 **Google Gemini API**（默认 `gemini-4-hydrogen`，亦可选 `gemini-3.5-flash-lite`）、OpenAI、DeepSeek 及自定义兼容接口。
   - 支持独立设置**简介翻译策略**：跟随 AI 开关 / 仅翻译标题不译简介（保留日文原版简介）/ 仅开启简介精译。
   - 不填 API Key 时自动降级使用免费翻译。
4. **高清封面裁切与多字体角标水印**
   - 智能右半侧裁切竖版 Poster，跳过低清缩略图（如 DMM `ps.jpg`），优先拉取高清大图（如 `pl.jpg` / `jp-1.jpg`）。
   - 支持多种角标排版风格、四角位置、字体切换（`庞门正道标题体`、`思源黑体`、`方正雅宋`、`系统默认黑体` 或自定义字体）、表单实时渲染预览，以及「是否区分破解模型角标（如 `LTX` / `UC` 等，关闭时统一显示 `破解`）」。
5. **4 级中文字幕同步**
   - 按 `本地同级字幕 → 本地自定义字幕库 → 迅雷 CID/番号字幕 → SubtitleCat（可选 AI 翻译日/英字幕）` 顺序自动查找，统一转码为 UTF-8，与 `.nfo`、封面图同步上传 115 并镜像写入本地目录。
6. **OneSTRM 与 Emby 联动**
   - 原生兼容 MoviePilot `TransferComplete` 格式的 OneSTRM Webhook 补发（秒触发 `.strm` 生成与 302 播放）；支持同步镜像写入本地 `/媒体库/...` 元数据与字幕（适配 OneSTRM 开启 `不下载其他文件` 的场景）。
   - 支持延迟触发 Emby 局部刷新，并在 Emby 建档后自动写入中文标题/简介与 **Gfriends 高清女优头像**。
7. **（可选，默认关闭）M-Team LTX 批量推种与安全自动删种**
   - 通过 MP 内置站点配置自动搜索馒头 LTX 免费种子推送到 qB（自动打上 `MOVIEPILOT` 标签与分类），支持最低剩余空间/最大活跃任务数保护。开启自动清理后，仅处理文件清单与已整理路径一致的单文件种子。

---

## 二、环境前置要求

| 组件 | 要求与说明 |
| :--- | :--- |
| **MoviePilot** | 必须为 **MoviePilot v3**（插件目录规范为 `plugins.v3`） |
| **115 网盘存储** | 需已在 MoviePilot「设定 → 存储」中配置好 `u115` 存储并保持登录有效 |
| **下载器（可选）** | 如需使用 qB 入口自动整理，需在 MP 中配置好 qBittorrent |
| **网络代理（可选）** | 如 NAS 无法直连 DMM / JavBus / JavDB / Gemini / GitHub，建议准备 HTTP/SOCKS5 代理 |
| **OneSTRM / Emby（可选）** | 如使用 302 `.strm` 播放，需提前部署 OneSTRM 与 Emby |

---

## v1.3.3 更新日志

- 115 转存按文件名、番号和分集匹配同目录字幕，保留语言和字幕标记。同名或归属不明确的字幕留在来源目录。
- 未命中元数据的条目在 30 分钟后可重新刮削。手动 `/scan_115` 默认绕过生活事件缓存，传入 `retry_no_meta=true` 可立即重试旧条目。
- 115 移动和改名先保存待核对记录，再按文件 ID 确认目标。已移动但改名失败的文件可在下次扫描恢复；身份不明或遇到同名冲突时会继续显示待核对。
- M-Team 按站点和关键词保存搜索页码。遇到限流时暂停该站点请求，等待 `Retry-After` 或默认五分钟后再从断点继续。
- 增加 Jav321 封面兜底，仅接受与番号对应的官方 DMM 大图。qB 入库设置页新增已保存规则的命名预览，`/preview_naming` API 支持传入待测试规则和目录。

## v1.3.2 更新日志

- 115 转存、字幕分流和手动迁移只在目录清单读取成功且确认为空时删除原目录。手动迁移会返回已移动的文件和查询或移动失败情况。
- 支持识别带 BluRay / BDRip 标签的合法番号，并保留文件名中紧跟番号的 `_1`、`_2_8K` 等分集标记。
- 拦截 AI 拒答文案，继续使用已配置的翻译回退策略。重新刮削时识别缓存里的拒答文本。
- AVBase / MGStage 增加部分素人厂牌前缀和前导零回退，保留原番号入库。方形和宽竖版海报会先居中裁切，再添加角标。

## v1.3.1 更新日志

- qB 自动清理前校验种子的文件清单与已整理路径，保留多文件种子。新安装默认关闭自动清理，已有配置按保存值执行。
- 115 手动重刮和重译先上传新附件，再替换旧附件。同步失败会记录失败，批量任务继续处理下一条，失败条目留待重试。
- 修复批量 AI 重译在 115 上传或 Emby 同步时缺少存储类型的问题。
- OpenAI 和 DeepSeek 官方选项使用各自的服务地址。旧版组合选项如果留空了 Base URL，升级后请选择对应的官方服务并核对模型。自定义兼容接口需填写 Base URL。

## v1.3.0 更新要点

- **新版插件界面与专属 Logo**：设置页采用左侧分类导航 + 卡片 + 手风琴折叠面板，支持本地目录浏览选择器 (`VPathField`)、qBittorrent 下载器显式多选与「最小视频体积过滤(MB)」可视化配置；详情页升级为 4 个统计概览卡片与彩色状态/角标标签。
- **115网盘Plus 手动工具**：新增「手动重刮 115 目录」（`/manual_rescrape`）与「批量 AI 重译」（`/batch_retranslate`）可视化操作及接口，全面适配 `115网盘Plus` 与 `u115` 双存储。

## v1.2.0 更新要点

- **Gemini 安全过滤放开与翻译兜底**：显式放开 4 项可配置安全过滤阈值（`OFF/BLOCK_NONE`）减少成人标题/简介误拦，将真实拦截原因记录到告警日志，新增结构化单次标题+简介翻译及遇到拦截时自动降级 Google 翻译兜底。
- **AVBase 刮削器增强**：完整解析 `__NEXT_DATA__` 官方无水印高清封面、女优、简介、厂牌与剧照，支持 `prestige:ABF-399` 等前缀搜索回退与多商品合并，并纳入素人优先链路。
- **DMM 占位封面拦截与回退**：自动识别并跳过 `NOW PRINTING` / `noimage` 占位封面图，自动回退其他高清封面源。
- **番号与素人识别优化**：支持 `【DPMI-080】` 等中文括号包裹番号识别，兼容 `390JAC-095` 等 3–4 位数字前缀去前缀匹配，优化素人早停逻辑并去除 R18.dev 冗余请求。

## v1.1.0 更新要点

- **115 存储与增量防重优化**：优先适配 `115网盘Plus`；`move` 模式下重新拖回监控目录的文件可再次触发整理；支持监控目录 3 层嵌套扫描与 **小于 100MB 小广告视频自动跳过（保留原目录）**。
- **目录与特征后缀统一**：默认采用 `/MP下载/岛国动作片/{女优中文名或多人合集/女优列表或未知女优}/{日期}.{番号}{特征后缀}/`（支持 `-LTX` / `-破解` / `-C` / `-4K` / `-8K`），自动下载中文字幕后同步将 115 文件夹及视频/字幕/NFO/海报补全 `-C`。
- **简体中文女优名规范化**：结合内置映射、繁体转简体与 AI 缓存，将演员及分类目录名统一为规范简体中文，同时保留 `Gfriends` 高清头像。
- **XCity 剧情兜底与男优过滤**：新增 `XCity` 日文简介兜底（优先于 `Jav321`）；过滤 `JavDB` 男优链接；增强 `Gfriends` 空格及中英文括号别名头像查找并合并多源括号别名。

---

## 三、安装方法

### 方式 0：通过 MoviePilot v3 插件市场在线安装（推荐）

1. 在 MoviePilot v3 的环境变量 `PLUGIN_MARKET`（或在网页端「插件 → 插件市场管理」）中加入仓库地址：
   ```text
   https://github.com/distress1023/MoviePilot-Plugins/
   ```
2. 刷新插件市场列表，搜索 **成人电影刮削整理**（`JavOrganizer`），点击安装即可。

提供两种安装方式，推荐使用**方式 A（本地目录热安装）**，或者推送到自己的 GitHub 私有仓库后用**方式 B**安装。

### 方式 A：本地目录安装（推荐，无需 GitHub）

1. 将安装包解压到 MoviePilot 容器映射配置目录 `/config/local_plugins/JavOrganizer` 中（以下以群晖/Linux 宿主机映射路径 `/volume1/docker/mp/config` 为例，请替换为你自己的实际宿主机路径）：

   ```bash
   mkdir -p /volume1/docker/mp/config/local_plugins/JavOrganizer
   unzip -q JavOrganizer-v1.0.0.zip -d /volume1/docker/mp/config/local_plugins/JavOrganizer
   # 或者使用 tar.gz 解压：
   # tar -xzf JavOrganizer-v1.0.0.tar.gz -C /volume1/docker/mp/config/local_plugins/JavOrganizer
   ```

   解压后请确认目录结构如下：
   ```text
   /config/local_plugins/JavOrganizer/
   ├── package.v3.json
   ├── README.md
   ├── 安装与配置说明.md
   ├── plugins.v3/
   │   └── javorganizer/
   │       ├── __init__.py
   │       ├── assets/
   │       ├── scrapers/
   │       └── ...
   └── tests/
       └── test_core.py
   ```

2. 在 **MoviePilot v3 Web UI** 中安装本地插件：
   - **方法 1（插件市场添加本地仓库）**：
     打开 MoviePilot →「插件」→ 右上角「设置/插件仓库」，添加本地仓库地址（部分版本支持 `local://JavOrganizer?path=/config/local_plugins/JavOrganizer&version=v3`），随后在插件市场搜索「**成人电影刮削整理**」点击安装。
   - **方法 2（通过浏览器已登录态或 API 触发安装，100% 通用）**：
     登录 MoviePilot Web 后，使用携带管理员 Token 的请求调用安装接口（把 `<MP_URL>` 和 `<TOKEN>` 替换为你的地址与 JWT）：

     ```bash
     curl -G "<MP_URL>/api/v1/plugin/install/JavOrganizer" \
       -H "Authorization: Bearer <TOKEN>" \
       --data-urlencode "repo_url=local://JavOrganizer?path=/config/local_plugins/JavOrganizer&version=v3" \
       --data-urlencode "force=true"
     ```
   - **方法 3（直接复制到共享插件目录后重启 MP）**：
     也可以把 `plugins.v3/javorganizer` 整个目录复制到 MoviePilot 容器内 `/app/app/plugins/javorganizer` 或已挂载的本地插件仓库中并重启容器；但若希望升级覆盖时保留配置且不修改镜像内部文件，优先使用 **方法 2**。

3. **可选：验证核心单元测试**（在宿主机上执行，替换 `<MP_CONTAINER>` 为你的 MP 容器名）：

   ```bash
   docker exec <MP_CONTAINER> python3 -m unittest discover -s /config/local_plugins/JavOrganizer/tests -v
   ```
   正常情况下全部 `21` 项测试会显示 `OK`。

### 方式 B：推送到 GitHub 仓库安装（适合多台 NAS 同步更新）

本安装包根目录已自带 MoviePilot v3 标准的 `package.v3.json` 与 `plugins.v3/javorganizer/` 结构：
1. 在 GitHub 新建一个仓库（建议设为 Private 私有仓库或仅好友可见），将 `JavOrganizer-v1.0.0/` 内的所有文件上传到仓库根目录。
2. 在 MoviePilot v3「插件 → 插件仓库」中添加该 GitHub 仓库地址。
3. 在「插件市场 → 未安装」中找到 **成人电影刮削整理** 点击安装即可。

---

## 四、首次配置与使用指南

安装完成后打开插件配置界面，按从上到下依次配置即可：

### 1. 基础开关与 MoviePilot 前置配合
- **启用插件**：勾选开启。
- **保留原始后缀标签 / 镜像写入本地 `/媒体库`**：建议都保持开启。
- **自定义代理**：
  - 若 MoviePilot 本身已配置可用的系统代理，开启 **「复用 MP 系统代理」** 即可。
  - 若单独走代理，请关闭「复用 MP 系统代理」并填写例如 `http://127.0.0.1:7890` 或 `http://<代理机IP>:7890`。
- **MoviePilot「目录」与「下载器」重要配合**：
  1. 在 MoviePilot「设定 → 目录」中新增或确认存在 **本地下载目录**（如 `/pt/小姐姐/`）与 **目标存储 `u115`** 对应的媒体库整理目录，建议将 `整理方式` 设为通过插件接管/移动，并在目录设置中避免把成人目录交给普通电影 TMDB 强制强行覆盖重命名（即使 MP 识别失败触发 `TransferFailed`，本插件也会自动接管上传到 115）。
  2. 如果你的视频不在 `/pt/小姐姐/`，请同步修改插件里的 **「qB 成人下载目录」**。

### 2. 分流根目录与特征规则
- **默认 115 分流根目录**：默认 `/媒体库/小姐姐/岛国AV/有码`（下拉菜单会自动加载你的 115 目录，也支持手动输入）。
- **特征分流规则**：每行一条 `条件 => 115路径`，默认规则从上到下优先匹配：
  ```text
  domestic => /媒体库/小姐姐/国产传媒/{brand}
  leak => /媒体库/小姐姐/岛国AV/无码流出
  cracked => /媒体库/小姐姐/岛国AV/无码破解
  uncensored => /媒体库/小姐姐/岛国AV/无码
  chinese => /媒体库/小姐姐/岛国AV/有码中字
  ```
  - 支持条件组合（如 `cracked,chinese`）以及品牌占位符 `{brand}`。
  - 请确认 115 网盘和本地媒体库目录路径一致（若你的一级目录不叫 `/媒体库`，请把规则里的路径改成你的实际路径）。

### 3. 刮削与 AI 翻译配置
- **AI 提供商**：默认 `gemini`（推荐），也可切换 `openai` / `deepseek`。
- **AI 模型**：Gemini 默认已配置 `gemini-4-hydrogen`（请勿手动改成已下线的旧模型）。
- **AI API Key**：填入你自己的 Gemini / OpenAI / DeepSeek Key；留空则会降级到免费翻译。
- **简介翻译选项**：可选择「跟随 AI 翻译」「仅翻译标题，不翻译简介」「仅在 AI 开启时精译简介」。
- **JavDB Cookie（可选）**：部分敏感番号在未登录时 JavDB 会隐藏结果，如有需要可填写自己的 JavDB Cookie。

### 4. 封面角标与自定义字体
- 可选择 **启用角标水印**、角标风格、显示位置、是否区分破解模型角标（关闭则所有破解统一显示 `破解`，开启则显示 `LTX` 等细分角标）。
- 字体下拉支持 3 套内置中文字体 + 系统字体；如需自定义字体，可将 `.ttf` / `.otf` 字体文件放到 MoviePilot 配置目录 `/config/plugins/JavOrganizer/fonts/` 下，插件会自动读取。
- 修改字体/风格/位置/示例参数后，下方 **角标效果实时预览图** 会同步更新。

### 5. 115 转存监控与防风控说明
- **115 监控目录**：默认 `/云下载`（多个目录可用英文逗号分隔）。
- **115 Cookie（推荐填写）**：
  - 严格按以下格式填写你的 115 网页版 Cookie（仅包含这 4 个字段，用英文分号分隔）：
    ```text
    CID=xxx; KID=xxx; SEID=xxx; UID=xxx
    ```
  - 填写后，插件会优先监听 `115 生活事件`：没有新动态时跳过全盘扫描，每 15 分钟才做一次保底校验，大幅减少 API 请求频率，避免触发 115 风控。
- **处理模式**：默认 `move`（网盘秒移，不占本地流量），也可以改为 `copy`。

### 6. OneSTRM 与 Emby 联动
- **OneSTRM Webhook 补发地址**：
  - 如果你使用 OneSTRM 挂载 115 并生成 `.strm`，请填入你的 OneSTRM MoviePilot Webhook 地址，例如：
    ```text
    http://<你的NAS或宿主机IP>:18003/update_db/moviepilot
    ```
    （如果 MoviePilot 和 OneSTRM 跑在同一台机器且使用 Docker 默认 bridge 网络，通常可填 `http://172.17.0.1:18003/update_db/moviepilot`。）
  - 本插件内置 Docker 桥接地址自动绕过代理逻辑，并且发送完整的 MoviePilot 原生 `TransferComplete` 数据结构，OneSTRM 收到后会实时排队生成 `.strm`。
- **Emby 刷新与女优头像**：
  - 需先在 MoviePilot「设定 → 媒体服务器」里配置好 Emby（主机地址与 API Key）。
  - 开启 **「自动刷新 Emby」** 后，插件会延迟刷新对应条目并自动把中文标题、中文简介与 Gfriends 高清女优头像写入 Emby。

### 7. 馒头（M-Team）LTX 滚动下载（默认关闭）
- **注意：该功能默认关闭**，以免新手未配置好过滤条件时自动往 qB 推种占用硬盘空间。
- 开启前请先在 MoviePilot「站点」中配置并验证好 M-Team 站点及 Cookie/API Token。
- 强烈建议保留 **「仅限 Free / 站免种子」** 与 **「`/pt` 最低剩余空间(GB)」** 保护阈值，避免非免费种扣分享率或磁盘写满。

---

## 五、常见问题排查（FAQ）

1. **为什么整理后 115 里已经有视频和 NFO/图片，但本地没有 `.strm`？**
   - 检查插件「OneSTRM Webhook 补发地址」是否已正确填写并保存。
   - 检查 OneSTRM 容器日志是否打印 `[MP入库] 收到115转移事件`。如果之前遗漏了个别文件夹，可通过插件界面或接口 `/api/v1/plugin/JavOrganizer/trigger_onestrm` 或 `/api/v1/plugin/JavOrganizer/notify_strm` 补发一次。
2. **报错 `FileManagerModule.get_file_item 出错` 或 115 接口限流？**
   - 请先检查 MoviePilot 中的 `u115` 登录态是否失效；本插件已移除根目录 `/` 探测并使用单并发串行锁控制所有 115 读写。如果同时运行着 OneSTRM 扫描和插件转存，建议适当拉长 115 监控间隔并确保填入了有效的 115 Cookie。
3. **刮削结果全是英文或日文，没有翻译成中文？**
   - 检查代理是否能正常访问 Google Gemini / 翻译接口；在插件内置工具页面可先使用「测试番号刮削与翻译」接口测试单个番号。
4. **qB 下载完某部片却一直没进插件流程？**
   - 检查 MoviePilot 日志是否有下载器监控识别记录，确认 qB 下载目录包含在「qB 成人下载目录」内；也可通过 `/api/v1/plugin/JavOrganizer/rescue_local` 手动补救滞留在本地的影片。
