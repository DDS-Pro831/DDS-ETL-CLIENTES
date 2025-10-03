# -*- coding: utf-8 -*-
"""
Ubicación: src/etl/excel_reader.py
Propósito: Descubrir archivos Excel y leer todas sus hojas a DataFrames.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Tuple

import pandas as pd

from .utils_text import normalize_value


def discover_excel_files(in_dir: Path) -> List[Path]:
    """
    Busca archivos tabulares en el directorio dado (no recursivo).
    Soporta: .xlsx, .xls, .csv
    """
    patterns = ["*.xlsx", "*.xls", "*.csv"]
    files: List[Path] = []
    for p in patterns:
        files.extend(in_dir.glob(p))
    return sorted(files)


def read_excel_all_sheets(path: Path) -> List[Tuple[str, pd.DataFrame]]:
    """
    Devuelve lista de (sheet_name, df) con dtype=str para preservar formatos.
    Para CSV retorna una sola "hoja" con nombre '__csv__'.
    Omite hojas vacías.
    """
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return _read_csv_as_single_sheet(path)

    # Excel: xlsx/xls
    try:
        data = pd.read_excel(path, sheet_name=None, dtype=str, engine="openpyxl")
    except Exception as e:
        raise RuntimeError(f"Error leyendo Excel '{path.name}': {e}")

    out: List[Tuple[str, pd.DataFrame]] = []
    for sheet, df in data.items():
        if df is None or df.empty:
            continue
        # Normalizar cabeceras a string y valores
        df.columns = [str(c) for c in df.columns]
        df = df.map(normalize_value)

        # Si tras normalizar quedó vacío, lo omitimos
        if df.dropna(how="all").empty:
            continue

        out.append((sheet, df))
    return out


# ------------------------- Helpers ------------------------- #

def _read_csv_as_single_sheet(path: Path) -> List[Tuple[str, pd.DataFrame]]:
    """
    Intenta leer un CSV probando varios encodings comunes y preservando dtype=str.
    Devuelve una sola tupla ("__csv__", df).
    """
    encodings_to_try = ["utf-8-sig", "utf-8", "latin1", "cp1252"]
    last_err: Exception | None = None
    for enc in encodings_to_try:
        try:
            df = pd.read_csv(path, dtype=str, encoding=enc)
            break
        except Exception as e:
            last_err = e
            df = None
    if df is None:
        raise RuntimeError(f"Error leyendo CSV '{path.name}': {last_err}")

    if df.empty:
        return []

    # Normalización de valores
    df.columns = [str(c) for c in df.columns]
    df = df.map(normalize_value)

    if df.dropna(how="all").empty:
        return []

    return [("__csv__", df)]
