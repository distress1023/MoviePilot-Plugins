"""Base HTTP client with proxy support, retries, and clean HTML helpers."""
from __future__ import annotations

import os
import re
from typing import Any, Dict, Optional

import requests
from bs4 import BeautifulSoup

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)

_AMATEUR_VENDOR_PREFIXES = {
    "ARA": "261", "DCV": "277", "GANA": "200", "HOI": "420", "JAC": "390", "LUXU": "259",
    "MAAN": "300", "MIUM": "300", "NTK": "300", "ORE": "230", "OREC": "230", "POW": "420",
    "SIMM": "345",
}


def amateur_catalog_numbers(number: str) -> list[str]:
    """Return source lookup candidates without changing the original number stored by the plugin."""
    original = number.strip().upper()
    match = re.fullmatch(r"(\d{3,4})?([A-Z]{2,6})-(\d{2,5})", original)
    if not match:
        return [original]
    vendor, series, serial = match.groups()
    known_vendor = _AMATEUR_VENDOR_PREFIXES.get(series)
    candidates = [original]
    if not vendor and known_vendor:
        candidates.append(f"{known_vendor}{original}")
    if (vendor or known_vendor) and len(serial) > 3 and serial.startswith("0"):
        short_serial = serial.lstrip("0").zfill(3)
        candidates.append(f"{vendor or ''}{series}-{short_serial}")
        if not vendor and known_vendor:
            candidates.append(f"{known_vendor}{series}-{short_serial}")
    return candidates


class HttpClient:
    """Lightweight requests wrapper supporting MP proxy settings and cookies."""

    def __init__(
        self,
        proxy: Optional[str] = None,
        timeout: int = 15,
        use_mp_proxy: bool = True,
    ):
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": DEFAULT_UA,
                "Accept-Language": "zh-CN,zh;q=0.9,ja;q=0.8,en;q=0.7",
            }
        )
        proxies = self._resolve_proxies(proxy, use_mp_proxy)
        if proxies:
            self.session.proxies.update(proxies)

    @staticmethod
    def _resolve_proxies(proxy: Optional[str], use_mp_proxy: bool) -> Optional[Dict[str, str]]:
        p = (proxy or "").strip()
        if not p and use_mp_proxy:
            try:
                from app.core.config import settings  # type: ignore

                mp_proxy = getattr(settings, "PROXY_HOST", None) or getattr(settings, "PROXY", None)
                if isinstance(mp_proxy, dict):
                    return mp_proxy
                if isinstance(mp_proxy, str) and mp_proxy.strip():
                    p = mp_proxy.strip()
            except Exception:
                pass
            if not p:
                p = os.environ.get("https_proxy") or os.environ.get("http_proxy") or ""
        if p:
            if not p.startswith("http"):
                p = f"http://{p}"
            return {"http": p, "https": p}
        return None

    def get(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        cookies: Optional[Dict[str, str]] = None,
        allow_redirects: bool = True,
    ) -> Optional[requests.Response]:
        try:
            resp = self.session.get(
                url,
                headers=headers,
                cookies=cookies,
                timeout=self.timeout,
                allow_redirects=allow_redirects,
            )
            if resp.status_code == 200:
                return resp
            return None
        except Exception:
            return None

    def get_json(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        cookies: Optional[Dict[str, str]] = None,
    ) -> Optional[Any]:
        resp = self.get(url, headers=headers, cookies=cookies)
        if not resp:
            return None
        try:
            return resp.json()
        except Exception:
            return None

    def post_json(
        self,
        url: str,
        payload: Dict[str, Any],
        headers: Optional[Dict[str, str]] = None,
        cookies: Optional[Dict[str, str]] = None,
    ) -> Optional[Any]:
        try:
            resp = self.session.post(
                url,
                json=payload,
                headers=headers,
                cookies=cookies,
                timeout=self.timeout,
            )
            if resp.status_code == 200:
                return resp.json()
            return None
        except Exception:
            return None

    def get_soup(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        cookies: Optional[Dict[str, str]] = None,
    ) -> Optional[BeautifulSoup]:
        resp = self.get(url, headers=headers, cookies=cookies)
        if not resp:
            return None
        resp.encoding = resp.apparent_encoding or "utf-8"
        return BeautifulSoup(resp.text, "lxml")


def clean_text(val: Optional[str]) -> str:
    if not val:
        return ""
    return re.sub(r"\s+", " ", val).strip()


def parse_cookie_string(cookie_str: str) -> Dict[str, str]:
    cookies: Dict[str, str] = {}
    if not cookie_str:
        return cookies
    for part in cookie_str.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            k = k.strip()
            v = v.strip()
            if k:
                cookies[k] = v
    return cookies
