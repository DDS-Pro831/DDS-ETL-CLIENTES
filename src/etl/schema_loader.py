# -*- coding: utf-8 -*-
"""
Ubicación: src/etl/schema_loader.py
Propósito: Modelo y carga del esquema JSON para clientes (v1.0/v1.1).
- Soporta 'fuentes' (mapeos por dataset) y 'reglas'/'lectura' por fuente.
- Expone configuración para manejo de tipos numéricos y redirección de texto
  cuando el campo es 'int' o 'number' (texto_destino).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Set, Optional, Any

from .utils_text import normalize_header


# ==========================
# Dataclasses de configuración
# ==========================

@dataclass
class CampoDef:
    """
    Define un campo canónico del esquema.
    """
    nombre: str
    tipo: str = "string"                     # "string" | "int" | "number" | ...
    requerido: bool = False
    alias: List[str] = field(default_factory=list)
    default: Optional[str] = None
    catalogo: Optional[str] = None
    validacion: Optional[str] = None         # p.ej. "email"
    separadores_multiples: List[str] = field(default_factory=list)

    # Regla especial para tipos numéricos:
    # si llegan fragmentos NO numéricos, reubicar a este campo.
    # Si no se especifica, el loader creará '<nombre>_texto' automáticamente.
    texto_destino: Optional[str] = None


@dataclass
class MatchConfig:
    """
    Configuración de matching y normalización.
    """
    normalizar: List[str] = field(default_factory=lambda: ["lower", "trim", "remove_accents"])
    fuzzy_umbral: float = 0.88
    preferencia: List[str] = field(default_factory=lambda: ["alias", "fuzzy"])

    # Campo libre para hints específicos (p.ej. tratamiento de teléfonos).
    extra: Dict[str, Any] = field(default_factory=dict)


@dataclass
class IDEstrategia:
    """
    Estrategia de identificación primaria/única.
    """
    usar_columna: List[str] = field(default_factory=lambda: ["cliente_id", "id", "customer_id"])
    fallback_hash: List[str] = field(default_factory=lambda: ["nombre", "compania", "pais"])


@dataclass
class FuenteConfig:
    """
    Configuración por 'dataset' de origen (fuente).
    """
    pais_default: Optional[str] = None
    mapeo: Dict[str, List[str]] = field(default_factory=dict)  # canónico -> [columnas origen]
    reglas: Dict[str, Any] = field(default_factory=dict)       # reglas/hints por fuente
    lectura: Dict[str, Any] = field(default_factory=dict)      # hints de lectura (encoding, etc.)


@dataclass
class ClientesSchema:
    """
    Esquema completo para la entidad 'clientes'.
    """
    entidad: str = "clientes"
    version: str = "1.0"
    campos: List[CampoDef] = field(default_factory=list)
    estrategia_match: MatchConfig = field(default_factory=MatchConfig)
    id_estrategia: IDEstrategia = field(default_factory=IDEstrategia)

    # Sección opcional v1.1
    fuentes: Dict[str, FuenteConfig] = field(default_factory=dict)

    # Índices derivados para acelerar/manejar alias/defaults/tipos
    alias_index: Dict[str, Set[str]] = field(init=False, default_factory=dict)          # canónico -> {alias normalizados}
    requeridos_set: Set[str] = field(init=False, default_factory=set)                   # {nombres requeridos}
    tipos_map: Dict[str, str] = field(init=False, default_factory=dict)                 # canónico -> tipo
    defaults_map: Dict[str, str] = field(init=False, default_factory=dict)              # canónico -> default
    catalogos_map: Dict[str, str] = field(init=False, default_factory=dict)             # canónico -> catálogo
    validaciones_map: Dict[str, str] = field(init=False, default_factory=dict)          # canónico -> validación
    separadores_map: Dict[str, List[str]] = field(init=False, default_factory=dict)     # canónico -> separadores múltiples

    # Redirección de texto para campos numéricos:
    # canónico (numérico) -> nombre del campo destino para texto no numérico
    numeric_text_redirect: Dict[str, str] = field(init=False, default_factory=dict)

    def __post_init__(self):
        # Indexar alias y propiedades por campo
        self.alias_index = {}
        for c in self.campos:
            tgt = c.nombre
            alias = [tgt] + list(c.alias or [])
            self.alias_index[tgt] = {normalize_header(a) for a in alias}

        self.requeridos_set = {c.nombre for c in self.campos if c.requerido}
        self.tipos_map = {c.nombre: (c.tipo or "string") for c in self.campos}
        self.defaults_map = {c.nombre: c.default for c in self.campos if c.default is not None}
        self.catalogos_map = {c.nombre: c.catalogo for c in self.campos if c.catalogo}
        self.validaciones_map = {c.nombre: c.validacion for c in self.campos if c.validacion}
        self.separadores_map = {c.nombre: c.separadores_multiples for c in self.campos if c.separadores_multiples}

        # Preparar redirecciones para campos numéricos (int/number)
        self.numeric_text_redirect = {}
        for c in self.campos:
            if (c.tipo or "string").lower() in ("int", "integer", "number", "numeric", "float", "double", "decimal"):
                destino = c.texto_destino or f"{c.nombre}_texto"
                self.numeric_text_redirect[c.nombre] = destino

        # Asegurar que los destinos de texto existan en 'campos' si no fueron definidos
        # (se agregan "virtualmente" a efectos de defaults/alias; la validación real se hará en transform_validate)
        destinos_faltantes = [d for d in self.numeric_text_redirect.values()
                              if d not in {c.nombre for c in self.campos}]
        for d in destinos_faltantes:
            # Creamos un CampoDef lógico de tipo string, no requerido, sin alias
            self.campos.append(CampoDef(nombre=d, tipo="string", requerido=False))
            # Actualizar índices con el nuevo campo
            self.alias_index[d] = {normalize_header(d)}
            self.tipos_map[d] = "string"

        # NOTA: No modificamos defaults/catalogos/validaciones para campos agregados automáticamente.


# ==========================
# Funciones auxiliares de carga
# ==========================

def _as_campos(raw_campos: List[dict]) -> List[CampoDef]:
    out: List[CampoDef] = []
    for f in raw_campos or []:
        out.append(
            CampoDef(
                nombre=f["nombre"],
                tipo=f.get("tipo", "string"),
                requerido=f.get("requerido", False),
                alias=f.get("alias", []),
                default=f.get("default"),
                catalogo=f.get("catalogo"),
                validacion=f.get("validacion"),
                separadores_multiples=f.get("separadores_multiples", []),
                texto_destino=f.get("texto_destino"),
            )
        )
    return out


def _as_fuentes(raw_fuentes: Dict[str, Any]) -> Dict[str, FuenteConfig]:
    """
    Convierte la sección 'fuentes' del JSON en objetos FuenteConfig.
    Estructura esperada:
      {
        "crecex": {
          "pais_default": "Costa Rica",
          "mapeo": { "nombre": ["col1", "col2"], ... },
          "reglas": { ... },
          "lectura": { "encoding_preferido": ["latin1","cp1252","utf-8"] }
        },
        ...
      }
    """
    if not raw_fuentes:
        return {}
    out: Dict[str, FuenteConfig] = {}
    for k, v in raw_fuentes.items():
        out[k] = FuenteConfig(
            pais_default=v.get("pais_default"),
            mapeo=v.get("mapeo", {}) or {},
            reglas=v.get("reglas", {}) or {},
            lectura=v.get("lectura", {}) or {},
        )
    return out


# ==========================
# API principal de carga
# ==========================

def load_schema(path: Path) -> ClientesSchema:
    """
    Carga el JSON de esquema desde 'path' y devuelve un ClientesSchema
    con índices derivados y redirecciones numéricas preparadas.
    """
    if not path.exists():
        raise FileNotFoundError(f"No se encontró el JSON de esquema: {path}")

    raw = json.loads(path.read_text(encoding="utf-8"))

    estrategia_match_raw = raw.get("estrategia_match", {}) or {}
    id_estrategia_raw = raw.get("id_estrategia", {}) or {}

    schema = ClientesSchema(
        entidad=raw.get("entidad", "clientes"),
        version=raw.get("version", "1.0"),
        campos=_as_campos(raw.get("campos", [])),
        estrategia_match=MatchConfig(
            normalizar=estrategia_match_raw.get("normalizar", ["lower", "trim", "remove_accents"]),
            fuzzy_umbral=float(estrategia_match_raw.get("fuzzy_umbral", 0.88)),
            preferencia=estrategia_match_raw.get("preferencia", ["alias", "fuzzy"]),
            extra={k: v for k, v in estrategia_match_raw.items()
                   if k not in {"normalizar", "fuzzy_umbral", "preferencia"}},
        ),
        id_estrategia=IDEstrategia(
            usar_columna=id_estrategia_raw.get("usar_columna", ["cliente_id", "id", "customer_id"]),
            fallback_hash=id_estrategia_raw.get("fallback_hash", ["nombre", "compania", "pais"]),
        ),
        fuentes=_as_fuentes(raw.get("fuentes", {})),
    )
    return schema
