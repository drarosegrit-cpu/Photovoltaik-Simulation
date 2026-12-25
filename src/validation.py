"""
Gemeinsame Validierungshelfer für numerische Eingaben und Zeitreihen.
"""

from __future__ import annotations

import math

import numpy as np


def require_finite_non_negative(value: float, name: str) -> float:
    """Prüft, dass value kein bool ist, endlich ist und >= 0 gilt."""
    if isinstance(value, (bool, np.bool_)):
        raise ValueError(f"{name} darf kein bool sein (erhalten: {value!r}).")
    try:
        val = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} muss eine Zahl sein (erhalten: {value!r}).") from exc
    if not math.isfinite(val) or val < 0.0:
        raise ValueError(f"{name} muss eine endliche Zahl >= 0 sein (erhalten: {value!r}).")
    return val


def require_finite(value: float, name: str) -> float:
    """Prüft, dass value kein bool ist und endlich ist."""
    if isinstance(value, (bool, np.bool_)):
        raise ValueError(f"{name} darf kein bool sein (erhalten: {value!r}).")
    try:
        val = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} muss eine Zahl sein (erhalten: {value!r}).") from exc
    if not math.isfinite(val):
        raise ValueError(f"{name} muss endlich sein (erhalten: {value!r}).")
    return val


def require_int_in_range(value: int, name: str, min_val: int, max_val: int | None = None) -> int:
    """Prüft, dass value ein echtes int (kein bool/float) innerhalb der Grenzen ist."""
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, np.integer)):
        raise ValueError(f"{name} muss eine ganze Zahl sein (erhalten: {value!r}).")
    val = int(value)
    if val < min_val or (max_val is not None and val > max_val):
        upper = f", {max_val}]" if max_val is not None else ", ∞)"
        raise ValueError(f"{name} muss in [{min_val}{upper} liegen (erhalten: {val}).")
    return val


def require_hourly_array(values: np.ndarray, expected_len: int, name: str) -> np.ndarray:
    """Prüft eine eindimensionale, nicht-boolesche, endliche, nicht-negative Zeitreihe."""
    raw = np.asarray(values)
    if raw.dtype == np.bool_:
        raise ValueError(f"{name} darf kein bool-Array sein.")
    try:
        arr = raw.astype(float, copy=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} muss numerisch sein.") from exc
    if arr.ndim != 1 or arr.shape[0] != expected_len:
        raise ValueError(
            f"{name} muss eindimensional mit exakt {expected_len} Werten sein "
            f"(erhalten: shape={arr.shape})."
        )
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{name} enthält NaN- oder Unendlich-Werte.")
    if np.any(arr < 0.0):
        raise ValueError(f"{name} enthält negative Werte.")
    return arr


def require_bool_hourly_array(values: np.ndarray, expected_len: int, name: str) -> np.ndarray:
    """Prüft eine eindimensionale boolesche Zeitreihe ohne stille Typkonvertierung."""
    raw = np.asarray(values)
    if raw.dtype != np.bool_:
        raise ValueError(f"{name} muss ein bool-Array sein (erhalten: dtype={raw.dtype}).")
    if raw.ndim != 1 or raw.shape[0] != expected_len:
        raise ValueError(
            f"{name} muss eindimensional mit exakt {expected_len} Einträgen sein "
            f"(erhalten: shape={raw.shape})."
        )
    return raw
