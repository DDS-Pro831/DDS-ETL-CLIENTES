# -*- coding: utf-8 -*-
"""
Ubicación: src/etl_cli.py
Propósito: CLI unificado para ejecutar pipelines de múltiples fuentes (Excel | Scraper).

Usos recomendados:

# Excel / CSV
python -m src.etl_cli --source excel \
  --config config/schema_clientes.json \
  --in-dir "Fuentes de Datos/Excel" \
  --out-dir output --logs-dir logs --reports-dir reports

# Scraper (usa scraper_sites.json)
python -m src.etl_cli --source scraper \
  --scraper-config config/scraper_sites.json \
  --site amcham_rd \
  --root .
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Modo dual de imports: soporta -m (paquete) y ejecución directa
if __package__ is None or __package__ == "":
    # Ejecutado como script: python src/etl_cli.py
    SRC_DIR = Path(__file__).resolve().parent
    sys.path.insert(0, str(SRC_DIR))  # habilita 'etl' como paquete bajo src/
    from etl.pipeline_excel import process_excel_dir            # type: ignore
    from etl.schema_loader import load_schema                   # type: ignore
    from etl.scraper_pipeline import run_site_scraper           # type: ignore
else:
    # Ejecutado como módulo: python -m src.etl_cli
    from .etl.pipeline_excel import process_excel_dir
    from .etl.schema_loader import load_schema
    from .etl.scraper_pipeline import run_site_scraper


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        description="ETL Clientes unificado (Excel | CSV | Scraper) basado en configs JSON."
    )
    p.add_argument(
        "--source",
        choices=["excel", "scraper"],
        default="excel",
        help="Fuente de datos a procesar: 'excel' (incluye .xlsx, .xls y .csv) o 'scraper'."
    )

    # Parámetros Excel/CSV
    p.add_argument("--config", type=str, default="config/schema_clientes.json",
                   help="[EXCEL/CSV] Ruta al JSON de esquema.")
    p.add_argument("--in-dir", type=str, default="Fuentes de Datos/Excel",
                   help="[EXCEL/CSV] Carpeta de entrada (buscará .xlsx, .xls y .csv).")
    p.add_argument("--out-dir", type=str, default="output",
                   help="[EXCEL/CSV] Carpeta de salida.")
    p.add_argument("--logs-dir", type=str, default="logs",
                   help="[EXCEL/CSV] Carpeta de logs/errores.")
    p.add_argument("--reports-dir", type=str, default="reports",
                   help="[EXCEL/CSV] Carpeta de reportes.")

    # Parámetros Scraper
    p.add_argument("--scraper-config", type=str, default="config/scraper_sites.json",
                   help="[SCRAPER] Ruta a config JSON de sitios.")
    p.add_argument("--site", type=str,
                   help="[SCRAPER] Clave del sitio en config (ej: amcham_rd).")
    p.add_argument("--root", type=str, default=".",
                   help="[SCRAPER] Carpeta raíz de salida (data/, reports/).")

    return p.parse_args(argv)


def run_excel(args) -> int:
    config_path = Path(args.config)
    in_dir = Path(args.in_dir)
    out_dir = Path(args.out_dir)
    logs_dir = Path(args.logs_dir)
    reports_dir = Path(args.reports_dir)

    if not config_path.exists():
        print(f"[ERROR][EXCEL] No existe el archivo de esquema: {config_path}")
        return 2
    if not in_dir.exists():
        print(f"[ERROR][EXCEL] No existe la carpeta de entrada: {in_dir}")
        return 2

    try:
        schema = load_schema(config_path)
    except Exception as e:
        print(f"[ERROR][EXCEL] Falló la carga del esquema: {e}")
        return 2

    try:
        out_csv = process_excel_dir(
            in_dir=in_dir,
            schema=schema,
            out_dir=out_dir,
            logs_dir=logs_dir,
            reports_dir=reports_dir,
        )
    except Exception as e:
        print(f"[ERROR][EXCEL] Proceso falló: {e}")
        return 1

    print(f"[OK][EXCEL] Consolidado CSV: {out_csv}")
    print(f"[OK][EXCEL] Reporte de columnas (CSV/JSON): {reports_dir / 'columns_found.csv'} | {reports_dir / 'columns_found.json'}")
    if (out_dir / "clientes_errores_global.csv").exists():
        print(f"[WARN][EXCEL] Errores globales: {out_dir / 'clientes_errores_global.csv'}")
    return 0


def run_scraper(args) -> int:
    scraper_cfg = Path(args.scraper_config)
    root = Path(args.root)

    if not scraper_cfg.exists():
        print(f"[ERROR][SCRAPER] No existe el archivo de config: {scraper_cfg}")
        return 2

    try:
        report = run_site_scraper(scraper_cfg, args.site, root)
    except Exception as e:
        print(f"[ERROR][SCRAPER] Proceso falló: {e}")
        return 1

    print("[OK][SCRAPER] Reporte resumido:")
    print(report)
    return 0


def main(argv=None):
    args = parse_args(argv)

    if args.source == "excel":
        return run_excel(args)
    elif args.source == "scraper":
        if not args.site:
            print("[ERROR][SCRAPER] Debes indicar --site (ej: amcham_rd).")
            return 2
        return run_scraper(args)

    print(f"[ERROR] Fuente desconocida: {args.source}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
