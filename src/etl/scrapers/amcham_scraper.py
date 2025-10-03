# -*- coding: utf-8 -*-
"""
Ubicación: src/etl/scrapers/amcham_scraper.py
Propósito: Scraper específico para AMCHAM RD (amchamonline.com.do).
Nota: Usa selectores de config; intenta extraer campos mapeables a schema clientes.
"""

from __future__ import annotations
from typing import Dict, Iterable, List, Optional
from bs4 import BeautifulSoup  # pip install beautifulsoup4
from urllib.parse import urlencode, urljoin


def build_page_url(base: str, path_or_url: str, page_param: str, page_num: int) -> str:
    if "?" in path_or_url:
        return f"{path_or_url}&{page_param}={page_num}"
    sep = "&" if "?" in base else "?"
    return f"{path_or_url}{sep}{page_param}={page_num}"


def parse_listing(html: bytes, selectors: Dict[str, str], country_hint: Optional[str]) -> List[Dict]:
    soup = BeautifulSoup(html, "html.parser")
    cards = soup.select(selectors["card"]) or []
    rows: List[Dict] = []
    for card in cards:
        name_el = card.select_one(selectors["name"])
        addr_el = card.select_one(selectors["address"])
        phone_el = card.select_one(selectors["phone"])
        email_el = card.select_one(selectors["email"])
        web_el = card.select_one(selectors["website"])

        row = {
            "nombre": (name_el.get_text(strip=True) if name_el else None),
            "direccion": (addr_el.get_text(strip=True) if addr_el else None),
            "telefono": (phone_el.get_text(strip=True) if phone_el else None),
            "email": (email_el.get("href").replace("mailto:", "").strip() if email_el else None),
            "website": (web_el.get("href").strip() if web_el else None),
            "pais": country_hint or None,
        }
        rows.append(row)
    return rows


def iter_paginated_urls(start_url: str, base_url: str, page_param: str, start: int, max_pages: int) -> Iterable[str]:
    """
    Genera URLs paginadas; si no hay paginación, retorna solo la start_url.
    """
    yield start_url
    for p in range(start + 1, start + max_pages):
        yield build_page_url(base_url, start_url, page_param, p)
