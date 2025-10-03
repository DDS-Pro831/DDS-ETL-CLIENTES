# -*- coding: utf-8 -*-
"""
Ubicación: src/etl/utils_text.py
Propósito: Utilidades de normalización de textos/headers/valores.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Optional


def strip_accents(s: Optional[str]) -> str:
    """Elimina tildes y diacríticos Unicode."""
    if s is None:
        return ""
    return "".join(
        c for c in unicodedata.normalize("NFD", str(s))
        if unicodedata.category(c) != "Mn"
    )


def normalize_header(s: str) -> str:
    """
    Normaliza encabezados para matching robusto:
    - minúsculas
    - sin tildes
    - reemplaza separadores no alfanum. por espacio
    - colapsa espacios
    """
    s = strip_accents(str(s)).lower().strip()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def normalize_value(v):
    """Normalización ligera de valores de celdas."""
    try:
        import pandas as pd  # local import para tiempos de carga mínimos
        if pd.isna(v):
            return None
    except Exception:
        pass

    if isinstance(v, str):
        t = v.strip()
        return t if t != "" else None
    return v


def safe_str(v) -> str:
    """Convierte a str seguro para logs/hash."""
    return "" if v is None else str(v)


def to_bool(s: str) -> bool:
    if s is None:
        return False
    s = normalize_header(s)
    return s in {"si", "true", "1", "y", "yes", "ok"}
