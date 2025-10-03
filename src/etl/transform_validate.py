# -*- coding: utf-8 -*-
"""
Ubicación: src/etl/transform_validate.py
Propósito: Transformaciones de tipos, defaults, validación y generación de IDs.
"""

from __future__ import annotations

import hashlib
import re
from typing import List, Tuple

import pandas as pd

from .schema_loader import ClientesSchema
from .utils_text import safe_str


# ---------------- Núcleo: separación numérico vs texto ---------------- #

def _extract_int_and_text(val: str) -> Tuple[str | None, str | None]:
    """
    Extrae dígitos contiguos (solo 0-9) para enteros y devuelve (numero_str, texto_str).
    - numero_str: solo dígitos concatenados o None si no hay.
    - texto_str: todo lo NO dígito (incluye signos, paréntesis, espacios, etc.), normalizado con strip();
                 None si queda vacío.
    """
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None, None
    s = str(val)
    digits = "".join(re.findall(r"\d", s))
    # Todo lo que no sea dígito queda como texto
    text = "".join(ch for ch in s if not ch.isdigit()).strip()
    if text == "":
        text = None
    if digits == "":
        digits = None
    return digits, text


def _extract_float_and_text(val: str) -> Tuple[str | None, str | None]:
    """
    Extrae el primer número (entero o decimal) de un string y devuelve (numero_str_normalizado, texto_str).
    - Soporta separador decimal con '.' o ',' (se normaliza a '.').
    - El resto del contenido se envía a texto.
    """
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None, None
    s = str(val)
    m = re.search(r"[-+]?\d+(?:[.,]\d+)?", s)
    if not m:
        # No hay número, todo es texto
        text = s.strip() or None
        return None, text
    num_raw = m.group(0).replace(",", ".")
    # Resto como texto (quitamos solo la primera ocurrencia del número detectado)
    before = s[:m.start()]
    after = s[m.end():]
    text = (before + after).strip() or None
    return num_raw, text


def split_numeric_fragments(df: pd.DataFrame, schema: ClientesSchema) -> pd.DataFrame:
    """
    Para cada campo numérico (int/number/float/decimal) definido en el schema:
      - Si existe en el DF, divide el contenido en parte numérica y parte texto.
      - Escribe la parte texto en el destino configurado (schema.numeric_text_redirect[col]).
      - Deja en la columna original SOLO el valor numérico (como string por ahora).
    Luego, el casteo final de tipos se hará en apply_defaults_and_types().
    """
    if not schema.numeric_text_redirect:
        return df

    df = df.copy()
    for col, texto_dest in schema.numeric_text_redirect.items():
        if col not in df.columns:
            # Si no existe la columna, creamos la de texto vacía igual
            if texto_dest not in df.columns:
                df[texto_dest] = pd.NA
            continue

        # Asegurar columna destino existe
        if texto_dest not in df.columns:
            df[texto_dest] = pd.NA

        # Determinar extractor según tipo
        tipo = (schema.tipos_map.get(col) or "string").lower()
        if tipo in ("int", "integer"):
            extractor = _extract_int_and_text
        elif tipo in ("float", "double", "decimal", "number", "numeric"):
            extractor = _extract_float_and_text
        else:
            # No numérico => no aplica
            continue

        nums: list[str | None] = []
        texts: list[str | None] = []
        for v in df[col].tolist():
            if v is None or (isinstance(v, float) and pd.isna(v)):
                nums.append(None)
                texts.append(None)
            else:
                n, t = extractor(v)
                nums.append(n)
                texts.append(t)

        # Escribir resultados
        df[col] = nums
        # Combinar respetando valores previos en destino si ya existían
        if df[texto_dest].isna().all():
            df[texto_dest] = texts
        else:
            # Si ya había algo en texto_dest, concatenar inteligentemente
            prev = df[texto_dest].astype("string").where(df[texto_dest].notna(), None)
            new = []
            for p, t in zip(prev, texts):
                if p and t and str(t).strip():
                    new.append(f"{p} | {t}")
                else:
                    new.append(t if (t and str(t).strip()) else p)
            df[texto_dest] = new

    return df


# ---------------- Aplicación de tipos y defaults ---------------- #

def apply_defaults_and_types(df: pd.DataFrame, schema: ClientesSchema) -> pd.DataFrame:
    """
    Aplica:
      1) Separación de fragmentos no numéricos para campos int/number -> <campo>_texto.
      2) Conversión de tipos.
      3) Defaults.
    """
    # 1) Separación numérico/texto para campos definidos como numéricos
    df = split_numeric_fragments(df, schema)

    # 2) Tipos
    for col, tipo in schema.tipos_map.items():
        if col not in df.columns:
            continue
        t = (tipo or "string").lower()
        if t == "string":
            df[col] = df[col].astype("string").where(df[col].notna(), None)
        elif t in ("int", "integer"):
            # Parseo inicial a numérico desde lo que venga (string dígitos, etc.)
            # OJO: to_numeric devolverá float64 si hay NA; luego casteamos a Int64 (nullable).
            num = pd.to_numeric(df[col], errors="coerce")

            # --- 1) Detectar valores con parte fraccionaria (no enteros) ---
            non_int_mask = num.notna() & ((num % 1) != 0)

            # --- 2) Detectar posibles overflows por longitud de dígitos (>18) ---
            # Usamos el valor ORIGINAL (string) para contar dígitos y evitar cast peligroso.
            orig_str = df[col].astype("string")
            digit_len = orig_str.fillna("").str.replace(r"\D", "", regex=True).str.len()
            overflow_mask = digit_len > 18  # más de 18-19 dígitos puede exceder int64

            # Unificamos máscara de casos inseguros
            unsafe_mask = (non_int_mask | overflow_mask) & num.notna()

            if unsafe_mask.any():
                # Enviar el ORIGINAL a <campo>_texto (si existe en el schema)
                dest = schema.numeric_text_redirect.get(col)
                if dest:
                    if dest not in df.columns:
                        df[dest] = pd.NA
                    prev = df.loc[unsafe_mask, dest].astype("string").where(
                        df.loc[unsafe_mask, dest].notna(), None
                    )
                    orig = df.loc[unsafe_mask, col].astype("string")
                    df.loc[unsafe_mask, dest] = [
                        (p + " | " + o) if (p and o) else (o if o else p)
                        for p, o in zip(prev, orig)
                    ]

                # Anular los casos inseguros para evitar errores al castear a Int64
                num.loc[unsafe_mask] = pd.NA

            # Casteo seguro a entero nullable
            df[col] = num.astype("Int64")



        elif t in ("float", "double", "decimal", "number", "numeric"):
            # Nota: ya normalizamos ',' a '.' en split; aquí parseamos a float
            df[col] = pd.to_numeric(df[col], errors="coerce")
        elif t in ("date", "datetime"):
            df[col] = pd.to_datetime(df[col], errors="coerce")

    # 3) Defaults
    for col, default in schema.defaults_map.items():
        if col in df.columns:
            df[col] = df[col].where(df[col].notna(), default)
        else:
            df[col] = default

    return df


# ---------------- Validaciones y ID ---------------- #

def validate_requireds(df: pd.DataFrame, schema: ClientesSchema) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Separa (ok, errores) según campos requeridos.
    Agrega columna '_error' con causa.
    """
    reqs = schema.requeridos_set
    if not reqs:
        return df.copy(), pd.DataFrame(columns=list(df.columns) + ["_error"])

    df_ok = df.copy()
    mask_err = pd.Series(False, index=df_ok.index)
    reasons = pd.Series("", index=df_ok.index, dtype="string")

    for req in reqs:
        if req not in df_ok.columns:
            mask_err |= True
            reasons = reasons.where(~mask_err, other=f"Falta columna requerida: {req}")
        else:
            m = df_ok[req].isna() | (df_ok[req].astype(str).str.strip() == "")
            reasons = reasons.mask(m & (reasons == ""), f"Valor requerido vacío: {req}")
            mask_err |= m

    df_err = df_ok[mask_err].copy()
    if not df_err.empty:
        df_err["_error"] = reasons[mask_err]
    df_ok = df_ok[~mask_err].copy()
    return df_ok, df_err


def compute_hash(row: pd.Series, cols: List[str]) -> str:
    payload = "||".join(safe_str(row.get(c, "")).strip().lower() for c in cols)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def ensure_id(df: pd.DataFrame, schema: ClientesSchema) -> pd.DataFrame:
    """
    Si hay columna(s) de id válidas las usa; si no, genera hash estable con fallback.
    """
    usable = [c for c in schema.id_estrategia.usar_columna if c in df.columns]
    if usable:
        for c in usable:
            if c in df.columns and df[c].notna().any():
                df["cliente_id"] = df[c].fillna(pd.NA).astype("string")
                break

    if "cliente_id" not in df.columns or df["cliente_id"].isna().all():
        fallback = [c for c in schema.id_estrategia.fallback_hash if c in df.columns]
        if not fallback:
            fallback = [c for c in df.columns if c != "cliente_id"]
        df["cliente_id"] = df.apply(lambda r: compute_hash(r, fallback), axis=1)
    return df


# ---------------- Extra: normalizaciones específicas ---------------- #

def normalize_phone(value: str) -> str | None:
    """Quita caracteres no numéricos y conserva dígitos, opcionalmente formatea."""
    if value is None or pd.isna(value):
        return None
    digits = re.sub(r"\D", "", str(value))
    return digits if digits else None


def enrich_custom_fields(df: pd.DataFrame) -> pd.DataFrame:
    """
    Aplica reglas adicionales:
      - Combinar telefono + telefono_alt en lista normalizada.
      - Concatenar descripcion_1..4 en observaciones.
    """
    # Normalizar teléfonos
    if "telefono" in df.columns or "telefono_alt" in df.columns:
        tel1 = df["telefono"].map(normalize_phone) if "telefono" in df.columns else pd.Series([None] * len(df))
        tel2 = df["telefono_alt"].map(normalize_phone) if "telefono_alt" in df.columns else pd.Series([None] * len(df))
        combined = []
        for t1, t2 in zip(tel1, tel2):
            phones = []
            if t1: phones.append(t1)
            if t2 and t2 != t1: phones.append(t2)
            combined.append(phones if phones else None)
        df["telefonos_normalizados"] = combined

    # Concatenar descripciones
    desc_cols = [c for c in ["descripcion_1", "descripcion_2", "descripcion_3", "descripcion_4"] if c in df.columns]
    if desc_cols:
        df["observaciones"] = df[desc_cols].fillna("").apply(
            lambda r: " | ".join([str(x).strip() for x in r if str(x).strip()]),
            axis=1
        )
        df["observaciones"] = df["observaciones"].replace("", None)

    return df
