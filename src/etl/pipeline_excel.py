# -*- coding: utf-8 -*-
"""
Ubicación: src/etl/pipeline_excel.py
Propósito: Orquestación del ETL para fuentes Excel + reporte de columnas.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import List, Optional, Dict

import pandas as pd

from .excel_reader import discover_excel_files, read_excel_all_sheets
from .mapping import build_reverse_map, summarize_header_mapping
from .reporting import ColumnsSeen, write_columns_report
from .schema_loader import ClientesSchema
from .transform_validate import apply_defaults_and_types, validate_requireds, ensure_id


def _detect_source_key(fname: str, sheet_name: str, schema: ClientesSchema) -> Optional[str]:
    """
    Heurística sencilla para determinar la 'fuente' a partir del nombre de archivo/hoja.
    Busca si alguna clave de schema.fuentes aparece como subcadena (case-insensitive).
    Prioriza el nombre de archivo y, en segundo lugar, el nombre de la hoja.

    Ej.: 'amcham.csv' -> 'amcham_cr' si la clave existe; 'Supermercados' -> 'amcham_rd_supermercados', etc.
    """
    keys = list(schema.fuentes.keys())
    if not keys:
        return None

    f = fname.lower()
    s = (sheet_name or "").lower()

    # Match exacto por subcadena en filename
    for k in keys:
        if k.lower() in f:
            return k

    # Match por hoja
    for k in keys:
        if k.lower() in s:
            return k

    # Heurísticas básicas por palabas clave, si las claves siguen patrón conocido
    # (solo si no encontramos nada directo)
    hints: Dict[str, List[str]] = {
        "amcham_rd_supermercados": ["supermerc", "market"],
        "amcham_rd_farmacias": ["farmacia", "pharma"],
        "amcham_rd_bancos": ["banco", "bank"],
        "amcham_rd_abogados": ["abogado", "law"],
        "amcham_rd_farmaceuticos_productos": ["farmaceut", "pharma", "productos"],
        "amcham_cr": ["amcham", "camara americana", "american chamber"],
        "crecex": ["crecex"],
        "directorios_cr": ["directorioscostarica", "directorio", "directorios cr"],
        "pymes_cr": ["pymes"],
        "construccion_cr": ["construccion", "directorist"],
    }

    for k, words in hints.items():
        if k in schema.fuentes:
            if any(w in f for w in words) or any(w in s for w in words):
                return k

    return None


def process_excel_dir(in_dir: Path, schema: ClientesSchema, out_dir: Path, logs_dir: Path, reports_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    excel_files = discover_excel_files(in_dir)
    combined_ok: List[pd.DataFrame] = []
    columns_seen_records: List[ColumnsSeen] = []
    all_errors: List[pd.DataFrame] = []

    if not excel_files:
        print(f"[AVISO] No se encontraron .xlsx en {in_dir}")
        final_csv = out_dir / "clientes_unificado.csv"
        pd.DataFrame().to_csv(final_csv, index=False, encoding="utf-8-sig")
        write_columns_report(columns_seen_records, reports_dir)
        return final_csv

    for fpath in excel_files:
        for sheet_name, df in read_excel_all_sheets(fpath):
            if df.empty:
                continue

            # Detectamos la fuente para priorizar su mapeo específico
            source_key = _detect_source_key(fpath.name, sheet_name, schema)

            # Mapeo por fuente -> alias -> fuzzy
            header_map = build_reverse_map(schema, df.columns.tolist(), source_key=source_key)
            columns_seen_records.append(
                ColumnsSeen(
                    archivo=fpath.name,
                    hoja=sheet_name,
                    columnas=summarize_header_mapping(df.columns.tolist(), header_map),
                )
            )

            # Proyección a columnas mapeadas (solo lo que tenga destino)
            mapped_df = _project_df(df, header_map)

            # Metadatos
            mapped_df["_origen_archivo"] = fpath.name
            mapped_df["_origen_hoja"] = sheet_name
            mapped_df["_ingestion_ts"] = datetime.now().isoformat(timespec="seconds")
            if source_key:
                mapped_df["_source_key"] = source_key

            # Transformaciones (incluye separación numérico->texto y casteos)
            mapped_df = apply_defaults_and_types(mapped_df, schema)
            mapped_df = ensure_id(mapped_df, schema)
            df_ok, df_err = validate_requireds(mapped_df, schema)

            if not df_err.empty:
                err_file = logs_dir / f"errores_{fpath.stem}_{sheet_name}.csv"
                df_err.to_csv(err_file, index=False, encoding="utf-8-sig")
                all_errors.append(df_err)
            if not df_ok.empty:
                combined_ok.append(df_ok)

    # Consolidado
    final_df = pd.concat(combined_ok, ignore_index=True) if combined_ok else pd.DataFrame()
    if "cliente_id" in final_df.columns and not final_df.empty:
        final_df = final_df.drop_duplicates(subset=["cliente_id"])

    # Orden de columnas: primero los del schema (incluye destinos _texto), luego otras y metadatos al final
    ordered = [c for c in schema.tipos_map.keys() if c in final_df.columns]
    # Asegurar que destinos de texto generados por el loader se incluyan si no están en tipos_map
    for d in getattr(schema, "numeric_text_redirect", {}).values():
        if d in final_df.columns and d not in ordered:
            ordered.append(d)

    meta_cols = [c for c in ["_source_key", "_origen_archivo", "_origen_hoja", "_ingestion_ts"] if c in final_df.columns]
    other_cols = [c for c in final_df.columns if c not in set(ordered + meta_cols)]
    if not final_df.empty:
        final_df = final_df[ordered + other_cols + meta_cols]

    # Salidas
    csv_path = out_dir / "clientes_unificado.csv"
    parquet_path = out_dir / "clientes_unificado.parquet"
    final_df.to_csv(csv_path, index=False, encoding="utf-8-sig")
    try:
        final_df.to_parquet(parquet_path, index=False)
    except Exception as e:
        print(f"[AVISO] No se pudo escribir Parquet: {e} (se deja solo CSV)")

    # Reporte de columnas
    write_columns_report(columns_seen_records, reports_dir)

    # Resumen de errores global
    if all_errors:
        pd.concat(all_errors, ignore_index=True).to_csv(
            out_dir / "clientes_errores_global.csv", index=False, encoding="utf-8-sig"
        )

    return csv_path


def _project_df(df: pd.DataFrame, header_map):
    """Crea un DataFrame solo con columnas mapeadas header->target."""
    mapped_df = pd.DataFrame()
    for src, tgt in header_map.items():
        if src in df.columns:
            mapped_df[tgt] = df[src]
    return mapped_df
