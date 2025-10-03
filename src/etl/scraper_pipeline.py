# -*- coding: utf-8 -*-
"""
Ubicación: src/etl/scraper_pipeline.py
Propósito: Orquestar scraping: robots, rate-limit, parse, guardar raw y processed.
"""

from __future__ import annotations
from typing import Dict, List
from pathlib import Path
import json
import pandas as pd

from .scraper_config_loader import load_scraper_config, ScraperConfig, SiteConfig
from .scraper_utils import RobotsGuard, FetchPolicy, rate_limited_fetch, ensure_dirs, save_raw
from .scrapers.amcham_scraper import iter_paginated_urls, parse_listing


def _site_policy(cfg: ScraperConfig, site: SiteConfig) -> FetchPolicy:
    return FetchPolicy(
        user_agent=site.user_agent or cfg.default_user_agent,
        rate_limit_seconds=int(site.rate_limit_seconds or cfg.default_rate_limit_seconds),
        timeout_seconds=int(site.timeout_seconds or cfg.default_timeout_seconds),
    )


def run_site_scraper(config_path: Path, site_key: str, out_root: Path) -> Dict:
    cfg = load_scraper_config(config_path)
    if site_key not in cfg.sites:
        raise KeyError(f"Site '{site_key}' no está definido en {config_path}")
    site = cfg.sites[site_key]
    if not site.enabled:
        return {"site": site_key, "status": "disabled"}

    ensure_dirs(out_root / "data" / "processed" / site_key, out_root / "reports")

    policy = _site_policy(cfg, site)
    robots = RobotsGuard(site.base_url, policy.user_agent)

    all_rows: List[Dict] = []
    last_ts = None
    pages_fetched = 0

    selectors = {
        "card": site.selectors.card,
        "name": site.selectors.name,
        "address": site.selectors.address,
        "phone": site.selectors.phone,
        "email": site.selectors.email,
        "website": site.selectors.website,
    }

    for start_url in site.start_urls:
        for url in iter_paginated_urls(
            start_url,
            site.base_url,
            site.url_patterns.pagination_param,
            site.url_patterns.pagination_start,
            min(site.url_patterns.pagination_max, site.max_pages or cfg.default_max_pages),
        ):
            if not robots.allowed(url):
                continue
            resp, last_ts = rate_limited_fetch(url, policy, last_ts)
            pages_fetched += 1
            raw_path = save_raw(resp.content, out_root, site_key, "html", f"page_{pages_fetched}.html")
            if resp.status_code != 200:
                continue
            rows = parse_listing(resp.content, selectors, site.country_hint)
            all_rows.extend(rows)

    # Persist processed
    df = pd.DataFrame(all_rows)
    processed_dir = out_root / "data" / "processed" / site_key
    csv_path = processed_dir / "clientes_scraped.csv"
    parquet_path = processed_dir / "clientes_scraped.parquet"
    df.to_csv(csv_path, index=False, encoding="utf-8-sig")
    try:
        df.to_parquet(parquet_path, index=False)
    except Exception:
        pass

    # Report
    report = {
        "site": site_key,
        "rows": len(all_rows),
        "pages_fetched": pages_fetched,
        "output_csv": str(csv_path),
        "output_parquet": str(parquet_path),
    }
    (out_root / "reports" / f"scraper_summary_{site_key}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
