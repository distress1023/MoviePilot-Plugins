"""免 Cookie 豆瓣评分获取器：优先 DoubanApi (IMDb -> Frodo)，可选 Cookie 网页兜底。"""
from __future__ import annotations

import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from app.log import logger

try:
    from app.modules.douban.apiv2 import DoubanApi
except ImportError:  # pragma: no cover
    DoubanApi = None

from .DoubanHelper import DoubanHelper


def _extract_subject_id(raw_id: Any) -> Optional[str]:
    text = str(raw_id or "").strip()
    if not text:
        return None
    if text.isdigit():
        return text
    match = re.search(r"/(\d+)/?$", text)
    if match:
        return match.group(1)
    match = re.search(r"(\d{5,})", text)
    return match.group(1) if match else None


def _norm_title(text: str) -> str:
    return re.sub(r"[\s\-_.:：·•'\"“”《》()（）\[\]【】]", "", str(text or "")).casefold()


class DoubanRatingProvider:
    """带温和限速与断点容错的豆瓣评分获取器。"""

    def __init__(
        self,
        douban_cookie: str = "",
        request_interval_sec: float = 0.8,
        stop_event: Optional[threading.Event] = None,
    ):
        self.douban_cookie = str(douban_cookie or "").strip()
        self.request_interval_sec = max(0.0, float(request_interval_sec))
        self.stop_event = stop_event
        self._rate_lock = threading.Lock()
        self._last_req_ts = 0.0
        self._api: Any = None
        self._web_helper: Optional[DoubanHelper] = None

    def _get_api(self) -> Any:
        if self._api is None and DoubanApi is not None:
            self._api = DoubanApi()
        return self._api

    def _sleep(self, seconds: float) -> bool:
        if seconds <= 0:
            return not (self.stop_event and self.stop_event.is_set())
        if self.stop_event is not None:
            return not self.stop_event.wait(timeout=seconds)
        time.sleep(seconds)
        return True

    def _throttle(self) -> bool:
        if self.stop_event is not None and self.stop_event.is_set():
            return False
        if self.request_interval_sec <= 0:
            return True
        with self._rate_lock:
            if self.stop_event is not None and self.stop_event.is_set():
                return False
            now = time.monotonic()
            wait_for = self.request_interval_sec - (now - self._last_req_ts)
            if wait_for > 0:
                if not self._sleep(wait_for):
                    return False
            self._last_req_ts = time.monotonic()
        return True

    @staticmethod
    def _score_candidate(
        cand_title: str,
        cand_year: Optional[str],
        target_titles: List[str],
        target_year: Optional[int],
        rating_val: float,
    ) -> int:
        if rating_val <= 0:
            return -1
        norm_cand = _norm_title(cand_title)
        norm_targets = [_norm_title(t) for t in target_titles if t]

        score = 0
        exact_title = norm_cand in norm_targets
        partial_title = any(nt and (nt in norm_cand or norm_cand in nt) for nt in norm_targets)
        if exact_title:
            score += 100
        elif partial_title:
            score += 40
        else:
            score -= 20

        if target_year and cand_year:
            year_match = re.search(r"(\d{4})", str(cand_year))
            if year_match:
                cy = int(year_match.group(1))
                diff = abs(cy - int(target_year))
                if diff == 0:
                    score += 80
                elif diff == 1:
                    score += 40
                elif diff <= 2:
                    score += 10
                else:
                    score -= 40
        return score

    def _pick_from_frodo_items(
        self,
        res: Any,
        target_titles: List[str],
        target_year: Optional[int],
    ) -> Tuple[Optional[float], Optional[str]]:
        if not isinstance(res, dict):
            return None, None
        items = res.get("items") or []
        best: Optional[Tuple[int, float, Optional[str]]] = None
        for idx, raw in enumerate(items):
            if not isinstance(raw, dict):
                continue
            target = raw.get("target") if isinstance(raw.get("target"), dict) else raw
            rating_obj = target.get("rating") or {}
            try:
                rating_val = float(
                    rating_obj.get("value")
                    or rating_obj.get("average")
                    or 0
                )
            except (TypeError, ValueError):
                rating_val = 0.0
            if rating_val <= 0:
                continue

            cand_title = str(target.get("title") or "")
            cand_year = target.get("year")
            sc = self._score_candidate(cand_title, cand_year, target_titles, target_year, rating_val)
            # 对前几位结果给予轻微排序偏好，避免无关低分条目胜出
            sc -= idx
            if sc < 20:
                continue
            sid = _extract_subject_id(target.get("id"))
            if best is None or sc > best[0]:
                best = (sc, round(rating_val, 1), sid)

        if best is not None:
            return best[1], best[2]
        return None, None

    def _fetch_by_imdb(self, imdb_id: str) -> Tuple[Optional[float], Optional[str]]:
        api = self._get_api()
        if api is None or not hasattr(api, "imdbid"):
            return None, None
        if not self._throttle():
            return None, None
        try:
            res = api.imdbid(imdb_id)
        except Exception as exc:
            logger.debug(f"DoubanApi.imdbid({imdb_id}) 异常: {exc}")
            return None, None
        if not isinstance(res, dict):
            return None, None
        rating_obj = res.get("rating") or {}
        try:
            avg = float(rating_obj.get("average") or rating_obj.get("value") or 0)
        except (TypeError, ValueError):
            avg = 0.0
        if avg <= 0:
            return None, None
        sid = _extract_subject_id(res.get("id"))
        return round(avg, 1), sid

    def _fetch_by_frodo_search(
        self,
        title: str,
        original_title: Optional[str],
        year: Optional[int],
        media_type: str,
    ) -> Tuple[Optional[float], Optional[str]]:
        api = self._get_api()
        if api is None:
            return None, None

        is_tv = str(media_type).upper() == "TV"
        queries = [title]
        if is_tv:
            queries.append(f"{title} 第一季")
        if original_title and _norm_title(original_title) != _norm_title(title):
            queries.append(original_title)

        target_titles = [t for t in (title, original_title) if t]
        search_fn = getattr(api, "tv_search" if is_tv else "movie_search", None)
        if search_fn is None:
            return None, None

        for q in queries:
            if not q or not str(q).strip():
                continue
            if not self._throttle():
                return None, None
            try:
                res = search_fn(str(q).strip())
            except Exception as exc:
                logger.debug(f"DoubanApi 搜索异常 ({q}): {exc}")
                # 若触发限流短暂退避一次
                self._sleep(2.0)
                continue
            rating, sid = self._pick_from_frodo_items(res, target_titles, year)
            if rating is not None:
                return rating, sid
        return None, None

    def _fetch_by_cookie_web(
        self,
        title: str,
        year: Optional[int],
    ) -> Tuple[Optional[float], Optional[str]]:
        if not self.douban_cookie:
            return None, None
        if not self._throttle():
            return None, None
        try:
            if self._web_helper is None:
                self._web_helper = DoubanHelper(user_cookie=self.douban_cookie)
            _, sid, score = self._web_helper.get_subject_id(title, year=year)
            if sid and score:
                val = float(score)
                if val > 0:
                    return round(val, 1), sid
        except Exception as exc:
            logger.debug(f"豆瓣网页 Cookie 兜底检索异常 ({title}): {exc}")
        return None, None

    def fetch_rating(
        self,
        *,
        title: str,
        original_title: Optional[str] = None,
        year: Optional[int] = None,
        media_type: str = "MOVIE",
        imdb_id: Optional[str] = None,
    ) -> Tuple[Optional[float], Optional[str], str]:
        """按 IMDb直查 -> Frodo搜索 -> 可选Cookie兜底 顺序查询豆瓣评分。"""
        clean_imdb = str(imdb_id or "").strip()
        if clean_imdb:
            rating, sid = self._fetch_by_imdb(clean_imdb)
            if rating is not None:
                return rating, sid, "imdb"

        rating, sid = self._fetch_by_frodo_search(
            title=title,
            original_title=original_title,
            year=year,
            media_type=media_type,
        )
        if rating is not None:
            return rating, sid, "frodo"

        if self.douban_cookie:
            rating, sid = self._fetch_by_cookie_web(title=title, year=year)
            if rating is not None:
                return rating, sid, "cookie_web"

        return None, None, "miss"
