"""
Parametrisches Kosten- und Wirtschaftlichkeitsmodell (Investition, Amortisation, NPV).
"""

from __future__ import annotations

from dataclasses import dataclass
import math

from src.constants import (
    DEFAULT_ANALYSIS_YEARS,
    DEFAULT_BATTERY_COST_PER_KWH_EUR,
    DEFAULT_FEED_IN_TARIFF_EUR_KWH,
    DEFAULT_HEIZSTAB_COST_EUR,
    DEFAULT_PV_BASE_COST_EUR,
    DEFAULT_PV_COST_PER_KWP_EUR,
    DEFAULT_V2H_WALLBOX_COST_EUR,
)


from src.validation import require_finite, require_finite_non_negative, require_int_in_range


@dataclass(frozen=True)
class EconomicsConfig:
    """Konfigurationsparameter für Investitionskosten und Wirtschaftlichkeitsanalyse."""

    auto_cost_model: bool = True
    manual_investment_eur: float = 14500.0
    pv_base_cost_eur: float = DEFAULT_PV_BASE_COST_EUR
    pv_cost_per_kwp_eur: float = DEFAULT_PV_COST_PER_KWP_EUR
    battery_cost_per_kwh_eur: float = DEFAULT_BATTERY_COST_PER_KWH_EUR
    heizstab_cost_eur: float = DEFAULT_HEIZSTAB_COST_EUR
    v2h_wallbox_cost_eur: float = DEFAULT_V2H_WALLBOX_COST_EUR
    strompreis_eur_kwh: float = 0.35
    einspeiseverguetung_eur_kwh: float = DEFAULT_FEED_IN_TARIFF_EUR_KWH
    heizstab_bonus_eur_kwh: float = 0.10
    zinssatz_pct: float = 3.0
    betrachtungszeitraum_jahre: int = DEFAULT_ANALYSIS_YEARS

    def __post_init__(self) -> None:
        require_finite_non_negative(self.manual_investment_eur, "manual_investment_eur")
        require_finite_non_negative(self.pv_base_cost_eur, "pv_base_cost_eur")
        require_finite_non_negative(self.pv_cost_per_kwp_eur, "pv_cost_per_kwp_eur")
        require_finite_non_negative(self.battery_cost_per_kwh_eur, "battery_cost_per_kwh_eur")
        require_finite_non_negative(self.heizstab_cost_eur, "heizstab_cost_eur")
        require_finite_non_negative(self.v2h_wallbox_cost_eur, "v2h_wallbox_cost_eur")
        require_finite_non_negative(self.strompreis_eur_kwh, "strompreis_eur_kwh")
        require_finite_non_negative(
            self.einspeiseverguetung_eur_kwh, "einspeiseverguetung_eur_kwh"
        )
        require_finite_non_negative(self.heizstab_bonus_eur_kwh, "heizstab_bonus_eur_kwh")
        require_finite_non_negative(self.zinssatz_pct, "zinssatz_pct")
        require_int_in_range(self.betrachtungszeitraum_jahre, "betrachtungszeitraum_jahre", 1)


def calculate_investment(
    pv_kwp: float,
    bat_kwh: float,
    heizstab_kw: float,
    v2h_enabled: bool,
    econ: EconomicsConfig,
) -> float:
    """
    Berechnet die Gesamtinvestitionskosten (€) entweder aus dem Komponenten-Kostenmodell
    oder als manueller Festpreis.
    """
    kwp = require_finite_non_negative(pv_kwp, "pv_kwp")
    bat = require_finite_non_negative(bat_kwh, "bat_kwh")
    hz_kw = require_finite_non_negative(heizstab_kw, "heizstab_kw")

    if not econ.auto_cost_model:
        return float(econ.manual_investment_eur)

    total = 0.0
    if kwp > 0.0:
        total += econ.pv_base_cost_eur
    total += kwp * econ.pv_cost_per_kwp_eur
    total += bat * econ.battery_cost_per_kwh_eur
    if hz_kw > 0.0:
        total += econ.heizstab_cost_eur
    if v2h_enabled:
        total += econ.v2h_wallbox_cost_eur
    return total


def calculate_dynamic_amortization(
    investition: float,
    annual_savings: float,
    interest_rate_pct: float,
) -> float | None:
    """
    Berechnet die dynamische Amortisationszeit in Jahren (bei konstanten Rückflüssen,
    ohne Degradation/Strompreissteigerung/Ersatzinvestitionen).
    Gibt None zurück, wenn sich die Investition nicht amortisiert.
    """
    inv = require_finite_non_negative(investition, "investition")
    sav = require_finite(annual_savings, "annual_savings")
    rate_pct = require_finite_non_negative(interest_rate_pct, "interest_rate_pct")

    if inv == 0.0:
        return 0.0
    if sav <= 0.0:
        return None

    rate = rate_pct / 100.0
    if abs(rate) < 1e-12:
        return inv / sav

    ratio = (inv * rate) / sav
    if ratio >= 1.0:
        return None

    return -math.log1p(-ratio) / math.log1p(rate)


def calculate_npv(
    investition: float,
    annual_savings: float,
    interest_rate_pct: float,
    years: int,
) -> float:
    """
    Berechnet den Kapitalwert (Net Present Value, NPV) in € bei konstanten
    jährlichen Rückflüssen über den Betrachtungszeitraum (ohne Degradation,
    Preissteigerung oder EEG-Deckel).
    """
    inv = require_finite_non_negative(investition, "investition")
    sav = require_finite(annual_savings, "annual_savings")
    rate_pct = require_finite_non_negative(interest_rate_pct, "interest_rate_pct")
    yrs = require_int_in_range(years, "years", 1)

    rate = rate_pct / 100.0
    if abs(rate) < 1e-12:
        return sav * yrs - inv

    annuity_factor = -math.expm1(-yrs * math.log1p(rate)) / rate
    return sav * annuity_factor - inv
