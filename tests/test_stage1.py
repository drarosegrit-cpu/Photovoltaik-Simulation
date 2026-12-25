"""
Unit- und Integrationstests für Stufe 1:
PVGIS-Interface, Kosten-/NPV-Modell, EV-Fahrdaten, Visualisierung & AppTest.
"""

from pathlib import Path
import unittest

import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest

from src.constants import DEFAULT_PRESENCE, HOURS_PER_YEAR
from src.economics import (
    EconomicsConfig,
    calculate_dynamic_amortization,
    calculate_investment,
    calculate_npv,
)
from src.profiles import (
    calculate_ac_profile,
    calculate_ev_annual_kwh,
    calculate_ev_plugged_mask,
    calculate_ev_profile,
    calculate_h0_profile,
    create_time_grid,
    generate_all_profiles,
)
from src.pv_providers import (
    PVGISYieldProvider,
    PVLocationConfig,
    SyntheticPVYieldProvider,
    normalize_pvgis_hourly_series,
)
from src.simulation import SimulationConfig, run_simulation
from src.visualization import (
    create_detail_energy_flow_chart,
    create_monthly_balance_chart,
    generate_time_ticks,
)


class TestPVProviders(unittest.TestCase):
    def setUp(self) -> None:
        self.tg = create_time_grid()

    def test_synthetic_exact_annual_yield(self) -> None:
        provider = SyntheticPVYieldProvider(specific_yield_kwh_per_kwp=850.0)
        y = provider.get_hourly_yield(15.0, self.tg)
        self.assertEqual(y.shape, (HOURS_PER_YEAR,))
        self.assertAlmostEqual(float(y.sum()), 12750.0, places=6)
        self.assertTrue(np.all(y >= 0.0))

    def test_synthetic_zero_and_negative(self) -> None:
        provider = SyntheticPVYieldProvider(850.0)
        self.assertEqual(float(provider.get_hourly_yield(0.0, self.tg).sum()), 0.0)
        with self.assertRaises(ValueError):
            provider.get_hourly_yield(-1.0, self.tg)
        with self.assertRaises(ValueError):
            SyntheticPVYieldProvider(float("nan"))

    def test_pvgis_location_boundaries(self) -> None:
        PVLocationConfig(latitude=-90.0, longitude=-180.0, tilt_deg=0.0, azimuth_deg=-180.0, system_loss_pct=0.0)
        PVLocationConfig(latitude=90.0, longitude=180.0, tilt_deg=90.0, azimuth_deg=180.0, system_loss_pct=99.9)
        with self.assertRaises(ValueError):
            PVLocationConfig(latitude=90.01)
        with self.assertRaises(ValueError):
            PVLocationConfig(longitude=-180.01)
        with self.assertRaises(ValueError):
            PVLocationConfig(tilt_deg=-0.1)
        with self.assertRaises(ValueError):
            PVLocationConfig(system_loss_pct=100.0)

    def test_pvgis_normalize_and_provider(self) -> None:
        watts = np.full(HOURS_PER_YEAR, 100.0)  # 0.1 kWh/h per kWp
        res = normalize_pvgis_hourly_series(watts, pv_kwp=10.0)
        self.assertAlmostEqual(float(res.sum()), 8760.0, places=6)

        provider = PVGISYieldProvider(hourly_watts_per_kwp=watts)
        self.assertAlmostEqual(float(provider.get_hourly_yield(5.0, self.tg).sum()), 4380.0, places=6)

    def test_pvgis_invalid_and_stub(self) -> None:
        stub = PVGISYieldProvider()
        with self.assertRaises(NotImplementedError):
            stub.get_hourly_yield(10.0, self.tg)

        with self.assertRaises(ValueError):
            normalize_pvgis_hourly_series(np.ones(100), 10.0)
        bad_nan = np.zeros(HOURS_PER_YEAR)
        bad_nan[10] = np.nan
        with self.assertRaises(ValueError):
            normalize_pvgis_hourly_series(bad_nan, 10.0)
        bad_neg = np.zeros(HOURS_PER_YEAR)
        bad_neg[5] = -0.01
        with self.assertRaises(ValueError):
            normalize_pvgis_hourly_series(bad_neg, 10.0)


class TestEconomics(unittest.TestCase):
    def test_calculate_investment_auto_and_manual(self) -> None:
        econ = EconomicsConfig(
            auto_cost_model=True,
            pv_base_cost_eur=2500.0,
            pv_cost_per_kwp_eur=1100.0,
            battery_cost_per_kwh_eur=450.0,
            heizstab_cost_eur=800.0,
            v2h_wallbox_cost_eur=4500.0,
        )
        # 10 kWp + 5 kWh + Heizstab, no V2H
        self.assertAlmostEqual(calculate_investment(10.0, 5.0, 3.0, False, econ), 2500 + 11000 + 2250 + 800)
        # With V2H
        self.assertAlmostEqual(calculate_investment(10.0, 0.0, 0.0, True, econ), 2500 + 11000 + 4500)
        # Zero system costs 0
        self.assertAlmostEqual(calculate_investment(0.0, 0.0, 0.0, False, econ), 0.0)
        # Manual override
        econ_manual = EconomicsConfig(auto_cost_model=False, manual_investment_eur=14500.0)
        self.assertAlmostEqual(calculate_investment(50.0, 50.0, 10.0, True, econ_manual), 14500.0)

    def test_npv_and_amortization_consistency(self) -> None:
        # At 0% interest: NPV = savings * years - inv
        self.assertAlmostEqual(calculate_npv(10000.0, 1000.0, 0.0, 20), 10000.0, places=6)
        # At 3% interest: independent closed-form sum of discounted cashflows
        expected_npv = sum(1500.0 / ((1.03) ** t) for t in range(1, 21)) - 14500.0
        self.assertAlmostEqual(calculate_npv(14500.0, 1500.0, 3.0, 20), expected_npv, places=6)

        # Amortisation horizon equals NPV == 0
        t_amort = calculate_dynamic_amortization(14500.0, 1730.4882, 3.0)
        assert t_amort is not None
        annuity = (1.0 - (1.03) ** (-t_amort)) / 0.03
        self.assertAlmostEqual(1730.4882 * annuity - 14500.0, 0.0, places=6)

    def test_economics_negative_validation(self) -> None:
        with self.assertRaises(ValueError):
            EconomicsConfig(betrachtungszeitraum_jahre=0)
        with self.assertRaises(ValueError):
            EconomicsConfig(zinssatz_pct=-1.0)
        with self.assertRaises(ValueError):
            calculate_npv(1000.0, 100.0, 3.0, 0)
        with self.assertRaises(ValueError):
            calculate_dynamic_amortization(-100.0, 100.0, 3.0)
        with self.assertRaises(ValueError):
            calculate_dynamic_amortization(1000.0, float("inf"), 3.0)
        with self.assertRaises(ValueError):
            calculate_dynamic_amortization(True, 100.0, 3.0)  # type: ignore[arg-type]

    def test_tiny_interest_rate_numerical_stability(self) -> None:
        # 1e-14% -> rate = 1e-16, would divide by zero without guard
        t = calculate_dynamic_amortization(10000.0, 1000.0, 1e-14)
        self.assertIsNotNone(t)
        self.assertAlmostEqual(t, 10.0, places=9)
        npv = calculate_npv(10000.0, 1000.0, 1e-14, 20)
        self.assertAlmostEqual(npv, 10000.0, places=6)

    def test_bool_array_rejected_in_pvgis(self) -> None:
        with self.assertRaises(ValueError):
            normalize_pvgis_hourly_series(np.ones(HOURS_PER_YEAR, dtype=bool), 10.0)


class TestProfilesAndCharts(unittest.TestCase):
    def setUp(self) -> None:
        self.tg = create_time_grid()

    def test_ev_annual_kwh_calculation(self) -> None:
        # 800 km/month * 12 * 23.5 / 100 = 2256 kWh/a
        self.assertAlmostEqual(calculate_ev_annual_kwh(800.0, 23.5), 2256.0, places=6)
        self.assertAlmostEqual(calculate_ev_annual_kwh(0.0, 23.5), 0.0, places=6)
        with self.assertRaises(ValueError):
            calculate_ev_annual_kwh(-10.0, 23.5)

    def test_ev_plugged_mask_overnight(self) -> None:
        mask = calculate_ev_plugged_mask(["Samstag", "Sonntag"], 20, 13, self.tg)
        idx = {str(ts): i for i, ts in enumerate(self.tg.date_range)}
        self.assertTrue(bool(mask[idx["2026-01-03 20:00:00"]]))  # Sat evening
        self.assertTrue(bool(mask[idx["2026-01-04 10:00:00"]]))  # Sun morning
        self.assertTrue(bool(mask[idx["2026-01-05 13:00:00"]]))  # Mon 13:00 boundary
        self.assertFalse(bool(mask[idx["2026-01-05 14:00:00"]]))  # Mon 14:00 outside
        self.assertFalse(bool(mask[idx["2026-01-02 20:00:00"]]))  # Fri evening

    def test_charts_have_grid_import_dual_axis_and_12_months(self) -> None:
        profiles = generate_all_profiles(
            5000, 2256, ["Samstag", "Sonntag"], 20, 13, 1000, DEFAULT_PRESENCE, 15.0, self.tg
        )
        res = run_simulation(SimulationConfig(pv_kwp=15.0, bat_kwh=5.0, heizstab_kw=3.0), profiles)
        fig = create_detail_energy_flow_chart(res.df, start_day=150, days_count=7, bat_kwh=5.0)
        trace_names = {t.name for t in fig.data}
        self.assertIn("Netzbezug", trace_names)
        self.assertIn("PV Ertrag", trace_names)
        self.assertIn("Speicher-Entladung", trace_names)
        self.assertIn("Hausspeicher SoC (kWh)", trace_names)
        # Check secondary y-axis exists and detail slice is exactly 168h
        self.assertEqual(len(fig.data[0].x), 168)
        soc_trace = next(t for t in fig.data if t.name == "Hausspeicher SoC (kWh)")
        self.assertEqual(soc_trace.yaxis, "y2")

        fig_m = create_monthly_balance_chart(res.df)
        self.assertEqual(len(fig_m.data[0].x), 12)
        m_names = {t.name for t in fig_m.data}
        self.assertIn("Netzbezug", m_names)
        self.assertIn("Direktverbrauch PV", m_names)

    def test_stage1_apptest(self) -> None:
        app_path = str(Path(__file__).resolve().parent.parent / "pv_simulation.py")
        at = AppTest.from_file(app_path).run()
        self.assertEqual(len(at.exception), 0, [e.value for e in at.exception])
        labels = {m.label for m in at.metric}
        self.assertIn("Kapitalwert (20 J.)", labels)
        self.assertIn("Netzbezug", labels)
        self.assertIn("Amortisation", labels)

    def test_simulation_config_and_energy_balance(self) -> None:
        with self.assertRaises(ValueError):
            SimulationConfig(heizstab_kw=-3.0)
        with self.assertRaises(ValueError):
            SimulationConfig(bat_kwh=float("nan"))

        profiles = generate_all_profiles(
            5000, 2256, ["Samstag", "Sonntag"], 20, 13, 1000, DEFAULT_PRESENCE, 15.0, self.tg
        )
        res = run_simulation(SimulationConfig(pv_kwp=15.0, bat_kwh=5.0, heizstab_kw=3.0), profiles)
        df = res.df
        assert df is not None
        sources = df["PV_Erzeugung"] + df["Netzbezug"] + df["Batterie_Entladung"] + df["V2H_Entladung"]
        sinks = df["Verbrauch_Gesamt"] + df["Batterie_Ladung"] + df["Heizstab"] + df["Netzeinspeisung"]
        self.assertLess(float((sources - sinks).abs().max()), 1e-9)

        # Zero PV baseline
        profiles_zero = generate_all_profiles(
            5000, 2256, ["Samstag", "Sonntag"], 20, 13, 1000, DEFAULT_PRESENCE, 0.0, self.tg
        )
        res_zero = run_simulation(SimulationConfig(pv_kwp=0.0, bat_kwh=0.0, heizstab_kw=0.0), profiles_zero)
        self.assertAlmostEqual(res_zero.kpis.sum_netzbezug, res_zero.kpis.sum_verbrauch, places=6)
        self.assertAlmostEqual(res_zero.kpis.autarkiegrad_pct, 0.0, places=6)
        self.assertAlmostEqual(res_zero.kpis.gesamt_ersparnis_eur, 0.0, places=6)

    def test_profiles_validation_and_leap_year(self) -> None:
        with self.assertRaises(ValueError):
            calculate_ev_profile(1000.0, [], 20, 13, self.tg)
        with self.assertRaises(ValueError):
            calculate_ev_plugged_mask(["Funday"], 20, 13, self.tg)
        with self.assertRaises(ValueError):
            calculate_ev_plugged_mask(["Montag"], True, 13, self.tg)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            calculate_h0_profile(float("nan"), self.tg)
        with self.assertRaises(ValueError):
            calculate_ac_profile(1000.0, {"Januar": 150}, self.tg)

        tg_leap = create_time_grid("2024-01-01 00:00")
        self.assertEqual(int(tg_leap.day_to_month[59]), 1)  # Feb 29, 2024 is still February (index 1)
        self.assertEqual(int(tg_leap.day_to_month[60]), 2)  # Mar 1, 2024 is March (index 2)

    def test_tz_aware_time_ticks_and_format_de(self) -> None:
        ts = pd.date_range("2026-06-01 00:00", periods=48, freq="h", tz="UTC")
        df_tz = pd.DataFrame({"Zeitstempel": ts})
        vals, texts = generate_time_ticks(df_tz)
        self.assertEqual(len(vals), 4)
        self.assertEqual(texts[0], "01.06.")
        self.assertEqual(texts[1], "12:00")

        from pv_simulation import format_de
        self.assertEqual(format_de(-1e-9, 1), "0,0")


if __name__ == "__main__":
    unittest.main()
