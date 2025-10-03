# -*- coding: utf-8 -*-
"""
Ubicación: src/etl/scraper_config_loader.py
Propósito: Cargar y validar la configuración JSON para sitios de scraping.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from pathlib import Path
import json


@dataclass
class SiteSelectors:
    card: str
    name: str
    address: str
    phone: str
    email: str
    website: str


@dataclass
class UrlPatterns:
    pagination_param: str = "page"
    pagination_start: int = 1
    pagination_max: int = 1


@dataclass
class SiteConfig:
    key: str
    domain: str
    base_url: str
    start_urls: List[str]
    selectors: SiteSelectors
    url_patterns: UrlPatterns = field(default_factory=UrlPatterns)
    country_hint: Optional[str] = None
    enabled: bool = True
    user_agent: Optional[str] = None
    rate_limit_seconds: Optional[int] = None
    timeout_seconds: Optional[int] = None
    max_pages: Optional[int] = None


@dataclass
class ScraperConfig:
    default_user_agent: str
    default_rate_limit_seconds: int
    default_timeout_seconds: int
    default_max_pages: int
    sites: Dict[str, SiteConfig]


def load_scraper_config(path: Path) -> ScraperConfig:
    if not path.exists():
        raise FileNotFoundError(f"No se encontró config de scraping: {path}")
    raw = json.loads(path.read_text(encoding="utf-8"))

    default = raw.get("default", {})
    default_user_agent = default.get("user_agent", "ETL-ClienteBot/1.0")
    default_rate = int(default.get("rate_limit_seconds", 2))
    default_timeout = int(default.get("timeout_seconds", 15))
    default_max_pages = int(default.get("max_pages", 50))

    sites_cfg: Dict[str, SiteConfig] = {}
    for key, s in raw.get("sites", {}).items():
        selectors = s.get("selectors", {})
        sel = SiteSelectors(
            card=selectors.get("card", ".card"),
            name=selectors.get("name", "h3"),
            address=selectors.get("address", ".address"),
            phone=selectors.get("phone", ".phone"),
            email=selectors.get("email", "a[href^='mailto:']"),
            website=selectors.get("website", "a[href^='http']"),
        )
        up = s.get("url_patterns", {})
        patt = UrlPatterns(
            pagination_param=up.get("pagination_param", "page"),
            pagination_start=int(up.get("pagination_start", 1)),
            pagination_max=int(up.get("pagination_max", 1)),
        )
        sc = SiteConfig(
            key=key,
            domain=s["domain"],
            base_url=s["base_url"],
            start_urls=s.get("start_urls", []),
            selectors=sel,
            url_patterns=patt,
            country_hint=s.get("country_hint"),
            enabled=bool(s.get("enabled", True)),
            user_agent=s.get("user_agent"),
            rate_limit_seconds=s.get("rate_limit_seconds"),
            timeout_seconds=s.get("timeout_seconds"),
            max_pages=s.get("max_pages"),
        )
        sites_cfg[key] = sc

    return ScraperConfig(
        default_user_agent=default_user_agent,
        default_rate_limit_seconds=default_rate,
        default_timeout_seconds=default_timeout,
        default_max_pages=default_max_pages,
        sites=sites_cfg,
    )
