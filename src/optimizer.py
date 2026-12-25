"""
Grid-Search-Optimierung über PV-Leistung, Hausspeicher und optionales KIA-EV6-V2H.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

import numpy as np
import pandas as pd

from src.constants import HOURS_PER_YEAR
from src.profiles import LoadProfiles
from src.simulation import BatteryConfig, SimulationConfig, run_simulation
from src.validation import require_finite_non_negative, require_hourly_array

OptimizationGoal = Literal["npv", "amortisation", "min_netzbezug"]
VALID_GOALS: tuple[OptimizationGoal, ...] = ("npv", "amortisation", "min_netzbezug")

RESULT_COLUMNS: tuple[str, ...] = (
    "pv_kwp",
    "bat_kwh",
    "v2h_enabled",
    "investition_eur",
    "npv_eur",
    "amortisation_jahre",
    "sum_netzbezug",
    "autarkiegrad_pct",
    "gesamt_ersparnis_eur",
    "sum_v2h_entladung",
)


@dataclass(frozen=True)
class OptimizationGrid:
    """Suchraum für die Raster-Optimierung."""

    pv_kwp_values: tuple[float, ...] = (5.0, 7.5, 10.0, 12.5, 15.0, 17.5, 20.0, 22.5, 25.0)
    bat_kwh_values: tuple[float, ...] = (0.0, 2.5, 5.0, 7.5, 10.0, 12.5, 15.0, 17.5, 20.0)
    v2h_options: tuple[bool, ...] = (False, True)
    budget_limit_eur: float | None = None

    def __post_init__(self) -> None:
        for v in self.pv_kwp_values:
            require_finite_non_negative(v, "pv_kwp_value")
        for b in self.bat_kwh_values:
            require_finite_non_negative(b, "bat_kwh_value")
        for flag in self.v2h_options:
            if not isinstance(flag, bool):
                raise ValueError(f"v2h_options darf nur bool enthalten (erhalten: {flag!r}).")
        if self.budget_limit_eur is not None:
            require_finite_non_negative(self.budget_limit_eur, "budget_limit_eur")


@dataclass
class OptimizationResult:
    """
    Ergebnis der Grid-Search-Optimierung.

    - `table`: vollständiges Raster (für 2D-Heatmaps), nach `goal` sortiert.
    - `eligible_table`: nur zulässige Varianten (respektiert `budget_limit_eur` und
      schließt `pv_kwp == 0` / nicht-amortisierende Varianten bei `goal == "amortisation"` aus),
      nach `goal` sortiert (für Top-10-Rangliste und Empfehlungen).
    """

    table: pd.DataFrame
    eligible_table: pd.DataFrame
    best_overall: pd.Series | None
    best_without_v2h: pd.Series | None
    best_with_v2h: pd.Series | None


def _validate_goal(goal: OptimizationGoal) -> None:
    if goal not in VALID_GOALS:
        raise ValueError(f"Unbekanntes Optimierungsziel: {goal!r} (erlaubt: {VALID_GOALS}).")


def sort_results_for_goal(df: pd.DataFrame, goal: OptimizationGoal) -> pd.DataFrame:
    """
    Sortiert die Ergebnistabelle absteigend nach Güte gemäß dem Zielkriterium
    mit identischen Tie-Breakern für alle Auswahlen und Ranglisten.
    """
    _validate_goal(goal)
    if df.empty:
        return df.copy()
    if goal == "npv":
        return df.sort_values(
            by=["npv_eur", "investition_eur", "pv_kwp", "bat_kwh"],
            ascending=[False, True, True, True],
        ).reset_index(drop=True)
    if goal == "amortisation":
        return df.sort_values(
            by=["amortisation_jahre", "npv_eur", "investition_eur", "pv_kwp", "bat_kwh"],
            ascending=[True, False, True, True, True],
            na_position="last",
        ).reset_index(drop=True)
    return df.sort_values(
        by=["sum_netzbezug", "npv_eur", "investition_eur", "pv_kwp", "bat_kwh"],
        ascending=[True, False, True, True, True],
    ).reset_index(drop=True)


def evaluate_optimization_grid(
    base_config: SimulationConfig,
    base_profiles: LoadProfiles,
    unit_pv_yield: np.ndarray,
    pv_kwp_values: tuple[float, ...],
    bat_kwh_values: tuple[float, ...],
    v2h_options: tuple[bool, ...] = (False, True),
) -> pd.DataFrame:
    """
    Berechnet alle Rasterpunkte unabhängig von Zielkriterium, Budgetlimit und
    `base_config.ev.v2h_enabled` (optimal für Caching in Streamlit).

    Hinweis: Ist `base_config.ev.battery_kwh <= 0.0`, kann V2H physikalisch nicht
    aktiv sein; `v2h_options` wird daher auf `(False,)` eingeschränkt, sofern `False`
    enthalten ist (sonst wird ein leerer DataFrame zurückgegeben).
    """
    unit_pv = require_hourly_array(unit_pv_yield, HOURS_PER_YEAR, "unit_pv_yield")
    for v in pv_kwp_values:
        require_finite_non_negative(v, "pv_kwp_value")
    for b in bat_kwh_values:
        require_finite_non_negative(b, "bat_kwh_value")
    for flag in v2h_options:
        if not isinstance(flag, bool):
            raise ValueError(f"v2h_options darf nur bool enthalten (erhalten: {flag!r}).")

    pv_vals = tuple(dict.fromkeys(float(v) for v in pv_kwp_values))
    bat_vals = tuple(dict.fromkeys(float(b) for b in bat_kwh_values))
    v2h_vals = tuple(dict.fromkeys(v2h_options))

    if base_config.ev.battery_kwh <= 0.0:
        v2h_vals = (False,) if False in v2h_vals else ()

    if not pv_vals or not bat_vals or not v2h_vals:
        return pd.DataFrame(columns=list(RESULT_COLUMNS))

    base_bat = base_config.effective_battery
    rows: list[dict[str, float | bool | None]] = []

    for pv_kwp in pv_vals:
        scaled_pv = unit_pv * pv_kwp
        profiles_i = LoadProfiles(
            load_base=base_profiles.load_base,
            load_ev=base_profiles.load_ev,
            load_ac=base_profiles.load_ac,
            total_load=base_profiles.total_load,
            pv_yield=scaled_pv,
            time_grid=base_profiles.time_grid,
            ev_plugged=base_profiles.ev_plugged,
            ev_drive_kwh=base_profiles.ev_drive_kwh,
        )

        for bat_kwh in bat_vals:
            bat_cfg = BatteryConfig(
                capacity_kwh=bat_kwh,
                max_power_kw=None,
                roundtrip_efficiency=base_bat.roundtrip_efficiency,
            )
            for v2h_flag in v2h_vals:
                ev_cfg = replace(base_config.ev, v2h_enabled=v2h_flag)
                cfg = SimulationConfig(
                    pv_kwp=pv_kwp,
                    bat_kwh=bat_kwh,
                    heizstab_kw=base_config.heizstab_kw,
                    heizstab_max_kwh_day_sommer=base_config.heizstab_max_kwh_day_sommer,
                    heizstab_max_kwh_day_winter=base_config.heizstab_max_kwh_day_winter,
                    battery=bat_cfg,
                    ev=ev_cfg,
                    economics=base_config.economics,
                )
                kpis = run_simulation(cfg, profiles_i, include_df=False).kpis
                rows.append({
                    "pv_kwp": pv_kwp,
                    "bat_kwh": bat_kwh,
                    "v2h_enabled": v2h_flag,
                    "investition_eur": kpis.investition_eur,
                    "npv_eur": kpis.npv_eur,
                    "amortisation_jahre": kpis.amortisation_jahre,
                    "sum_netzbezug": kpis.sum_netzbezug,
                    "autarkiegrad_pct": kpis.autarkiegrad_pct,
                    "gesamt_ersparnis_eur": kpis.gesamt_ersparnis_eur,
                    "sum_v2h_entladung": kpis.sum_v2h_entladung,
                })

    return pd.DataFrame(rows, columns=list(RESULT_COLUMNS))


def build_optimization_result(
    raw_table: pd.DataFrame,
    goal: OptimizationGoal = "npv",
    budget_limit_eur: float | None = None,
) -> OptimizationResult:
    """
    Filtert und bewertet eine vorberechnete Raster-Tabelle nach Zielkriterium
    und optionalem Budgetlimit (instant, ohne erneute Simulation).
    """
    _validate_goal(goal)
    if budget_limit_eur is not None:
        require_finite_non_negative(budget_limit_eur, "budget_limit_eur")

    if raw_table.empty:
        empty = pd.DataFrame(columns=list(RESULT_COLUMNS))
        return OptimizationResult(
            table=empty,
            eligible_table=empty.copy(),
            best_overall=None,
            best_without_v2h=None,
            best_with_v2h=None,
        )

    table_sorted = sort_results_for_goal(raw_table, goal)
    eligible = table_sorted
    if budget_limit_eur is not None:
        eligible = eligible[eligible["investition_eur"] <= budget_limit_eur + 1e-9]
    if goal == "amortisation":
        eligible = eligible[eligible["amortisation_jahre"].notna() & (eligible["pv_kwp"] > 0.0)]
    eligible_sorted = sort_results_for_goal(eligible, goal)

    best_overall = eligible_sorted.iloc[0] if not eligible_sorted.empty else None
    no_v2h = eligible_sorted[~eligible_sorted["v2h_enabled"]]
    with_v2h = eligible_sorted[eligible_sorted["v2h_enabled"]]
    best_without_v2h = no_v2h.iloc[0] if not no_v2h.empty else None
    best_with_v2h = with_v2h.iloc[0] if not with_v2h.empty else None

    return OptimizationResult(
        table=table_sorted,
        eligible_table=eligible_sorted,
        best_overall=best_overall,
        best_without_v2h=best_without_v2h,
        best_with_v2h=best_with_v2h,
    )


def run_grid_optimization(
    base_config: SimulationConfig,
    base_profiles: LoadProfiles,
    unit_pv_yield: np.ndarray,
    grid: OptimizationGrid,
    goal: OptimizationGoal = "npv",
) -> OptimizationResult:
    """
    Führt eine Raster-Optimierung über PV-Leistung, Hausspeicher und V2H durch.
    Nutzt direkt die bestehende 8760h-Simulation (include_df=False).
    """
    _validate_goal(goal)
    raw_table = evaluate_optimization_grid(
        base_config=base_config,
        base_profiles=base_profiles,
        unit_pv_yield=unit_pv_yield,
        pv_kwp_values=grid.pv_kwp_values,
        bat_kwh_values=grid.bat_kwh_values,
        v2h_options=grid.v2h_options,
    )
    return build_optimization_result(
        raw_table=raw_table,
        goal=goal,
        budget_limit_eur=grid.budget_limit_eur,
    )
