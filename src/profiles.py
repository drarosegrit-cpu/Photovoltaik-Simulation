"""
Generierung der Last- und Erzeugungsprofile über 8760 Stunden.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Dict, List

import numpy as np
import pandas as pd

from src.constants import (
    HOURS_PER_YEAR,
    MONTH_DAYS,
    MONTH_NAMES,
    WEEKDAYS,
    H0_PATTERNS,
)
from src.pv_providers import PVYieldProvider, SyntheticPVYieldProvider
from src.validation import (
    require_bool_hourly_array,
    require_finite_non_negative,
    require_int_in_range,
)


@dataclass
class TimeGrid:
    """Zeitgitter-Informationen für die Jahresbetrachtung."""
    hours: np.ndarray
    days: np.ndarray
    date_range: pd.DatetimeIndex
    day_to_month: np.ndarray


@dataclass
class LoadProfiles:
    """Zusammenfassung aller berechneten Last- und Erzeugungsprofile."""
    load_base: np.ndarray
    load_ev: np.ndarray
    load_ac: np.ndarray
    total_load: np.ndarray
    pv_yield: np.ndarray
    time_grid: TimeGrid
    ev_plugged: np.ndarray = field(default_factory=lambda: np.zeros(HOURS_PER_YEAR, dtype=bool))
    ev_drive_kwh: np.ndarray = field(default_factory=lambda: np.zeros(HOURS_PER_YEAR, dtype=float))


def create_time_grid(start_date: str = "2026-01-01 00:00") -> TimeGrid:
    """Erzeugt das standardisierte 8760-Stunden Zeitgitter."""
    hours = np.arange(HOURS_PER_YEAR)
    days = hours // 24
    date_range = pd.date_range(start=start_date, periods=HOURS_PER_YEAR, freq="h")
    # Konsistent zum tatsächlichen Datumsindex (auch bei Schaltjahr-Startdatum)
    day_to_month = date_range[::24].month.to_numpy() - 1

    return TimeGrid(
        hours=hours,
        days=days,
        date_range=date_range,
        day_to_month=day_to_month,
    )


def calculate_ev_annual_kwh(km_per_month: float, kwh_per_100km: float) -> float:
    """Berechnet den jährlichen EV-Fahrstrombedarf aus Monatsfahrleistung und Verbrauch."""
    km = require_finite_non_negative(km_per_month, "km_per_month")
    cons = require_finite_non_negative(kwh_per_100km, "kwh_per_100km")
    return km * 12.0 * cons / 100.0


def calculate_h0_profile(verbrauch_haushalt: float, time_grid: TimeGrid) -> np.ndarray:
    """
    Berechnet das BDEW H0 Standardlastprofil skaliert auf den Jahresverbrauch.
    """
    consumption = require_finite_non_negative(verbrauch_haushalt, "verbrauch_haushalt")
    if consumption == 0.0:
        return np.zeros(HOURS_PER_YEAR)

    load_raw = np.zeros(HOURS_PER_YEAR)
    weekdays = time_grid.date_range.dayofweek.to_numpy()
    for h_idx in range(HOURS_PER_YEAR):
        d_idx = time_grid.days[h_idx]
        tod = h_idx % 24
        dow = int(weekdays[h_idx])

        if d_idx < 79 or d_idx >= 304:
            saison = 'winter'
        elif 134 <= d_idx < 257:
            saison = 'sommer'
        else:
            saison = 'uebergang'

        tagestyp = 'werktag' if dow < 5 else ('samstag' if dow == 5 else 'sonntag')
        load_raw[h_idx] = H0_PATTERNS[saison][tagestyp][tod]

    raw_sum = load_raw.sum()
    return load_raw * (verbrauch_haushalt / raw_sum) if raw_sum > 0 else np.zeros(HOURS_PER_YEAR)


def calculate_ev_plugged_mask(
    ev_days: List[str],
    ev_start: int,
    ev_end: int,
    time_grid: TimeGrid,
) -> np.ndarray:
    """
    Erzeugt eine boolesche 8760h-Maske, wann das EV zuhause angesteckt ist
    (inkl. Übermitternacht-Logik und realer Kalender-Wochentage).
    """
    start_h = require_int_in_range(ev_start, "ev_start", 0, 23)
    end_h = require_int_in_range(ev_end, "ev_end", 0, 23)
    if not ev_days:
        return np.zeros(HOURS_PER_YEAR, dtype=bool)

    invalid_days = [d for d in ev_days if d not in WEEKDAYS]
    if invalid_days:
        raise ValueError(f"Unbekannte Wochentage in ev_days: {invalid_days}.")

    selected_day_indices = [WEEKDAYS.index(d) for d in dict.fromkeys(ev_days)]
    weekdays = time_grid.date_range.dayofweek.to_numpy()
    tods = time_grid.hours % 24

    if start_h <= end_h:
        in_day = np.isin(weekdays, selected_day_indices)
        return in_day & (tods >= start_h) & (tods <= end_h)

    in_day = np.isin(weekdays, selected_day_indices)
    prev_day = np.isin((weekdays - 1) % 7, selected_day_indices)
    return (in_day & (tods >= start_h)) | (prev_day & (tods <= end_h))


def calculate_ev_drive_profile(
    annual_drive_kwh: float,
    ev_plugged: np.ndarray,
    time_grid: TimeGrid,
) -> np.ndarray:
    """
    Verteilt den jährlichen EV-Fahrstrombedarf (kWh ab Akku) auf die Zeitpunkte,
    an denen das Fahrzeug nicht angesteckt ist (unterwegs).
    Sonderfall 24/7 angesteckt: gleichmäßige Verteilung über alle 8760 Stunden,
    damit kein Fahrverbrauch verloren geht (Näherung: anteiliger Fahrabzug und
    Laden/V2H können in derselben Stunde auftreten).
    """
    annual = require_finite_non_negative(annual_drive_kwh, "annual_drive_kwh")
    if annual == 0.0:
        return np.zeros(HOURS_PER_YEAR, dtype=float)
    if len(time_grid.hours) != HOURS_PER_YEAR:
        raise ValueError(f"TimeGrid muss {HOURS_PER_YEAR} Stunden enthalten.")
    plugged = require_bool_hourly_array(ev_plugged, HOURS_PER_YEAR, "ev_plugged")

    away_mask = ~plugged
    away_count = int(away_mask.sum())
    if away_count > 0:
        return away_mask.astype(float) * (annual / away_count)
    # 24/7 angesteckt: gleichmäßig über das Jahr abziehen
    return np.full(HOURS_PER_YEAR, annual / HOURS_PER_YEAR, dtype=float)


def calculate_ev_profile(
    verbrauch_ev: float,
    ev_days: List[str],
    ev_start: int,
    ev_end: int,
    time_grid: TimeGrid,
    ev_plugged: np.ndarray | None = None,
) -> np.ndarray:
    """
    Berechnet das EV-Ladeprofil mit Übermitternacht-Logik.
    """
    consumption = require_finite_non_negative(verbrauch_ev, "verbrauch_ev")
    if consumption == 0.0:
        return np.zeros(HOURS_PER_YEAR)

    plugged = (
        ev_plugged
        if ev_plugged is not None
        else calculate_ev_plugged_mask(ev_days, ev_start, ev_end, time_grid)
    )
    raw_sum = float(plugged.sum())
    if raw_sum <= 0.0:
        raise ValueError("EV-Verbrauch > 0, aber keine Lade-/Anstecktage ausgewählt.")
    return plugged.astype(float) * (consumption / raw_sum)


def calculate_ac_profile(
    verbrauch_klima: float,
    monat_anwesenheit: Dict[str, int],
    time_grid: TimeGrid,
) -> np.ndarray:
    """
    Berechnet das Klimatisierungs-/Zuheizungsprofil basierend auf Monatsanwesenheit.
    """
    consumption = require_finite_non_negative(verbrauch_klima, "verbrauch_klima")
    if consumption == 0.0:
        return np.zeros(HOURS_PER_YEAR)

    for m_name, val in monat_anwesenheit.items():
        pct = require_finite_non_negative(val, f"monat_anwesenheit[{m_name!r}]")
        if pct > 100.0:
            raise ValueError(
                f"monat_anwesenheit[{m_name!r}] muss in [0, 100] liegen (erhalten: {val})."
            )

    load_raw = np.zeros(HOURS_PER_YEAR)
    # Tage pro Monat und Starttage konsistent aus dem TimeGrid bestimmen
    day_months = time_grid.day_to_month
    month_starts = {m: int(np.argmax(day_months == m)) for m in range(12) if np.any(day_months == m)}
    month_counts = {m: int(np.sum(day_months == m)) for m in range(12)}

    for h_idx in range(HOURS_PER_YEAR):
        d_idx = int(time_grid.days[h_idx])
        tod = h_idx % 24
        m_idx = int(day_months[d_idx])
        m_name = MONTH_NAMES[m_idx]
        presence_pct = float(monat_anwesenheit.get(m_name, 0))

        day_in_month = d_idx - month_starts[m_idx]
        max_days = month_counts[m_idx]
        active_days_count = int(np.round((presence_pct / 100.0) * max_days))

        if day_in_month < active_days_count:
            if 5 <= m_idx <= 8:  # Sommer: Juni bis September (Index 5..8)
                if 12 <= tod <= 18:
                    load_raw[h_idx] = 1.0
            else:  # Zuheizung Übergang / Winter
                if 6 <= tod <= 22:
                    load_raw[h_idx] = 1.0

    raw_sum = load_raw.sum()
    return load_raw * (consumption / raw_sum) if raw_sum > 0 else np.zeros(HOURS_PER_YEAR)


def calculate_pv_yield(
    pv_kwp: float,
    time_grid: TimeGrid,
    pv_provider: PVYieldProvider | None = None,
) -> np.ndarray:
    """
    Berechnet den photovoltaischen Ertrag über 8760 Stunden mithilfe
    des übergebenen PVYieldProviders (Standard: SyntheticPVYieldProvider).
    """
    provider = pv_provider if pv_provider is not None else SyntheticPVYieldProvider()
    return provider.get_hourly_yield(pv_kwp, time_grid)


def generate_all_profiles(
    verbrauch_haushalt: float,
    verbrauch_ev: float,
    ev_days: List[str],
    ev_start: int,
    ev_end: int,
    verbrauch_klima: float,
    monat_anwesenheit: Dict[str, int],
    pv_kwp: float,
    time_grid: TimeGrid | None = None,
    pv_provider: PVYieldProvider | None = None,
) -> LoadProfiles:
    """
    Kombiniert alle Teillastprofile und die PV-Erzeugung.
    """
    if time_grid is None:
        time_grid = create_time_grid()

    load_base = calculate_h0_profile(verbrauch_haushalt, time_grid)
    ev_plugged = calculate_ev_plugged_mask(ev_days, ev_start, ev_end, time_grid)
    load_ev = calculate_ev_profile(
        verbrauch_ev, ev_days, ev_start, ev_end, time_grid, ev_plugged=ev_plugged
    )
    ev_drive_kwh = calculate_ev_drive_profile(verbrauch_ev, ev_plugged, time_grid)
    load_ac = calculate_ac_profile(verbrauch_klima, monat_anwesenheit, time_grid)
    total_load = load_base + load_ev + load_ac
    pv_yield = calculate_pv_yield(pv_kwp, time_grid, pv_provider=pv_provider)

    return LoadProfiles(
        load_base=load_base,
        load_ev=load_ev,
        load_ac=load_ac,
        total_load=total_load,
        pv_yield=pv_yield,
        time_grid=time_grid,
        ev_plugged=ev_plugged,
        ev_drive_kwh=ev_drive_kwh,
    )
