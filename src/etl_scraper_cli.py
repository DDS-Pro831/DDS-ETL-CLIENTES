# -*- coding: utf-8 -*-
"""
Ubicación: src/etl_scraper_cli.py
Propósito: CLI para ejecutar una fuente de scraping (wrapper específico).
Uso:
  python -m src.etl_scraper_cli --site amcham_rd --config config/scraper_sites.json --root .
"""

from __future__ import annotations
import argparse
import sys
from pathlib import Path

# Modo dual (módulo o script)
if __package__ is None or __package__ == "":
    SRC_DIR = Path(__file__).resolve().parent
    sys.path.insert(0, str(SRC_DIR))
    from etl.scraper_pipeline import run_site_scraper  # type: ignore
else:
    from .etl.scraper_pipeline import run_site_scraper


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Scraper de directorios públicos (fuente alternativa).")
    p.add_argument("--site", required=True, help="Clave del sitio en config (ej: amcham_rd)")
    p.add_argument("--config", type=str, default="config/scraper_sites.json", help="Ruta a config JSON de sitios.")
    p.add_argument("--root", type=str, default=".", help="Carpeta raíz de salida (data/, reports/).")
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    report = run_site_scraper(Path(args.config), args.site, Path(args.root))
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
