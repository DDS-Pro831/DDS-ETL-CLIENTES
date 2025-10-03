# -*- coding: utf-8 -*-
"""
Ubicación: src/etl/mapping.py
Propósito: Resolver mapeo header->campo destino usando mapeo por fuente, alias y fuzzy.
"""

from __future__ import annotations

import difflib
from typing import Dict, List, Tuple, Optional

from .schema_loader import ClientesSchema, FuenteConfig
from .utils_text import normalize_header


def _invert_fuente_mapeo(fuente_cfg: Optional[FuenteConfig]) -> Dict[str, str]:
    """
    Invierte el mapeo de la fuente:
        canónico -> [col1, col2, ...]
    a:
        normalize(colX) -> canónico

    Si no hay fuente o no hay mapeo, retorna {}.
    """
    if not fuente_cfg or not fuente_cfg.mapeo:
        return {}

    inv: Dict[str, str] = {}
    for canon, cols in fuente_cfg.mapeo.items():
        for col in cols or []:
            key = normalize_header(col)
            if key:  # evitar vacíos
                inv[key] = canon
    return inv


def build_reverse_map(
    schema: ClientesSchema,
    headers: List[str],
    source_key: Optional[str] = None
) -> Dict[str, str]:
    """
    Retorna dict {header_original -> target_field}.

    Orden de resolución:
      1) Mapeo por 'fuente' (si se especifica `source_key` y existe en schema.fuentes).
      2) Coincidencia exacta por alias normalizado.
      3) Fuzzy match (si está habilitado por preferencia).

    Parámetros
    ----------
    schema : ClientesSchema
        Esquema cargado (v1.0/v1.1).
    headers : List[str]
        Lista de nombres de columnas originales detectadas en el dataset.
    source_key : Optional[str]
        Nombre de la fuente (clave en schema.fuentes) para priorizar su mapeo específico.
        Ejemplos: "crecex", "amcham_cr", "construccion_cr", etc.

    Devuelve
    --------
    Dict[str, str]
        Diccionario {header_original -> nombre_campo_canónico}.
    """
    # 1) Preparar mapeo por fuente (si aplica)
    fuente_cfg = schema.fuentes.get(source_key) if source_key else None
    fuente_map_inv = _invert_fuente_mapeo(fuente_cfg)  # normalize(header) -> canónico

    # 2) Preparar alias normalizados globales
    alias_to_target: Dict[str, str] = {}
    for tgt, alias_norms in schema.alias_index.items():
        for a in alias_norms:
            alias_to_target[a] = tgt

    # 3) Config fuzzy
    fuzzy_th = float(schema.estrategia_match.fuzzy_umbral)
    allow_fuzzy = "fuzzy" in [x.lower() for x in schema.estrategia_match.preferencia]

    mapped: Dict[str, str] = {}

    # Resolver cada header en orden de prioridad
    for h in headers:
        key = normalize_header(h)

        # 1) Fuente (si el header coincide con el mapeo específico de la fuente)
        if key in fuente_map_inv:
            mapped[h] = fuente_map_inv[key]
            continue

        # 2) Alias exacto
        if key in alias_to_target:
            mapped[h] = alias_to_target[key]
            continue

        # 3) Fuzzy (último recurso)
        if allow_fuzzy and key:
            candidates = list(alias_to_target.keys())
            best = difflib.get_close_matches(key, candidates, n=1, cutoff=fuzzy_th)
            if best:
                mapped[h] = alias_to_target[best[0]]

    return mapped


def summarize_header_mapping(headers: List[str], mapping: Dict[str, str]) -> List[Tuple[str, str]]:
    """
    Genera lista [(header_original, target_field|'<sin_mapeo>')].
    Útil para el reporte de columnas encontradas.
    """
    out: List[Tuple[str, str]] = []
    for h in headers:
        out.append((h, mapping.get(h, "<sin_mapeo>")))
    return out
