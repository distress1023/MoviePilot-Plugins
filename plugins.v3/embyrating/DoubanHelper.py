import re
from http.cookies import SimpleCookie
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote, unquote

import requests
from bs4 import BeautifulSoup

from app.helper.cookiecloud import CookieCloudHelper
from app.log import logger


class DoubanHelper:
    """豆瓣网页搜索与观看状态助手（可选 Cookie 兜底用）。"""

    def __init__(self, user_cookie: Optional[str] = None):
        raw_cookie = user_cookie
        if not raw_cookie:
            try:
                self.cookiecloud = CookieCloudHelper()
                cookie_dict, msg = self.cookiecloud.download()
                if not isinstance(cookie_dict, dict):
                    logger.error(f"获取cookiecloud数据错误: {msg}")
                    raw_cookie = ""
                else:
                    raw_cookie = cookie_dict.get("douban.com") or ""
            except Exception as exc:
                logger.error(f"读取 CookieCloud 异常: {exc}")
                raw_cookie = ""

        self.cookies: Dict[str, str] = {}
        if isinstance(raw_cookie, dict):
            self.cookies = {str(k): str(v) for k, v in raw_cookie.items() if v is not None}
        elif isinstance(raw_cookie, str) and raw_cookie.strip():
            simple_cookie = SimpleCookie()
            try:
                simple_cookie.load(raw_cookie)
                self.cookies = {k: v.value for k, v in simple_cookie.items()}
            except Exception as exc:
                logger.warning(f"解析豆瓣 Cookie 失败: {exc}")

        user_agent = (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        )
        self.headers: Dict[str, str] = {
            "User-Agent": user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            "Accept-Encoding": "gzip, deflate",
            "Accept-Language": "zh-CN,zh;q=0.9,en-US;q=0.7,en;q=0.5",
            "Connection": "keep-alive",
            "DNT": "1",
            "Host": "www.douban.com",
        }

        self.cookies.pop("__utmz", None)
        self.cookies.pop("ck", None)

        if not self.cookies:
            self.ck = ""
            return

        self.set_ck()
        self.ck = self.cookies.get("ck", "")

    def set_ck(self) -> None:
        headers = dict(self.headers)
        headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        try:
            response = requests.get("https://www.douban.com/", headers=headers, timeout=15)
        except Exception as exc:
            logger.debug(f"请求豆瓣首页获取 ck 失败: {exc}")
            self.cookies["ck"] = ""
            return

        ck = ""
        if response.cookies and response.cookies.get("ck"):
            ck = str(response.cookies.get("ck")).strip().strip('"')
        if not ck:
            set_cookie = response.headers.get("Set-Cookie", "") or ""
            match = re.search(r'(?:^|[,;\s])ck="?([^";,\s]+)"?', set_cookie)
            if match:
                ck = match.group(1).strip()
        self.cookies["ck"] = ck

    def get_subject_id(
        self, title: str, year: Optional[int] = None
    ) -> Tuple[Optional[str], Optional[str], Optional[str]]:
        if not title or not str(title).strip():
            return None, None, None
        encoded_title = quote(str(title).strip())
        url = f"https://www.douban.com/search?cat=1002&q={encoded_title}"
        headers = dict(self.headers)
        if self.cookies:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        try:
            response = requests.get(url, headers=headers, cookies=self.cookies or None, timeout=15)
        except Exception:
            return None, None, None
        if response.status_code != 200:
            return None, None, None

        soup = BeautifulSoup(response.text, "html.parser")
        subject_items: List[Dict[str, Optional[str]]] = []
        for div in soup.find_all("div", class_="title"):
            a_tag = div.find("a")
            cast_tag = div.find(class_="subject-cast")
            if not a_tag or not cast_tag:
                continue
            link = unquote(a_tag.get("href", "") or "")
            id_match = re.search(r"subject/(\d+)/?", link) if "subject/" in link else None
            if not id_match:
                continue
            item_title = a_tag.get_text(strip=True) or str(title).strip()
            year_match = re.search(r"(\d{4})", cast_tag.get_text(" ", strip=True))
            rating_tag = div.find(class_="rating_nums")
            rating_text = (rating_tag.get_text(strip=True) if rating_tag else "0") or "0"
            subject_items.append(
                {
                    "title": item_title,
                    "subject_id": id_match.group(1),
                    "year": year_match.group(1) if year_match else None,
                    "rating_nums": rating_text,
                }
            )
        if not subject_items:
            return None, None, None

        def _has_pos(it: Dict[str, Optional[str]]) -> bool:
            try:
                return float(it.get("rating_nums") or "0") > 0
            except (ValueError, TypeError):
                return False

        year_str = str(year).strip() if year is not None and str(year).strip() else None
        chosen: Optional[Dict[str, Optional[str]]] = None
        if year_str:
            for it in subject_items:
                if it.get("year") == year_str and _has_pos(it):
                    chosen = it
                    break
            if chosen is None:
                for it in subject_items:
                    if it.get("year") == year_str:
                        chosen = it
                        break
        if chosen is None:
            for it in subject_items:
                if _has_pos(it):
                    chosen = it
                    break
        if chosen is None:
            chosen = subject_items[0]
        return chosen["title"], chosen["subject_id"], chosen["rating_nums"]

    def set_watching_status(
        self, subject_id: str, status: str = "do", private: bool = True
    ) -> bool:
        if not subject_id or not self.cookies:
            return False
        headers = dict(self.headers)
        headers["Referer"] = f"https://movie.douban.com/subject/{subject_id}/"
        headers["Origin"] = "https://movie.douban.com"
        headers["Host"] = "movie.douban.com"
        headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        data_json = {
            "ck": self.ck or self.cookies.get("ck", ""),
            "interest": status,
            "rating": "",
            "foldcollect": "U",
            "tags": "",
            "comment": "",
        }
        if private:
            data_json["private"] = "on"
        try:
            response = requests.post(
                url=f"https://movie.douban.com/j/subject/{subject_id}/interest",
                headers=headers,
                data=data_json,
                timeout=15,
            )
            if response.status_code == 200:
                ret = response.json().get("r")
                return not (isinstance(ret, bool) and ret is False)
        except Exception:
            pass
        return False
