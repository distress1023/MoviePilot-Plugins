"""Gfriends actress avatar resolver with 7-day local JSON cache."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Dict, List, Optional

from ..translator import to_simplified
from .base import HttpClient

GFRIENDS_TREE_URL = "https://raw.githubusercontent.com/gfriends/gfriends/master/Filetree.json"
GFRIENDS_CDN = "https://raw.githubusercontent.com/gfriends/gfriends/master/Content"

_BRACKET_RE = re.compile(r"[（(【\[]([^）)】\]]+)[）)】\]]")
_ALIAS_SPLIT_RE = re.compile(r"[/／,，、;；]+")


def extract_actor_aliases(actor_name: str) -> List[str]:
    """Extract normalized candidate names from raw text, whitespace-stripped form, and bracketed aliases."""
    raw = str(actor_name or "").strip()
    if not raw:
        return []

    candidates: List[str] = []
    seen = set()

    def _push(val: str) -> None:
        v = val.strip()
        if not v:
            return
        for item in (v, re.sub(r"\s+", "", v)):
            if item and item not in seen:
                seen.add(item)
                candidates.append(item)

    _push(raw)
    base = re.sub(r"\s+", " ", _BRACKET_RE.sub(" ", raw)).strip()
    _push(base)
    for grp in _BRACKET_RE.findall(raw):
        for part in _ALIAS_SPLIT_RE.split(grp):
            _push(part)
    return candidates


class GfriendsResolver:
    def __init__(self, cache_dir: Path, client: HttpClient):
        self.cache_file = cache_dir / "gfriends_tree.json"
        self.client = client
        self._index: Optional[Dict[str, str]] = None
        self._simp_index: Optional[Dict[str, str]] = None

    def _load_index(self) -> Dict[str, str]:
        if self._index is not None:
            return self._index
        data = None
        if self.cache_file.exists():
            try:
                age = time.time() - self.cache_file.stat().st_mtime
                if age < 7 * 86400:
                    data = json.loads(self.cache_file.read_text(encoding="utf-8"))
            except Exception:
                data = None
        if data is None:
            data = self.client.get_json(GFRIENDS_TREE_URL)
            if isinstance(data, dict):
                try:
                    self.cache_file.parent.mkdir(parents=True, exist_ok=True)
                    self.cache_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                except Exception:
                    pass
        idx: Dict[str, str] = {}
        simp_idx: Dict[str, str] = {}
        content = data.get("Content") if isinstance(data, dict) else None
        if isinstance(content, dict):
            for folder, files in content.items():
                if not isinstance(files, dict):
                    continue
                for fname, rel_url in files.items():
                    stem = Path(fname).stem.strip()
                    if stem:
                        url = f"{GFRIENDS_CDN}/{folder}/{rel_url}"
                        for key in dict.fromkeys((stem, re.sub(r"\s+", "", stem))):
                            if key and key not in idx:
                                idx[key] = url
                            simp = to_simplified(key)
                            if simp and simp not in simp_idx:
                                simp_idx[simp] = url
        self._index = idx
        self._simp_index = simp_idx
        return idx

    def lookup(self, actor_name: str) -> str:
        if not actor_name:
            return ""
        idx = self._load_index()
        simp_idx = self._simp_index or {}
        for cand in extract_actor_aliases(actor_name):
            if cand in idx:
                return idx[cand]
            simp = to_simplified(cand)
            if simp in simp_idx:
                return simp_idx[simp]
        return ""
