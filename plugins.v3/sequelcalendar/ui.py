"""Native MoviePilot v3 Vuetify Schema UI for SequelCalendar."""
from __future__ import annotations

import math
import urllib.parse
from datetime import date, datetime
from typing import Any, Dict, List, Optional

ACTION_ENDPOINT = "plugin/SequelCalendar/action"
PAGE_SIZE = 12


def _node(component: str, content: Any = None, text: Optional[str] = None, **props: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {"component": component}
    if content is not None:
        out["content"] = content
    if text is not None:
        out["text"] = str(text)
    if props:
        out["props"] = props
    return out


def _btn(
    text: str,
    params: Dict[str, Any],
    *,
    color: Optional[str] = None,
    variant: str = "tonal",
    size: str = "small",
    icon: Optional[str] = None,
    disabled: bool = False,
) -> Dict[str, Any]:
    props: Dict[str, Any] = {
        "variant": variant,
        "size": size,
        "disabled": disabled,
        "style": "text-transform:none;letter-spacing:0;",
    }
    if color:
        props["color"] = color
    if icon:
        props["prepend-icon"] = icon
    b = _node("VBtn", text=text, **props)
    if not disabled:
        b["events"] = {"click": {"api": ACTION_ENDPOINT, "method": "POST", "params": params}}
    return b


def _poster_url(poster_path: str) -> str:
    p = str(poster_path or "").strip()
    if not p:
        return ""
    if p.startswith(("http://", "https://")):
        raw = p
    else:
        raw = f"https://image.tmdb.org/t/p/w342{p if p.startswith('/') else '/' + p}"
    return f"/api/v1/system/img/1?imgurl={urllib.parse.quote(raw, safe='')}&cache=true"


def _countdown_badge(item: Dict[str, Any], today: date) -> tuple[str, str]:
    """Return (label, vuetify_color) for release date / countdown."""
    rdate = str(item.get("release_date") or "").strip()
    bucket = str(item.get("bucket") or "tbd")
    is_tv = str(item.get("media_type") or "") == "tv"
    verb = "开播" if is_tv else "上映"
    if len(rdate) >= 10:
        try:
            dt = datetime.strptime(rdate[:10], "%Y-%m-%d").date()
            diff = (dt - today).days
            if diff == 0:
                return f"今日{verb}", "error"
            if 0 < diff <= 30:
                return f"{diff} 天后{verb}", "success"
            if diff > 30:
                months = diff // 30
                return (f"约 {months} 个月后{verb}" if diff >= 60 else f"{diff} 天后{verb}"), "info"
            ago = -diff
            if ago <= 30:
                return f"已{verb} {ago} 天", "warning"
            if ago <= 365:
                return f"已{verb} {ago // 30} 个月", "warning"
            return f"已{verb} ({rdate[:4]})", "secondary"
        except ValueError:
            pass
    if bucket == "tbd":
        return ("已续订 · 待定档" if is_tv else "已立项 · 待定档"), "purple"
    return (f"待{verb}", "info")


def _kpi_card(title: str, value: Any, subtitle: str, color: str, icon: str) -> Dict[str, Any]:
    return _node(
        "VCol",
        cols=6,
        md=3,
        content=[
            _node(
                "VCard",
                variant="tonal",
                color=color,
                rounded="lg",
                content=[
                    _node(
                        "VCardText",
                        class_="pa-3",
                        content=[
                            _node(
                                "div",
                                class_="d-flex align-center justify-space-between mb-1",
                                content=[
                                    _node("span", text=title, class_="text-caption font-weight-medium"),
                                    _node("VIcon", text=icon, size="small"),
                                ],
                            ),
                            _node("div", text=str(value), class_="text-h5 font-weight-bold"),
                            _node("div", text=subtitle, class_="text-caption", style="opacity:0.75;"),
                        ],
                    )
                ],
            )
        ],
    )


def _render_item_card(item: Dict[str, Any], today: date) -> Dict[str, Any]:
    key = str(item["item_key"])
    is_tv = str(item.get("media_type") or "") == "tv"
    is_sub = bool(item.get("is_subscribed"))
    is_ign = bool(item.get("is_ignored"))
    title = str(item.get("title") or "")
    snum = int(item.get("season_number") or 0)
    sname = str(item.get("season_name") or "")
    display_title = f"{title} · S{snum:02d}" if is_tv and snum > 0 else title
    if is_tv and sname and sname not in (f"第 {snum} 季", f"Season {snum}", f"第{snum}季"):
        display_title = f"{display_title} ({sname})"

    badge_text, badge_color = _countdown_badge(item, today)
    rdate = str(item.get("release_date") or "").strip() or "待定档"
    vote = float(item.get("vote_average") or 0.0)
    ep_cnt = int(item.get("episode_count") or 0)
    col_name = str(item.get("collection_name") or "").strip()
    src_lib = str(item.get("source_library") or "").strip()
    src_titles = str(item.get("source_titles") or "").strip()
    overview = str(item.get("overview") or "").strip()
    if len(overview) > 76:
        overview = overview[:75] + "…"

    poster_src = _poster_url(str(item.get("poster_path") or ""))
    if poster_src:
        poster_node = _node(
            "VImg",
            src=poster_src,
            cover=True,
            width=86,
            height=128,
            rounded="md",
            style="flex:0 0 86px;border-radius:8px;overflow:hidden;box-shadow:0 2px 8px rgba(0,0,0,0.22);",
        )
    else:
        poster_node = _node(
            "div",
            style=(
                "flex:0 0 86px;width:86px;height:128px;border-radius:8px;"
                "background:linear-gradient(135deg,rgba(124,77,255,0.32),rgba(0,188,212,0.22));"
                "display:flex;align-items:center;justify-content:center;font-size:12px;opacity:0.85;"
            ),
            text="剧集" if is_tv else "电影",
        )

    chips: List[Dict[str, Any]] = [
        _node("VChip", text=badge_text, color=badge_color, size="x-small", variant="flat"),
        _node(
            "VChip",
            text=("剧集新季" if is_tv else "电影续集"),
            color=("teal" if is_tv else "indigo"),
            size="x-small",
            variant="tonal",
        ),
    ]
    if src_lib:
        chips.append(_node("VChip", text=src_lib, size="x-small", variant="outlined"))
    if vote > 0:
        chips.append(_node("VChip", text=f"★ {vote:.1f}", color="amber", size="x-small", variant="tonal"))
    if is_sub:
        chips.append(_node("VChip", text="已订阅", color="success", size="x-small", variant="flat"))

    meta_parts = [f"日期：{rdate}"]
    if is_tv and ep_cnt > 0:
        meta_parts.append(f"共 {ep_cnt} 集")
    if col_name:
        meta_parts.append(col_name)

    action_btns: List[Dict[str, Any]] = []
    if is_ign:
        action_btns.append(
            _btn(
                "恢复显示",
                {"action": "restore", "key": key},
                color="info",
                variant="tonal",
                size="x-small",
                icon="mdi-restore",
            )
        )
    else:
        if is_sub:
            action_btns.append(
                _btn(
                    "已加入 MP 订阅",
                    {"action": "noop"},
                    color="success",
                    variant="tonal",
                    size="x-small",
                    icon="mdi-check-circle-outline",
                    disabled=True,
                )
            )
        else:
            action_btns.append(
                _btn(
                    "点击订阅",
                    {"action": "subscribe", "key": key},
                    color="primary",
                    variant="flat",
                    size="x-small",
                    icon="mdi-heart-plus-outline",
                )
            )
        action_btns.append(
            _btn(
                "忽略",
                {"action": "ignore", "key": key},
                color="secondary",
                variant="text",
                size="x-small",
                icon="mdi-eye-off-outline",
            )
        )

    right_content: List[Dict[str, Any]] = [
        _node("div", class_="d-flex flex-wrap ga-1 mb-1", content=chips),
        _node(
            "div",
            text=display_title,
            class_="text-subtitle-2 font-weight-bold",
            style="line-height:1.35;word-break:break-word;",
        ),
        _node(
            "div",
            text=" · ".join(meta_parts),
            class_="text-caption mt-1",
            style="opacity:0.78;",
        ),
        _node(
            "div",
            text=src_titles or f"TMDB #{item.get('tmdb_id')}",
            class_="text-caption",
            style="opacity:0.68;",
        ),
    ]
    if overview:
        right_content.append(
            _node(
                "div",
                text=overview,
                class_="text-caption mt-1",
                style="opacity:0.62;line-height:1.4;",
            )
        )
    right_content.append(
        _node("div", class_="d-flex align-center flex-wrap ga-2 mt-2", content=action_btns)
    )

    return _node(
        "VCol",
        cols=12,
        md=6,
        content=[
            _node(
                "VCard",
                variant="outlined",
                rounded="lg",
                style="height:100%;border-color:rgba(var(--v-theme-on-surface),0.12);",
                content=[
                    _node(
                        "VCardText",
                        class_="pa-3 d-flex ga-3 align-start",
                        content=[
                            poster_node,
                            _node("div", style="flex:1;min-width:0;", content=right_content),
                        ],
                    )
                ],
            )
        ],
    )


def build_calendar_page(
    *,
    counts: Dict[str, int],
    lib_counts: Dict[str, int],
    tracked_libraries: List[str],
    items: List[Dict[str, Any]],
    total_filtered: int,
    view: Dict[str, Any],
    progress: Optional[Dict[str, Any]] = None,
    last_summary: Optional[Dict[str, Any]] = None,
    notice: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    today = date.today()
    tab = str(view.get("tab") or "all")
    mtype = str(view.get("media_type") or "all")
    lib = str(view.get("library") or "all")
    page = max(1, int(view.get("page") or 1))
    total_pages = max(1, math.ceil(total_filtered / PAGE_SIZE))

    blocks: List[Dict[str, Any]] = []

    # 1. Notice banner (feedback from subscribe / ignore / scan actions)
    if notice and notice.get("text"):
        blocks.append(
            _node(
                "VAlert",
                type=str(notice.get("type") or "info"),
                variant="tonal",
                density="compact",
                class_="mb-3",
                content=[
                    _node(
                        "div",
                        class_="d-flex align-center justify-space-between flex-wrap ga-2",
                        content=[
                            _node("span", text=str(notice["text"])),
                            _btn("关闭提示", {"action": "dismiss_notice"}, variant="text", size="x-small"),
                        ],
                    )
                ],
            )
        )

    # 2. Header & action bar
    last_time = (last_summary or {}).get("finished_at") or "尚未扫描"
    tracked_meta = (
        f"上次扫描：{last_time} · 已追踪 {(last_summary or {}).get('movies_scanned', 0)} 部电影 / "
        f"{(last_summary or {}).get('series_scanned', 0)} 部剧集（纯手动确认：点击卡片按钮后才加入 MP 订阅）"
    )
    is_running = bool(progress and progress.get("running"))
    header_actions = [
        _btn(
            "刷新进度" if is_running else "立即扫描 Emby",
            {"action": "refresh" if is_running else "scan"},
            color="primary",
            variant="flat",
            icon="mdi-refresh" if is_running else "mdi-calendar-sync",
        ),
        _btn(
            "同步订阅状态",
            {"action": "sync_subscribes"},
            color="teal",
            variant="tonal",
            icon="mdi-sync",
        ),
    ]
    if is_running:
        header_actions.append(
            _btn("停止扫描", {"action": "stop_scan"}, color="error", variant="text", icon="mdi-stop-circle-outline")
        )

    blocks.append(
        _node(
            "VCard",
            variant="outlined",
            rounded="lg",
            class_="mb-3",
            content=[
                _node(
                    "VCardText",
                    class_="pa-4",
                    content=[
                        _node(
                            "div",
                            class_="d-flex align-center justify-space-between flex-wrap ga-2",
                            content=[
                                _node(
                                    "div",
                                    content=[
                                        _node("div", text="续集日历 · 个人 Emby 专属追更清单", class_="text-h6 font-weight-bold"),
                                        _node("div", text=tracked_meta, class_="text-caption mt-1", style="opacity:0.75;"),
                                    ],
                                ),
                                _node("div", class_="d-flex align-center flex-wrap ga-2", content=header_actions),
                            ],
                        )
                    ],
                )
            ],
        )
    )

    # 3. Live scan progress bar (if scanning)
    if is_running and progress:
        done = int(progress.get("done") or 0)
        tot = max(1, int(progress.get("total") or 1))
        pct = min(100, int(round(done * 100 / tot)))
        blocks.append(
            _node(
                "VAlert",
                type="info",
                variant="tonal",
                class_="mb-3",
                content=[
                    _node(
                        "div",
                        class_="d-flex align-center justify-space-between mb-1",
                        content=[
                            _node("span", text=f"后台扫描中：{progress.get('stage') or '处理中...'}", class_="font-weight-medium"),
                            _node("span", text=f"{pct}% ({done}/{tot})", class_="text-caption"),
                        ],
                    ),
                    _node("VProgressLinear", modelValue=pct, color="primary", height=6, rounded=True),
                ],
            )
        )

    # 4. KPI cards
    blocks.append(
        _node(
            "VRow",
            class_="mb-2",
            dense=True,
            content=[
                _kpi_card("即将上线", counts.get("upcoming", 0), "已定档未来上映/开播", "success", "mdi-calendar-clock"),
                _kpi_card("已上映未入库", counts.get("released", 0), "可随时点订阅补齐", "warning", "mdi-movie-open-plus-outline"),
                _kpi_card("已立项待定档", counts.get("tbd", 0), "已官宣或续订未定日", "purple", "mdi-calendar-question"),
                _kpi_card("已在 MP 订阅", counts.get("subscribed", 0), f"忽略 {counts.get('ignored', 0)} 项", "info", "mdi-heart-check-outline"),
            ],
        )
    )

    # 5. Interactive filter bar (Tab + MediaType + Library)
    tab_specs = [
        ("all", f"全部待看 ({counts.get('total', 0)})"),
        ("upcoming", f"即将上线 ({counts.get('upcoming', 0)})"),
        ("released", f"已上映未入库 ({counts.get('released', 0)})"),
        ("tbd", f"待定档 ({counts.get('tbd', 0)})"),
        ("subscribed", f"已订阅 ({counts.get('subscribed', 0)})"),
        ("ignored", f"已忽略 ({counts.get('ignored', 0)})"),
    ]
    tab_btns = [
        _btn(
            label,
            {"action": "filter", "tab": tid, "page": 1},
            color=("primary" if tab == tid else None),
            variant=("flat" if tab == tid else "tonal"),
            size="small",
        )
        for tid, label in tab_specs
    ]

    type_specs = [
        ("all", "全部类型"),
        ("movie", f"电影续集 ({counts.get('movie', 0)})"),
        ("tv", f"剧集新季 ({counts.get('tv', 0)})"),
    ]
    type_btns = [
        _btn(
            label,
            {"action": "filter", "media_type": mid, "page": 1},
            color=("teal" if mtype == mid else None),
            variant=("flat" if mtype == mid else "text"),
            size="x-small",
        )
        for mid, label in type_specs
    ]

    lib_names = list(tracked_libraries)
    for k in lib_counts:
        if k not in lib_names:
            lib_names.append(k)
    lib_btns = [
        _btn(
            "全部栏目",
            {"action": "filter", "library": "all", "page": 1},
            color=("indigo" if lib == "all" else None),
            variant=("flat" if lib == "all" else "text"),
            size="x-small",
        )
    ] + [
        _btn(
            f"{ln} ({lib_counts.get(ln, 0)})",
            {"action": "filter", "library": ln, "page": 1},
            color=("indigo" if lib == ln else None),
            variant=("flat" if lib == ln else "text"),
            size="x-small",
        )
        for ln in lib_names
    ]

    blocks.append(
        _node(
            "VCard",
            variant="outlined",
            rounded="lg",
            class_="mb-3",
            content=[
                _node(
                    "VCardText",
                    class_="pa-3",
                    content=[
                        _node("div", class_="d-flex flex-wrap ga-2 mb-2", content=tab_btns),
                        _node("VDivider", class_="my-2"),
                        _node("div", class_="d-flex flex-wrap align-center ga-1 mb-1", content=type_btns),
                        _node("div", class_="d-flex flex-wrap align-center ga-1", content=lib_btns),
                    ],
                )
            ],
        )
    )

    # 6. Calendar cards grid or empty state
    if items:
        blocks.append(
            _node(
                "VRow",
                dense=True,
                content=[_render_item_card(it, today) for it in items],
            )
        )
    else:
        empty_msg = (
            "暂无匹配筛选条件的续集条目。如果是首次安装，请点击右上角「立即扫描 Emby」建立索引。"
            if not is_running
            else "正在扫描中，请稍候几秒点击「刷新进度」查看最新结果。"
        )
        blocks.append(
            _node(
                "VCard",
                variant="tonal",
                rounded="lg",
                class_="pa-6 text-center",
                content=[
                    _node("VIcon", text="mdi-calendar-blank-outline", size="large", class_="mb-2"),
                    _node("div", text=empty_msg, class_="text-body-2"),
                ],
            )
        )

    # 7. Pagination footer
    if total_filtered > PAGE_SIZE:
        blocks.append(
            _node(
                "div",
                class_="d-flex align-center justify-center ga-3 mt-4",
                content=[
                    _btn("上一页", {"action": "filter", "page": max(1, page - 1)}, disabled=(page <= 1)),
                    _node("span", text=f"第 {page} / {total_pages} 页（共 {total_filtered} 条）", class_="text-caption"),
                    _btn("下一页", {"action": "filter", "page": min(total_pages, page + 1)}, disabled=(page >= total_pages)),
                ],
            )
        )

    return blocks
