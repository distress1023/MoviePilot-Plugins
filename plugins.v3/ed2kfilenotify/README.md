# 本地文件 eD2k 通知

为 MoviePilot 容器中的本地视频生成 eMule 兼容的 eD2k 链接。支持单个视频、当前目录批量、Excel 下载及 MoviePilot 消息通知。

## 使用

1. 在 MoviePilot 3.3 或更新的 V3 Linux 容器中安装插件，进入插件设置并启用。
2. 在「允许读取的本地目录」每行填写一个容器内绝对路径，例如 `/downloads`。使用 Docker 挂载映射中容器侧的路径。
3. 打开「查看数据」，浏览到目标目录，按视频行按钮生成单个链接，或批量计算当前层全部视频。每次只执行一个任务。可点击「刷新计算状态」查看进度和下载最近一次批量 Excel。
4. 如需通知，在插件设置中选一个已启用的 MoviePilot 通知渠道，并在该渠道启用「插件」消息。单个成功结果发送链接，多条结果发送摘要及 Excel 附件。附件是否可达取决于渠道能力和 MoviePilot 配置。

批量处理当前目录，不递归子目录，每批最多 1,000 个视频。插件读取白名单内的普通视频文件，跳过符号链接和隐藏文件，不上传视频内容。Excel 只包含文件名和链接。最近的页面结果随插件重载或重新配置清空。通知附件会暂存在插件数据目录中，下次生成附件时清理超过 24 小时的旧附件。仅管理员能打开页面和发起计算。

## 更新日志

- **v1.0.0**　首次发布。支持原生插件数据页浏览本地目录、后台计算 eD2k、批量 Excel 导出及指定渠道通知。

功能参考 [Sunytshine 的同名插件](https://github.com/Sunytshine/MoviePilot-Plugins/tree/main/plugins.v3/ed2kfilenotify)。链接算法采用 [eMule 分块规则](https://github.com/rhash/RHash/blob/master/librhash/ed2k.c)。
