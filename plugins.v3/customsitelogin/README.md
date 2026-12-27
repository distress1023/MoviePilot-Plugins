# 站点自动签到（CustomSiteLogin）

MoviePilot v3 自动签到插件（底层插件 ID `CustomSiteLogin`，无损兼容既有配置与历史数据）：支持 **色花堂** 与 **Chiphell** 每日自动登录、签到与奖励核验，提供近 30 天日历、本月收益与 22:30 晚间查漏汇总。

## 更新日志

### v2.0.3
- 修复 22:30 站点每日汇总色花堂账号报「复核异常 (TypeError)」：1) 修复 review.evening 调用 notification.format_sehuatang_block 参数错配（3 参调 2 参），支持正确回显 UID 与色花堂实际签到结果并记录异常警告日志；2) 补回多站汇总通知缺失的 notification.format_multi_site_summary。

### v2.0.2
- **合入上游 `v2.0.1` 色花堂新版签到弹窗适配**：按获取验证码、校验、签到三步分别控频并跟踪签到响应后再核对到账，精准区分未发起请求、弹窗未加载与校验失败。
- **合入上游 `v2.0.0` 全新瘦身看板与便捷交互**：移除大段冗余说明，顶部改放极简 CookieCloud 状态胶囊与站点一键切换栏，支持在站点页点击「立即执行」、近 30 天账号日历与 22:30 晚间查漏补签/每日汇总。
- **保留个人专属定制**：彻底移除颠影模块（仅保留色花堂与 Chiphell）；完整保留色花堂 **MP CookieCloud** 与手动 Cookie 双来源、兼容 `.org`/`.net` 域名、空账号 ID 自动生成与简化删除。

### v1.8.6
- 兼容 `sehuatang.net` / `www.sehuatang.net` 域名，修复保存 Chiphell 时误触发色花堂来源校验的问题。
