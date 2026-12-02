"""115 target directory selection and feature-based routing."""
from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import List, Optional, Tuple

from .models import JavMetadata, ParsedFile, RoutingRule
from .translator import normalize_actor_name_local

DEFAULT_TARGET_ROOT = "/MP下载/岛国动作片"
DEFAULT_ROUTING_RULES = (
    "domestic => /MP下载/岛国动作片/国产传媒/{brand}\n"
    "# leak => /MP下载/岛国动作片/无码流出\n"
    "# cracked => /MP下载/岛国动作片/无码破解\n"
    "# uncensored => /MP下载/岛国动作片/无码\n"
    "# chinese => /MP下载/岛国动作片/有码中字"
)


def parse_routing_rules(raw_rules: str) -> List[RoutingRule]:
    rules: List[RoutingRule] = []
    if not raw_rules:
        return rules
    for line in str(raw_rules).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=>" in line:
            cond, target = line.split("=>", 1)
        elif "=" in line:
            cond, target = line.split("=", 1)
        else:
            continue
        cond = cond.strip().lower()
        target = "/" + target.strip().strip("/")
        if cond and target != "/":
            rules.append(RoutingRule(condition=cond, target_dir=target))
    return rules


def _match_condition(cond: str, parsed: ParsedFile, meta: Optional[JavMetadata] = None) -> bool:
    """Match pipe/comma-separated feature conditions."""
    tokens = [t.strip().lower() for t in cond.replace(",", "|").split("|") if t.strip()]
    studio_text = ((meta.studio if meta else "") + " " + (meta.maker if meta else "")).lower()
    tags_text = " ".join(meta.tags + meta.genres).lower() if meta else ""

    for t in tokens:
        if t in ("domestic", "国产", "國產", "麻豆") and parsed.category == "domestic":
            return True
        if t in ("leak", "流出") and parsed.is_leak:
            return True
        if t in ("uncensored", "无码", "無碼") and parsed.is_uncensored:
            return True
        if t in ("ltx",) and getattr(parsed, "is_ltx", False):
            return True
        if t in ("cracked", "破解") and parsed.is_cracked:
            return True
        if t in ("chinese", "sub", "中字") and parsed.has_chinese_sub:
            return True
        if t in ("fc2",) and parsed.category == "fc2":
            return True
        if t in ("amateur", "素人") and parsed.category == "amateur":
            return True
        if t in ("4k", "8k") and (parsed.is_4k or parsed.is_8k):
            return True
        if t.startswith("studio:") and t[7:] in studio_text:
            return True
        if t.startswith("tag:") and t[4:] in tags_text:
            return True
    return False


def resolve_target_dir(
    parsed: ParsedFile,
    default_root: str = DEFAULT_TARGET_ROOT,
    raw_rules: str = DEFAULT_ROUTING_RULES,
    meta: Optional[JavMetadata] = None,
) -> str:
    """Resolve 115 base target directory based on default root and routing rules."""
    base = "/" + (default_root or DEFAULT_TARGET_ROOT).strip().strip("/")
    brand_name = ""
    if meta and meta.studio and parsed.category == "domestic":
        brand_name = meta.studio.strip()
    if not brand_name:
        brand_name = parsed.brand or "其他国产"
    # Clean any unsafe path chars
    brand_name = brand_name.replace("/", "-").strip() or "其他国产"

    for rule in parse_routing_rules(raw_rules):
        if _match_condition(rule.condition, parsed, meta):
            return rule.target_dir.replace("{brand}", brand_name).replace("{studio}", brand_name)
    return base


def _sanitize_segment(text: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "-", str(text or ""))
    cleaned = re.sub(r"\s+", " ", cleaned).strip().strip(".")
    return cleaned


def resolve_actor_subdir(meta: Optional[JavMetadata] = None) -> str:
    """Resolve 2nd-level actor directory: 未知女优, {actor}, or 多人合集/{a1,a2,...}."""
    names: List[str] = []
    seen = set()
    for actor in (meta.actors if meta and meta.actors else []):
        raw_name = getattr(actor, "name", None) if not isinstance(actor, dict) else actor.get("name")
        clean_name = _sanitize_segment(normalize_actor_name_local(raw_name or ""))
        if clean_name and clean_name not in seen:
            seen.add(clean_name)
            names.append(clean_name)
    if not names:
        return "未知女优"
    if len(names) == 1:
        return names[0]
    joined = ",".join(names)
    if len(joined.encode("utf-8")) > 210:
        kept: List[str] = []
        total_bytes = 0
        for name in names:
            part = ("," if kept else "") + name
            part_bytes = len(part.encode("utf-8"))
            if total_bytes + part_bytes > 195:
                break
            kept.append(name)
            total_bytes += part_bytes
        if not kept:
            kept = [names[0]]
        joined = ",".join(kept) + "等演员"
    return f"多人合集/{joined}"


def resolve_movie_folder_name(
    parsed: ParsedFile,
    meta: Optional[JavMetadata] = None,
    preserve_suffix: bool = True,
) -> str:
    """Resolve 3rd-level movie folder name: YYYY-MM-DD.NUMBER[-SUFFIX] or NUMBER[-SUFFIX] if date missing."""
    folder_id = parsed.folder_stem if preserve_suffix else parsed.number
    release_date = str(meta.release_date or "") if meta else ""
    m = re.match(r"^\s*(\d{4}-\d{2}-\d{2})", release_date)
    if m:
        return f"{m.group(1)}.{folder_id}"
    return folder_id


def build_target_paths(
    parsed: ParsedFile,
    default_root: str = DEFAULT_TARGET_ROOT,
    raw_rules: str = DEFAULT_ROUTING_RULES,
    preserve_suffix: bool = True,
    meta: Optional[JavMetadata] = None,
    library_root: Optional[str] = None,
) -> Tuple[str, str, str]:
    """
    Returns (target_folder_abs, target_file_abs, rename_str_for_mp).
    If library_root is provided and target_file_abs is inside library_root,
    rename_str_for_mp is relative to library_root so MP's ensure_path_within_root passes.
    """
    base_dir = resolve_target_dir(parsed, default_root, raw_rules, meta)
    stem = parsed.output_stem if preserve_suffix else f"{parsed.number}{parsed.part_suffix}"
    movie_folder = resolve_movie_folder_name(parsed, meta, preserve_suffix=preserve_suffix)
    if parsed.category == "domestic":
        folder_abs = f"{base_dir}/{movie_folder}"
    else:
        actor_subdir = resolve_actor_subdir(meta)
        folder_abs = f"{base_dir}/{actor_subdir}/{movie_folder}"
    file_abs = f"{folder_abs}/{stem}{parsed.ext}"

    rename_str = file_abs
    if library_root:
        root_norm = "/" + str(library_root).strip().strip("/")
        if file_abs.startswith(root_norm + "/"):
            rename_str = file_abs[len(root_norm) + 1 :]
    return folder_abs, file_abs, rename_str
