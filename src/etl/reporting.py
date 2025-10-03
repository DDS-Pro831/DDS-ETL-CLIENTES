# -*- coding: utf-8 -*-
"""
Ubicación: src/etl/reporting.py
Propósito: Generar reportes (CSV/JSON) de columnas encontradas y errores.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple, Optional


@dataclass
class ColumnsSeen:
    archivo: str
    hoja: str
    columnas: List[Tuple[str, str]]  # (header_original, target_field|<sin_mapeo>)
    source_key: Optional[str] = None

    def to_dict(self):
        return {
            "archivo": self.archivo,
            "hoja": self.hoja,
            "source_key": self.source_key,
            "columnas": [{"original": h, "mapeado": t} for h, t in self.columnas],
        }


def write_columns_report(records: List[ColumnsSeen], reports_dir: Path):
    """
    Escribe:
      - reports/columns_found.csv
      - reports/columns_found.json
    """
    reports_dir.mkdir(parents=True, exist_ok=True)
    csv_path = reports_dir / "columns_found.csv"
    json_path = reports_dir / "columns_found.json"

    # CSV plano (una fila por columna)
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        f.write("archivo,hoja,source_key,header_original,target_field\n")
        for r in records:
            for h, t in r.columnas:
                f.write(
                    f"{_escape_csv(r.archivo)},"
                    f"{_escape_csv(r.hoja)},"
                    f"{_escape_csv(r.source_key)},"
                    f"{_escape_csv(h)},"
                    f"{_escape_csv(t)}\n"
                )

    # JSON estructurado (por archivo/hoja)
    with json_path.open("w", encoding="utf-8") as f:
        json.dump([r.to_dict() for r in records], f, ensure_ascii=False, indent=2)

    return csv_path, json_path


def _escape_csv(s: Optional[str]) -> str:
    if s is None:
        return ""
    s = str(s)
    if any(ch in s for ch in [",", "\n", "\""]):
        s = s.replace("\"", "\"\"")
        return f"\"{s}\""
    return s
