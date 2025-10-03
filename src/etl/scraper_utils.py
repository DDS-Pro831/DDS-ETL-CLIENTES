# -*- coding: utf-8 -*-
"""
Ubicación: src/etl/scraper_utils.py
Propósito: Utilidades: robots.txt, fetch con rate limit, guardado raw y helpers.
"""

from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple
import time
import urllib.parse as urlparse
import requests
from urllib import robotparser


@dataclass
class FetchPolicy:
    user_agent: str
    rate_limit_seconds: int = 2
    timeout_seconds: int = 15


class RobotsGuard:
    def __init__(self, base_url: str, user_agent: str):
        self.base = base_url
        self.user_agent = user_agent
        self.rp = robotparser.RobotFileParser()
        robots_url = urlparse.urljoin(base_url if base_url.endswith("/") else base_url + "/", "robots.txt")
        try:
            self.rp.set_url(robots_url)
            self.rp.read()
        except Exception:
            # Si falla lectura, por seguridad permitimos solo raíz y dejamos que el servidor responda.
            pass

    def allowed(self, url: str) -> bool:
        try:
            return self.rp.can_fetch(self.user_agent, url)
        except Exception:
            return True  # fallback conservador (responderá el servidor)


def rate_limited_fetch(url: str, policy: FetchPolicy, last_call_ts: Optional[float]) -> Tuple[requests.Response, float]:
    now = time.time()
    if last_call_ts is not None:
        elapsed = now - last_call_ts
        wait = max(0, policy.rate_limit_seconds - elapsed)
        if wait > 0:
            time.sleep(wait)
    headers = {"User-Agent": policy.user_agent}
    resp = requests.get(url, headers=headers, timeout=policy.timeout_seconds)
    return resp, time.time()


def ensure_dirs(*dirs: Path):
    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)


def save_raw(content: bytes, root: Path, site_key: str, kind: str, filename: str) -> Path:
    """
    Guarda contenido crudo (html/json) en data/raw/<site>/<kind>/<filename>
    kind: 'html' | 'json'
    """
    folder = root / "data" / "raw" / site_key / kind
    ensure_dirs(folder)
    path = folder / filename
    path.write_bytes(content)
    return path
