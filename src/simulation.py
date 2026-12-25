"""
Simulationslogik für Hausspeicher, KIA EV6 (inkl. V2H), Heizstab, Netzflüsse
und Wirtschaftlichkeit über 8760 Stunden.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math

import numpy as np
import pandas as pd

from src.constants import (
    DEFAULT_BAT_C_RATE,
    DEFAULT_BAT_ROUNDTRIP_EFFICIENCY,
    DEFAULT_EV_BATTERY_KWH,
    DEFAULT_EV_CHARGE_KW,
    DEFAULT_EV_MAX_SOC_PCT,
    DEFAULT_EV_MIN_SOC_PCT,
    DEFAULT_EV_ROUNDTRIP_EFFICIENCY,
    DEFAULT_EV_V2H_DISCHARGE_KW,
    DEFAULT_HEIZSTAB_MAX_KWH_DAY_SOMMER,
    DEFAULT_HEIZSTAB_MAX_KWH_DAY_WINTER,
    HOURS_PER_YEAR,
)
from src.economics import (
    EconomicsConfig,
    calculate_dynamic_amortization,
    calculate_investment,
    calculate_npv,
)
from src.profiles import LoadProfiles
from src.validation import (
    require_bool_hourly_array,
    require_finite_non_negative,
    require_hourly_array,
)

__all__ = [
    "BatteryConfig",
    "EVConfig",
    "SimulationConfig",
    "SimulationKPIs",
    "SimulationResult",
    "calculate_dynamic_amortization",
    "run_simulation",
]


def _validate_efficiency(value: float, name: str) -> float:
    eff = require_finite_non_negative(value, name)
    if eff <= 0.0 or eff > 1.0:
        raise ValueError(f"{name} muss in (0, 1] liegen (erhalten: {value}).")
    return eff


@dataclass(frozen=True)
class BatteryConfig:
    """Physikalische Parameter des stationären Hausspeichers."""

    capacity_kwh: float = 0.0
    max_power_kw: float | None = None
    roundtrip_efficiency: float = DEFAULT_BAT_ROUNDTRIP_EFFICIENCY

    def __post_init__(self) -> None:
        require_finite_non_negative(self.capacity_kwh, "capacity_kwh")
        if self.max_power_kw is not None:
            require_finite_non_negative(self.max_power_kw, "max_power_kw")
        _validate_efficiency(self.roundtrip_efficiency, "roundtrip_efficiency")

    @property
    def effective_max_power_kw(self) -> float:
        if self.max_power_kw is not None:
            return float(self.max_power_kw)
        return float(self.capacity_kwh) * DEFAULT_BAT_C_RATE


@dataclass(frozen=True)
class EVConfig:
    """Physikalische Parameter des Elektrofahrzeugs (z. B. KIA EV6) inkl. optionalem V2H."""

    battery_kwh: float = DEFAULT_EV_BATTERY_KWH
    v2h_enabled: bool = False
    min_soc_pct: float = DEFAULT_EV_MIN_SOC_PCT
    max_soc_pct: float = DEFAULT_EV_MAX_SOC_PCT
    max_charge_kw: float = DEFAULT_EV_CHARGE_KW
    max_v2h_discharge_kw: float = DEFAULT_EV_V2H_DISCHARGE_KW
    roundtrip_efficiency: float = DEFAULT_EV_ROUNDTRIP_EFFICIENCY

    def __post_init__(self) -> None:
        if not isinstance(self.v2h_enabled, bool):
            raise ValueError(f"v2h_enabled muss ein bool sein (erhalten: {self.v2h_enabled!r}).")
        require_finite_non_negative(self.battery_kwh, "battery_kwh")
        min_s = require_finite_non_negative(self.min_soc_pct, "min_soc_pct")
        max_s = require_finite_non_negative(self.max_soc_pct, "max_soc_pct")
        if max_s > 100.0 or min_s > max_s:
            raise ValueError(
                f"Es muss 0 <= min_soc_pct <= max_soc_pct <= 100 gelten "
                f"(erhalten: min={min_s}, max={max_s})."
            )
        require_finite_non_negative(self.max_charge_kw, "max_charge_kw")
        require_finite_non_negative(self.max_v2h_discharge_kw, "max_v2h_discharge_kw")
        _validate_efficiency(self.roundtrip_efficiency, "roundtrip_efficiency")


@dataclass(frozen=True)
class SimulationConfig:
    """Konfigurationsparameter der Energiesystem-Simulation."""

    pv_kwp: float = 15.0
    bat_kwh: float = 0.0
    heizstab_kw: float = 3.0
    heizstab_max_kwh_day_sommer: float = DEFAULT_HEIZSTAB_MAX_KWH_DAY_SOMMER
    heizstab_max_kwh_day_winter: float = DEFAULT_HEIZSTAB_MAX_KWH_DAY_WINTER
    battery: BatteryConfig | None = None
    ev: EVConfig = field(default_factory=EVConfig)
    economics: EconomicsConfig = field(default_factory=EconomicsConfig)

    def __post_init__(self) -> None:
        require_finite_non_negative(self.pv_kwp, "pv_kwp")
        bat_k = require_finite_non_negative(self.bat_kwh, "bat_kwh")
        require_finite_non_negative(self.heizstab_kw, "heizstab_kw")
        require_finite_non_negative(
            self.heizstab_max_kwh_day_sommer, "heizstab_max_kwh_day_sommer"
        )
        require_finite_non_negative(
            self.heizstab_max_kwh_day_winter, "heizstab_max_kwh_day_winter"
        )
        if (
            self.battery is not None
            and bat_k != 0.0
            and abs(bat_k - self.battery.capacity_kwh) > 1e-9
        ):
            raise ValueError(
                f"Widerspruch zwischen bat_kwh={bat_k} und "
                f"battery.capacity_kwh={self.battery.capacity_kwh}."
            )

    @property
    def effective_battery(self) -> BatteryConfig:
        if self.battery is not None:
            return self.battery
        return BatteryConfig(capacity_kwh=self.bat_kwh)


@dataclass
class SimulationKPIs:
    """Zusammenfassung aller Schlüsselkennzahlen (KPIs)."""

    sum_erzeugung: float
    sum_verbrauch: float
    sum_netzbezug: float
    sum_netzeinspeisung: float
    sum_direktverbrauch: float
    sum_bat_ladung: float
    sum_bat_entladung: float
    sum_v2h_entladung: float
    sum_ev_pv_ladung: float
    sum_ev_netz_ladung: float
    ev_soc_end_kwh: float
    ev_soc_delta_kwh: float
    ev_unmet_drive_kwh: float
    sum_heizstab: float
    sum_eigenverbrauch: float
    investition_eur: float
    ersparnis_eur: float
    ersparnis_heizstab_eur: float
    einspeiseverguetung_eur: float
    gesamt_ersparnis_eur: float
    amortisation_jahre: float | None
    amortisation_statisch_jahre: float | None
    npv_eur: float
    betrachtungszeitraum_jahre: int
    autarkiegrad_pct: float
    eigenverbrauchsquote_pct: float


@dataclass
class SimulationResult:
    """Vollständiges Simulationsergebnis inklusive Zeitreihen und Kennzahlen."""

    df: pd.DataFrame | None
    kpis: SimulationKPIs


def run_simulation(
    config: SimulationConfig,
    profiles: LoadProfiles,
    include_df: bool = True,
) -> SimulationResult:
    """
    Führt die physikalische 8760h-Bilanz- und Zustandssimulation durch.

    Hinweis zu Modellannahmen:
      - Prioritäten PV-Überschuss: EV-Reserve → Hausspeicher → EV-Max-SoC →
        Heizstab (mit Tagesgrenze) → Netzeinspeisung.
      - Prioritäten Haus-Defizit: Hausspeicher → KIA V2H (falls aktiv, angesteckt
        und SoC > Reserve) → Netzbezug.
      - Mobilitätssicherung: Fällt EV-SoC bei angestecktem Fahrzeug unter die
        Reserve, wird bis zur Reserve aus dem Netz nachgeladen. (Eine Entladung
        des Hausspeichers ins Haus ist in derselben Stunde regelungstechnisch zulässig.)
      - Bilanzebene Eigenverbrauchsquote (einheitlich AC-Einspeiseebene analog HTW/PV*SOL):
        (Direktverbrauch + Hausspeicher-Ladung_PV + EV-Ladung_PV + Heizstab) / PV-Erzeugung.
      - Jahresend-SoC des EV wird symmetrisch über ev_soc_delta_kwh = ev_soc_end - reserve
        in sum_verbrauch berücksichtigt.
    """
    pv_arr = require_hourly_array(profiles.pv_yield, HOURS_PER_YEAR, "profiles.pv_yield")
    base_arr = require_hourly_array(profiles.load_base, HOURS_PER_YEAR, "profiles.load_base")
    ac_arr = require_hourly_array(profiles.load_ac, HOURS_PER_YEAR, "profiles.load_ac")
    drive_arr = require_hourly_array(profiles.ev_drive_kwh, HOURS_PER_YEAR, "profiles.ev_drive_kwh")
    plugged_arr = require_bool_hourly_array(profiles.ev_plugged, HOURS_PER_YEAR, "profiles.ev_plugged")

    bat_cfg = config.effective_battery
    bat_cap = float(bat_cfg.capacity_kwh)
    bat_max_kw = float(bat_cfg.effective_max_power_kw)
    eta_bat = math.sqrt(bat_cfg.roundtrip_efficiency)

    ev_cfg = config.ev
    ev_cap = float(ev_cfg.battery_kwh)
    ev_active = ev_cap > 0.0
    ev_reserve_kwh = ev_cap * (ev_cfg.min_soc_pct / 100.0)
    ev_max_kwh = ev_cap * (ev_cfg.max_soc_pct / 100.0)
    ev_charge_max_kw = float(ev_cfg.max_charge_kw)
    ev_v2h_max_kw = float(ev_cfg.max_v2h_discharge_kw)
    eta_ev = math.sqrt(ev_cfg.roundtrip_efficiency)

    use_static_ev_load = not ev_active
    static_ev_arr = (
        require_hourly_array(profiles.load_ev, HOURS_PER_YEAR, "profiles.load_ev")
        if use_static_ev_load
        else None
    )

    house_demand_arr = (base_arr + ac_arr + static_ev_arr) if static_ev_arr is not None else (base_arr + ac_arr)

    # Python-Listen für hohe Schleifen-Performance (Grid Search in Stufe 3)
    pv_list = pv_arr.tolist()
    house_list = house_demand_arr.tolist()
    drive_list = drive_arr.tolist()
    plugged_list = plugged_arr.tolist()
    days_list = profiles.time_grid.days.tolist()
    day_to_month_list = profiles.time_grid.day_to_month.tolist()

    hz_max_kw = float(config.heizstab_kw)
    hz_cap_summer = float(config.heizstab_max_kwh_day_sommer)
    hz_cap_winter = float(config.heizstab_max_kwh_day_winter)

    if include_df:
        grid_import = np.zeros(HOURS_PER_YEAR, dtype=float)
        grid_export = np.zeros(HOURS_PER_YEAR, dtype=float)
        heizstab_use = np.zeros(HOURS_PER_YEAR, dtype=float)
        direct_use = np.zeros(HOURS_PER_YEAR, dtype=float)
        bat_in_arr = np.zeros(HOURS_PER_YEAR, dtype=float)
        bat_out_arr = np.zeros(HOURS_PER_YEAR, dtype=float)
        bat_soc_arr = np.zeros(HOURS_PER_YEAR, dtype=float)
        ev_pv_in_arr = np.zeros(HOURS_PER_YEAR, dtype=float)
        ev_grid_in_arr = np.zeros(HOURS_PER_YEAR, dtype=float)
        v2h_out_arr = np.zeros(HOURS_PER_YEAR, dtype=float)
        ev_soc_arr = np.zeros(HOURS_PER_YEAR, dtype=float)

    sum_netzbezug = 0.0
    sum_netzeinspeisung = 0.0
    sum_direktverbrauch = 0.0
    sum_bat_ladung = 0.0
    sum_bat_entladung = 0.0
    sum_v2h_entladung = 0.0
    sum_ev_pv_ladung = 0.0
    sum_ev_netz_ladung = 0.0
    sum_heizstab = 0.0

    bat_soc = 0.0
    ev_soc = ev_reserve_kwh if ev_active else 0.0
    total_ev_unmet = 0.0
    prev_day = -1
    hz_day_used = 0.0
    hz_day_cap = hz_cap_winter
    ev_v2h_enabled = ev_cfg.v2h_enabled

    for i in range(HOURS_PER_YEAR):
        d_idx = days_list[i]
        if d_idx != prev_day:
            prev_day = d_idx
            hz_day_used = 0.0
            m_idx = day_to_month_list[d_idx]
            hz_day_cap = hz_cap_summer if 5 <= m_idx <= 8 else hz_cap_winter

        # 1. Fahrverbrauch vom EV-Akku abziehen
        if ev_active:
            drive = drive_list[i]
            if drive > 0.0:
                if ev_soc < drive:
                    total_ev_unmet += drive - ev_soc
                    ev_soc = 0.0
                else:
                    ev_soc -= drive

        # 2. Haus-Direktverbrauch
        pv = pv_list[i]
        house_demand = house_list[i]
        direct_house = pv if pv < house_demand else house_demand
        pv_excess = pv - direct_house
        house_deficit = house_demand - direct_house

        plugged = ev_active and plugged_list[i]
        ev_charge_cap_rem = ev_charge_max_kw if plugged else 0.0

        ev_pv_in_total = 0.0
        ev_grid_in = 0.0
        bat_in = 0.0
        bat_out = 0.0
        v2h_out = 0.0
        hz = 0.0
        exported = 0.0
        house_grid_import = 0.0

        # 3. PV-Überschuss verteilen
        if pv_excess > 0.0:
            # P1: EV bis Mobilitätsreserve
            if plugged and ev_soc < ev_reserve_kwh and ev_charge_cap_rem > 0.0:
                need_ac = (ev_reserve_kwh - ev_soc) / eta_ev
                if need_ac <= pv_excess and need_ac <= ev_charge_cap_rem:
                    ch1 = need_ac
                    ev_soc = ev_reserve_kwh
                else:
                    ch1 = pv_excess if pv_excess < ev_charge_cap_rem else ev_charge_cap_rem
                    ev_soc += ch1 * eta_ev
                pv_excess -= ch1
                ev_charge_cap_rem -= ch1
                ev_pv_in_total += ch1

            # P2: Hausspeicher laden
            if pv_excess > 0.0 and bat_cap > 0.0 and bat_soc < bat_cap:
                need_ac = (bat_cap - bat_soc) / eta_bat
                if need_ac <= pv_excess and need_ac <= bat_max_kw:
                    bat_in = need_ac
                    bat_soc = bat_cap
                else:
                    bat_in = pv_excess if pv_excess < bat_max_kw else bat_max_kw
                    bat_soc += bat_in * eta_bat
                pv_excess -= bat_in

            # P3: EV-Überschussladen bis Max-SoC
            if pv_excess > 0.0 and plugged and ev_soc < ev_max_kwh and ev_charge_cap_rem > 0.0:
                need_ac = (ev_max_kwh - ev_soc) / eta_ev
                if need_ac <= pv_excess and need_ac <= ev_charge_cap_rem:
                    ch2 = need_ac
                    ev_soc = ev_max_kwh
                else:
                    ch2 = pv_excess if pv_excess < ev_charge_cap_rem else ev_charge_cap_rem
                    ev_soc += ch2 * eta_ev
                pv_excess -= ch2
                ev_charge_cap_rem -= ch2
                ev_pv_in_total += ch2

            # P4: Heizstab bis Tagesgrenze
            if pv_excess > 0.0 and hz_max_kw > 0.0:
                hz_rem = hz_day_cap - hz_day_used
                if hz_rem > 0.0:
                    hz = pv_excess if pv_excess < hz_max_kw else hz_max_kw
                    if hz_rem < hz:
                        hz = hz_rem
                    hz_day_used += hz
                    pv_excess -= hz

            # P5: Netzeinspeisung
            exported = pv_excess

        # 4. Haus-Defizit decken
        if house_deficit > 0.0:
            # P1: Hausspeicher entladen
            if bat_cap > 0.0 and bat_soc > 0.0:
                avail_ac = bat_soc * eta_bat
                if avail_ac <= house_deficit and avail_ac <= bat_max_kw:
                    bat_out = avail_ac
                    bat_soc = 0.0
                else:
                    bat_out = house_deficit if house_deficit < bat_max_kw else bat_max_kw
                    bat_soc -= bat_out / eta_bat
                house_deficit -= bat_out

            # P2: KIA V2H-Entladung (nur wenn nicht gleichzeitig PV geladen wird)
            if (
                house_deficit > 0.0
                and ev_v2h_enabled
                and plugged
                and ev_soc > ev_reserve_kwh
                and ev_pv_in_total == 0.0
            ):
                avail_ac = (ev_soc - ev_reserve_kwh) * eta_ev
                if avail_ac <= house_deficit and avail_ac <= ev_v2h_max_kw:
                    v2h_out = avail_ac
                    ev_soc = ev_reserve_kwh
                else:
                    v2h_out = house_deficit if house_deficit < ev_v2h_max_kw else ev_v2h_max_kw
                    ev_soc -= v2h_out / eta_ev
                house_deficit -= v2h_out

            # P3: Haus-Netzbezug
            house_grid_import = house_deficit

        # 5. Mobilitätssicherung: EV aus Netz bis Reserve nachladen
        if plugged and ev_soc < ev_reserve_kwh and ev_charge_cap_rem > 0.0 and v2h_out == 0.0:
            need_ac = (ev_reserve_kwh - ev_soc) / eta_ev
            if need_ac <= ev_charge_cap_rem:
                ev_grid_in = need_ac
                ev_soc = ev_reserve_kwh
            else:
                ev_grid_in = ev_charge_cap_rem
                ev_soc += ev_grid_in * eta_ev

        if bat_soc < 0.0:
            bat_soc = 0.0
        if ev_soc < 0.0:
            ev_soc = 0.0

        imported = house_grid_import + ev_grid_in

        sum_direktverbrauch += direct_house
        sum_bat_ladung += bat_in
        sum_bat_entladung += bat_out
        sum_ev_pv_ladung += ev_pv_in_total
        sum_ev_netz_ladung += ev_grid_in
        sum_v2h_entladung += v2h_out
        sum_heizstab += hz
        sum_netzbezug += imported
        sum_netzeinspeisung += exported

        if include_df:
            direct_use[i] = direct_house
            bat_in_arr[i] = bat_in
            bat_out_arr[i] = bat_out
            bat_soc_arr[i] = bat_soc
            ev_pv_in_arr[i] = ev_pv_in_total
            ev_grid_in_arr[i] = ev_grid_in
            v2h_out_arr[i] = v2h_out
            ev_soc_arr[i] = ev_soc
            heizstab_use[i] = hz
            grid_import[i] = imported
            grid_export[i] = exported

    sum_erzeugung = float(pv_arr.sum())
    if ev_active:
        actual_ev_driven_kwh = float(drive_arr.sum()) - total_ev_unmet
        ev_soc_delta_kwh = ev_soc - ev_reserve_kwh
        sum_verbrauch_ev_ac = max(0.0, actual_ev_driven_kwh + ev_soc_delta_kwh) / eta_ev
        sum_verbrauch = float((base_arr + ac_arr).sum()) + sum_verbrauch_ev_ac
    else:
        ev_soc_delta_kwh = 0.0
        sum_verbrauch = float(house_demand_arr.sum())

    sum_eigenverbrauch = max(0.0, sum_verbrauch - sum_netzbezug)

    econ = config.economics
    investition_eur = calculate_investment(
        pv_kwp=config.pv_kwp,
        bat_kwh=bat_cap,
        heizstab_kw=hz_max_kw,
        v2h_enabled=ev_cfg.v2h_enabled and ev_active,
        econ=econ,
    )
    ersparnis_eur = sum_eigenverbrauch * econ.strompreis_eur_kwh
    ersparnis_heizstab_eur = sum_heizstab * econ.heizstab_bonus_eur_kwh
    einspeiseverguetung_eur = sum_netzeinspeisung * econ.einspeiseverguetung_eur_kwh
    gesamt_ersparnis_eur = ersparnis_eur + ersparnis_heizstab_eur + einspeiseverguetung_eur

    amortisation_statisch = calculate_dynamic_amortization(
        investition=investition_eur,
        annual_savings=gesamt_ersparnis_eur,
        interest_rate_pct=0.0,
    )
    amortisation = calculate_dynamic_amortization(
        investition=investition_eur,
        annual_savings=gesamt_ersparnis_eur,
        interest_rate_pct=econ.zinssatz_pct,
    )
    npv_eur = calculate_npv(
        investition=investition_eur,
        annual_savings=gesamt_ersparnis_eur,
        interest_rate_pct=econ.zinssatz_pct,
        years=econ.betrachtungszeitraum_jahre,
    )

    autarkiegrad_pct = (
        (sum_eigenverbrauch / sum_verbrauch) * 100.0 if sum_verbrauch > 0.0 else 0.0
    )
    # Einheitliche AC-Einspeiseebene für beide Speicher (analog HTW Berlin / PV*SOL)
    pv_self_used = sum_direktverbrauch + sum_bat_ladung + sum_ev_pv_ladung + sum_heizstab
    eigenverbrauchsquote_pct = (
        min(100.0, (pv_self_used / sum_erzeugung) * 100.0) if sum_erzeugung > 0.0 else 0.0
    )

    kpis = SimulationKPIs(
        sum_erzeugung=sum_erzeugung,
        sum_verbrauch=sum_verbrauch,
        sum_netzbezug=sum_netzbezug,
        sum_netzeinspeisung=sum_netzeinspeisung,
        sum_direktverbrauch=sum_direktverbrauch,
        sum_bat_ladung=sum_bat_ladung,
        sum_bat_entladung=sum_bat_entladung,
        sum_v2h_entladung=sum_v2h_entladung,
        sum_ev_pv_ladung=sum_ev_pv_ladung,
        sum_ev_netz_ladung=sum_ev_netz_ladung,
        ev_soc_end_kwh=ev_soc,
        ev_soc_delta_kwh=ev_soc_delta_kwh,
        ev_unmet_drive_kwh=total_ev_unmet,
        sum_heizstab=sum_heizstab,
        sum_eigenverbrauch=sum_eigenverbrauch,
        investition_eur=investition_eur,
        ersparnis_eur=ersparnis_eur,
        ersparnis_heizstab_eur=ersparnis_heizstab_eur,
        einspeiseverguetung_eur=einspeiseverguetung_eur,
        gesamt_ersparnis_eur=gesamt_ersparnis_eur,
        amortisation_jahre=amortisation,
        amortisation_statisch_jahre=amortisation_statisch,
        npv_eur=npv_eur,
        betrachtungszeitraum_jahre=econ.betrachtungszeitraum_jahre,
        autarkiegrad_pct=autarkiegrad_pct,
        eigenverbrauchsquote_pct=eigenverbrauchsquote_pct,
    )

    if not include_df:
        return SimulationResult(df=None, kpis=kpis)

    ev_ac_load = (ev_pv_in_arr + ev_grid_in_arr) if ev_active else static_ev_arr.copy()
    total_ac_load = base_arr + ac_arr + ev_ac_load

    df = pd.DataFrame({
        'Stunde': profiles.time_grid.hours.copy(),
        'Tag': profiles.time_grid.days.copy(),
        'Zeitstempel': profiles.time_grid.date_range.copy(),
        'PV_Erzeugung': pv_arr.copy(),
        'Verbrauch_Haushalt': base_arr.copy(),
        'Verbrauch_EV': ev_ac_load,
        'Verbrauch_Klima': ac_arr.copy(),
        'Verbrauch_Gesamt': total_ac_load,
        'Direktverbrauch': direct_use,
        'Batterie_Ladung': bat_in_arr,
        'Batterie_Entladung': bat_out_arr,
        'EV_PV_Ladung': ev_pv_in_arr,
        'EV_Netzladung': ev_grid_in_arr,
        'V2H_Entladung': v2h_out_arr,
        'Netzbezug': grid_import,
        'Netzeinspeisung': grid_export,
        'Heizstab': heizstab_use,
        'Batterie_SoC': bat_soc_arr,
        'EV_SoC': ev_soc_arr,
    })

    return SimulationResult(df=df, kpis=kpis)
