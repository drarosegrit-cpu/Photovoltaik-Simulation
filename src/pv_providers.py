"""
Schnittstelle (Protocol) und Implementierungen für PV-Ertragsquellen.
Vorbereitet für eine spätere Anbindung an PVGIS-API- oder CSV-Daten.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

import numpy as np

from src.constants import HOURS_PER_YEAR, SPECIFIC_PV_YIELD_KWH_PER_KWP
from src.validation import require_finite, require_finite_non_negative, require_hourly_array

if TYPE_CHECKING:
    from src.profiles import TimeGrid


@dataclass(frozen=True)
class PVLocationConfig:
    """
    Standort- und Ausrichtungsparameter für PVGIS-Ertragsdaten.

    Konventionen (entsprechend PVGIS):
    - azimuth_deg: 0° = Süd, -90° = Ost, +90° = West, ±180° = Nord.
    - system_loss_pct: erwartete Systemverluste in % (für künftigen API-Abruf;
      in bereits geladenen PVGIS-Zeitreihen sind Verluste typischerweise enthalten).
    """

    latitude: float = 51.1657
    longitude: float = 10.4515
    tilt_deg: float = 30.0
    azimuth_deg: float = 0.0
    system_loss_pct: float = 14.0

    def __post_init__(self) -> None:
        lat = require_finite(self.latitude, "latitude")
        lon = require_finite(self.longitude, "longitude")
        tilt = require_finite(self.tilt_deg, "tilt_deg")
        az = require_finite(self.azimuth_deg, "azimuth_deg")
        loss = require_finite_non_negative(self.system_loss_pct, "system_loss_pct")
        if not (-90.0 <= lat <= 90.0):
            raise ValueError(f"latitude muss in [-90, 90] liegen (erhalten: {self.latitude}).")
        if not (-180.0 <= lon <= 180.0):
            raise ValueError(f"longitude muss in [-180, 180] liegen (erhalten: {self.longitude}).")
        if not (0.0 <= tilt <= 90.0):
            raise ValueError(f"tilt_deg muss in [0, 90] liegen (erhalten: {self.tilt_deg}).")
        if not (-180.0 <= az <= 180.0):
            raise ValueError(f"azimuth_deg muss in [-180, 180] liegen (erhalten: {self.azimuth_deg}).")
        if loss >= 100.0:
            raise ValueError(
                f"system_loss_pct muss in [0, 100) liegen (erhalten: {self.system_loss_pct})."
            )


class PVYieldProvider(Protocol):
    """Protokoll für austauschbare stündliche PV-Ertragsquellen (8760 Stunden)."""

    @property
    def name(self) -> str:
        """Menschenlesbarer Name der Ertragsquelle."""
        ...

    def get_hourly_yield(self, pv_kwp: float, time_grid: TimeGrid) -> np.ndarray:
        """Liefert den stündlichen PV-Ertrag in kWh/h über 8760 Stunden."""
        ...


def normalize_pvgis_hourly_series(watts_per_kwp: np.ndarray, pv_kwp: float) -> np.ndarray:
    """
    Validiert eine 8760-Stunden-PVGIS-Zeitreihe (W/kWp) und skaliert sie
    auf kWh/h für die gegebene Anlagenleistung (kWp).
    """
    kwp = require_finite_non_negative(pv_kwp, "pv_kwp")
    arr = require_hourly_array(watts_per_kwp, HOURS_PER_YEAR, "PVGIS-Zeitreihe")
    if kwp == 0.0:
        return np.zeros(HOURS_PER_YEAR, dtype=float)
    return (arr / 1000.0) * kwp


class SyntheticPVYieldProvider:
    """Synthetische, exakt auf den spezifischen Jahresertrag normierte PV-Ertragsquelle."""

    def __init__(self, specific_yield_kwh_per_kwp: float = SPECIFIC_PV_YIELD_KWH_PER_KWP) -> None:
        self.specific_yield_kwh_per_kwp = require_finite_non_negative(
            specific_yield_kwh_per_kwp, "specific_yield_kwh_per_kwp"
        )

    @property
    def name(self) -> str:
        return f"Synthetisch ({self.specific_yield_kwh_per_kwp:.0f} kWh/kWp)"

    def get_hourly_yield(self, pv_kwp: float, time_grid: TimeGrid) -> np.ndarray:
        kwp = require_finite_non_negative(pv_kwp, "pv_kwp")
        if len(time_grid.hours) != HOURS_PER_YEAR:
            raise ValueError(f"TimeGrid muss {HOURS_PER_YEAR} Stunden enthalten.")
        if kwp == 0.0 or self.specific_yield_kwh_per_kwp == 0.0:
            return np.zeros(HOURS_PER_YEAR, dtype=float)

        day_curve = np.maximum(0.0, np.sin((time_grid.hours % 24 - 6) * np.pi / 12))
        season_curve = 0.5 + 0.5 * np.sin((time_grid.days - 80) * np.pi / 182.5)
        raw_curve = day_curve * season_curve
        raw_sum = float(raw_curve.sum())
        if raw_sum <= 0.0:
            return np.zeros(HOURS_PER_YEAR, dtype=float)
        return raw_curve * (kwp * self.specific_yield_kwh_per_kwp / raw_sum)


class PVGISYieldProvider:
    """
    Vorbereiteter Adapter für stündliche PVGIS-Ertragsdaten (W/kWp).
    Kann bereits mit vorab geladenen 8760h-Arrays betrieben werden;
    ein direkter API-/CSV-Loader wird später angebunden.
    """

    def __init__(
        self,
        location: PVLocationConfig | None = None,
        hourly_watts_per_kwp: np.ndarray | None = None,
    ) -> None:
        self.location = location if location is not None else PVLocationConfig()
        self._hourly_watts_per_kwp: np.ndarray | None = None
        if hourly_watts_per_kwp is not None:
            self._hourly_watts_per_kwp = require_hourly_array(
                hourly_watts_per_kwp, HOURS_PER_YEAR, "PVGIS-Zeitreihe"
            ).copy()

    @property
    def name(self) -> str:
        return (
            f"PVGIS ({self.location.latitude:.2f}°, {self.location.longitude:.2f}°, "
            f"Neigung {self.location.tilt_deg:.0f}°)"
        )

    def get_hourly_yield(self, pv_kwp: float, time_grid: TimeGrid) -> np.ndarray:
        kwp = require_finite_non_negative(pv_kwp, "pv_kwp")
        if len(time_grid.hours) != HOURS_PER_YEAR:
            raise ValueError(f"TimeGrid muss {HOURS_PER_YEAR} Stunden enthalten.")
        if self._hourly_watts_per_kwp is None:
            raise NotImplementedError(
                "PVGIS-Datenquelle ist vorbereitet, aber noch nicht angebunden (CSV/API-Loader folgt)."
            )
        if kwp == 0.0:
            return np.zeros(HOURS_PER_YEAR, dtype=float)
        return (self._hourly_watts_per_kwp / 1000.0) * kwp
