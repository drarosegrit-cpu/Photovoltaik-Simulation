"""
Unit- und Integrationstests für Stufe 2:
Hausspeicher-Physik (Wirkungsgrad, C-Rate), Heizstab-Tagesgrenzen,
KIA EV6 Zustandsmodell inkl. V2H & Mobilitätsreserve, AC- & DC-Energieerhaltung.
"""

import math
from pathlib import Path
import unittest

import numpy as np
from streamlit.testing.v1 import AppTest

from src.constants import DEFAULT_PRESENCE, HOURS_PER_YEAR
from src.profiles import (
    LoadProfiles,
    calculate_ev_drive_profile,
    create_time_grid,
    generate_all_profiles,
)
from src.simulation import (
    BatteryConfig,
    EVConfig,
    SimulationConfig,
    run_simulation,
)
from src.visualization import create_detail_energy_flow_chart, create_monthly_balance_chart


class TestStage2Physics(unittest.TestCase):
    def setUp(self) -> None:
        self.tg = create_time_grid()
        self.profiles_15 = generate_all_profiles(
            5000, 2256, ["Samstag", "Sonntag"], 20, 13, 1000, DEFAULT_PRESENCE, 15.0, self.tg
        )
        self.profiles_0 = generate_all_profiles(
            5000, 2256, ["Samstag", "Sonntag"], 20, 13, 1000, DEFAULT_PRESENCE, 0.0, self.tg
        )

    def _assert_full_conservation(self, df, kpis, cfg: SimulationConfig, profiles: LoadProfiles) -> None:
        # 1. AC-Bus stündlich exakt
        sources = df["PV_Erzeugung"] + df["Netzbezug"] + df["Batterie_Entladung"] + df["V2H_Entladung"]
        sinks = df["Verbrauch_Gesamt"] + df["Batterie_Ladung"] + df["Heizstab"] + df["Netzeinspeisung"]
        max_err = float((sources - sinks).abs().max())
        self.assertLess(max_err, 1e-9, f"AC-Bus Energieerhaltung verletzt: max_err={max_err}")

        # 2. Kein gleichzeitiges Laden & Entladen je Speicher
        self.assertEqual(int(((df["Batterie_Ladung"] > 0) & (df["Batterie_Entladung"] > 0)).sum()), 0)
        self.assertEqual(int(((df["EV_PV_Ladung"] > 0) & (df["V2H_Entladung"] > 0)).sum()), 0)
        self.assertEqual(int(((df["EV_Netzladung"] > 0) & (df["V2H_Entladung"] > 0)).sum()), 0)

        # 3. Hausspeicher DC-Bilanz
        bat_cfg = cfg.effective_battery
        eta_bat = math.sqrt(bat_cfg.roundtrip_efficiency)
        bat_dc_expected = eta_bat * float(df["Batterie_Ladung"].sum()) - float(df["Batterie_Entladung"].sum()) / eta_bat
        bat_dc_actual = float(df["Batterie_SoC"].iloc[-1]) - 0.0
        self.assertAlmostEqual(bat_dc_actual, bat_dc_expected, places=6)

        # 4. EV-Akku DC-Bilanz (sofern aktiv)
        ev_cfg = cfg.ev
        if ev_cfg.battery_kwh > 0:
            eta_ev = math.sqrt(ev_cfg.roundtrip_efficiency)
            ev_reserve = ev_cfg.battery_kwh * ev_cfg.min_soc_pct / 100.0
            actual_drive = float(profiles.ev_drive_kwh.sum()) - kpis.ev_unmet_drive_kwh
            ev_dc_expected = (
                eta_ev * float((df["EV_PV_Ladung"] + df["EV_Netzladung"]).sum())
                - actual_drive
                - float(df["V2H_Entladung"].sum()) / eta_ev
            )
            ev_dc_actual = float(df["EV_SoC"].iloc[-1]) - ev_reserve
            self.assertAlmostEqual(ev_dc_actual, ev_dc_expected, places=6)

    def test_conservation_matrix(self) -> None:
        for bat_kwh in (0.0, 10.0):
            for v2h in (False, True):
                cfg = SimulationConfig(
                    pv_kwp=15.0,
                    bat_kwh=bat_kwh,
                    battery=BatteryConfig(capacity_kwh=bat_kwh, roundtrip_efficiency=0.90),
                    ev=EVConfig(battery_kwh=88.0, v2h_enabled=v2h, min_soc_pct=30.0, max_soc_pct=80.0),
                )
                res = run_simulation(cfg, self.profiles_15)
                assert res.df is not None
                self._assert_full_conservation(res.df, res.kpis, cfg, self.profiles_15)
                self.assertLessEqual(res.kpis.eigenverbrauchsquote_pct, 100.0 + 1e-9)
                self.assertGreaterEqual(res.kpis.eigenverbrauchsquote_pct, 0.0)
                self.assertGreaterEqual(res.kpis.autarkiegrad_pct, 0.0)
                self.assertLessEqual(res.kpis.autarkiegrad_pct, 100.0 + 1e-9)

    def test_zero_pv_baseline_with_and_without_v2h(self) -> None:
        for v2h in (False, True):
            cfg = SimulationConfig(
                pv_kwp=0.0,
                bat_kwh=0.0,
                heizstab_kw=0.0,
                ev=EVConfig(battery_kwh=88.0, v2h_enabled=v2h),
            )
            res = run_simulation(cfg, self.profiles_0)
            self.assertAlmostEqual(res.kpis.sum_netzbezug, res.kpis.sum_verbrauch, places=6)
            self.assertAlmostEqual(res.kpis.autarkiegrad_pct, 0.0, places=6)
            self.assertAlmostEqual(res.kpis.ersparnis_eur, 0.0, places=6)
            self.assertAlmostEqual(res.kpis.sum_v2h_entladung, 0.0, places=6)

    def test_v2h_reduces_grid_import_and_respects_bounds(self) -> None:
        profiles = generate_all_profiles(
            5000,
            2256,
            ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"],
            12,
            8,
            1000,
            DEFAULT_PRESENCE,
            15.0,
            self.tg,
        )
        ev_cfg_off = EVConfig(battery_kwh=88.0, v2h_enabled=False, min_soc_pct=30.0, max_soc_pct=80.0)
        ev_cfg_on = EVConfig(battery_kwh=88.0, v2h_enabled=True, min_soc_pct=30.0, max_soc_pct=80.0)
        res_off = run_simulation(SimulationConfig(pv_kwp=15.0, ev=ev_cfg_off), profiles)
        res_on = run_simulation(SimulationConfig(pv_kwp=15.0, ev=ev_cfg_on), profiles)
        self.assertGreater(res_on.kpis.sum_v2h_entladung, 0.0)
        self.assertLess(res_on.kpis.sum_netzbezug, res_off.kpis.sum_netzbezug)

        assert res_on.df is not None
        df = res_on.df
        reserve_kwh = 88.0 * 0.30
        max_kwh = 88.0 * 0.80
        v2h_hours = df[df["V2H_Entladung"] > 0]
        self.assertTrue(bool((v2h_hours["EV_SoC"] >= reserve_kwh - 1e-9).all()))
        self.assertLessEqual(float(df["EV_SoC"].max()), max_kwh + 1e-9)
        self.assertLessEqual(float((df["EV_PV_Ladung"] + df["EV_Netzladung"]).max()), 11.0 + 1e-9)
        self.assertLessEqual(float(df["V2H_Entladung"].max()), 3.6 + 1e-9)

    def test_symmetric_year_end_ev_soc_and_self_consumption_basis(self) -> None:
        # Kein Hausverbrauch, kein Fahrverbrauch, nur EV-Laden aus PV (ev_soc steigt über Reserve!)
        zero = np.zeros(HOURS_PER_YEAR, dtype=float)
        pv = np.full(HOURS_PER_YEAR, 1.0, dtype=float)
        plugged = np.ones(HOURS_PER_YEAR, dtype=bool)
        profiles = LoadProfiles(
            load_base=zero, load_ev=zero, load_ac=zero, total_load=zero,
            pv_yield=pv, time_grid=self.tg, ev_plugged=plugged, ev_drive_kwh=zero,
        )
        cfg = SimulationConfig(
            pv_kwp=10.0,
            heizstab_kw=0.0,
            ev=EVConfig(battery_kwh=88.0, v2h_enabled=False, min_soc_pct=30.0, max_soc_pct=80.0, roundtrip_efficiency=0.81),
        )
        res = run_simulation(cfg, profiles)
        # Delta = 44 kWh DC -> AC = 44 / 0.9 = 48.888... kWh
        self.assertAlmostEqual(res.kpis.ev_soc_delta_kwh, 44.0, places=6)
        self.assertAlmostEqual(res.kpis.sum_verbrauch, 44.0 / 0.9, places=6)
        self.assertAlmostEqual(res.kpis.sum_eigenverbrauch, 44.0 / 0.9, places=6)
        self.assertAlmostEqual(res.kpis.autarkiegrad_pct, 100.0, places=6)
        self.assertAlmostEqual(
            res.kpis.eigenverbrauchsquote_pct,
            (res.kpis.sum_ev_pv_ladung / res.kpis.sum_erzeugung) * 100.0,
            places=6,
        )

    def test_heizstab_daily_caps_and_month_transitions(self) -> None:
        # Genug PV rund um die Uhr, um Tages- und Stundenlimits exakt zu treffen
        zero = np.zeros(HOURS_PER_YEAR, dtype=float)
        pv = np.full(HOURS_PER_YEAR, 10.0, dtype=float)
        profiles = LoadProfiles(
            load_base=zero, load_ev=zero, load_ac=zero, total_load=zero,
            pv_yield=pv, time_grid=self.tg,
            ev_plugged=np.zeros(HOURS_PER_YEAR, dtype=bool), ev_drive_kwh=zero,
        )
        cfg = SimulationConfig(
            pv_kwp=20.0,
            heizstab_kw=3.0,
            heizstab_max_kwh_day_sommer=5.0,
            heizstab_max_kwh_day_winter=12.0,
            ev=EVConfig(battery_kwh=0.0),
        )
        res = run_simulation(cfg, profiles)
        assert res.df is not None
        df = res.df
        self.assertLessEqual(float(df["Heizstab"].max()), 3.0 + 1e-9)
        daily = df.groupby("Tag").agg(hz=("Heizstab", "sum"), month=("Zeitstempel", lambda s: int(s.iloc[0].month)))
        # Mai (Tag 150) -> 12 kWh, Jun (Tag 151) -> 5 kWh, Sep (Tag 272) -> 5 kWh, Okt (Tag 273) -> 12 kWh
        self.assertAlmostEqual(float(daily.loc[daily["month"] == 5, "hz"].iloc[-1]), 12.0, places=6)
        self.assertAlmostEqual(float(daily.loc[daily["month"] == 6, "hz"].iloc[0]), 5.0, places=6)
        self.assertAlmostEqual(float(daily.loc[daily["month"] == 9, "hz"].iloc[-1]), 5.0, places=6)
        self.assertAlmostEqual(float(daily.loc[daily["month"] == 10, "hz"].iloc[0]), 12.0, places=6)

    def test_battery_power_limit_and_exact_efficiency(self) -> None:
        cfg = SimulationConfig(
            pv_kwp=15.0,
            battery=BatteryConfig(capacity_kwh=10.0, max_power_kw=3.0, roundtrip_efficiency=0.81),
        )
        res = run_simulation(cfg, self.profiles_15)
        assert res.df is not None
        self.assertLessEqual(float(res.df["Batterie_Ladung"].max()), 3.0 + 1e-9)
        self.assertLessEqual(float(res.df["Batterie_Entladung"].max()), 3.0 + 1e-9)
        self.assertLessEqual(float(res.df["Batterie_SoC"].max()), 10.0 + 1e-9)
        self._assert_full_conservation(res.df, res.kpis, cfg, self.profiles_15)

    def test_edge_cases_and_invalid_configs(self) -> None:
        # 24/7 plugged
        plugged_all = np.ones(HOURS_PER_YEAR, dtype=bool)
        drive = calculate_ev_drive_profile(2256.0, plugged_all, self.tg)
        self.assertAlmostEqual(float(drive.sum()), 2256.0, places=6)

        # ev_bat_kwh=0 with v2h_enabled=True does not charge V2H wallbox or crash
        cfg_no_ev = SimulationConfig(pv_kwp=10.0, ev=EVConfig(battery_kwh=0.0, v2h_enabled=True))
        res_no_ev = run_simulation(cfg_no_ev, self.profiles_15)
        self.assertEqual(res_no_ev.kpis.sum_v2h_entladung, 0.0)
        self.assertAlmostEqual(res_no_ev.kpis.investition_eur, 2500 + 11000 + 800)

        # Unmet drive when max_charge_kw=0
        cfg_no_charge = SimulationConfig(
            pv_kwp=0.0, heizstab_kw=0.0, ev=EVConfig(battery_kwh=10.0, min_soc_pct=30.0, max_soc_pct=80.0, max_charge_kw=0.0)
        )
        res_unmet = run_simulation(cfg_no_charge, self.profiles_0)
        self.assertGreater(res_unmet.kpis.ev_unmet_drive_kwh, 2000.0)

        # min_soc == max_soc == 50
        cfg_eq = SimulationConfig(pv_kwp=15.0, ev=EVConfig(battery_kwh=88.0, min_soc_pct=50.0, max_soc_pct=50.0))
        res_eq = run_simulation(cfg_eq, self.profiles_15)
        self.assertLessEqual(res_eq.kpis.ev_soc_end_kwh, 44.0 + 1e-9)

        # Invalid configs & non-bool ev_plugged
        with self.assertRaises(ValueError):
            EVConfig(min_soc_pct=80.0, max_soc_pct=30.0)
        with self.assertRaises(ValueError):
            EVConfig(roundtrip_efficiency=0.0)
        with self.assertRaises(ValueError):
            EVConfig(roundtrip_efficiency=1.01)
        with self.assertRaises(ValueError):
            EVConfig(v2h_enabled=1)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            BatteryConfig(roundtrip_efficiency=0.0)
        with self.assertRaises(ValueError):
            SimulationConfig(heizstab_max_kwh_day_sommer=-1.0)
        with self.assertRaises(ValueError):
            SimulationConfig(bat_kwh=10.0, battery=BatteryConfig(capacity_kwh=5.0))
        with self.assertRaises(ValueError):
            calculate_ev_drive_profile(100.0, np.ones(HOURS_PER_YEAR, dtype=int), self.tg)

    def test_stage2_include_df_false_matches_true(self) -> None:
        cfg = SimulationConfig(
            pv_kwp=15.0,
            bat_kwh=5.0,
            ev=EVConfig(battery_kwh=88.0, v2h_enabled=True),
        )
        r_full = run_simulation(cfg, self.profiles_15, include_df=True)
        r_fast = run_simulation(cfg, self.profiles_15, include_df=False)
        self.assertIsNone(r_fast.df)
        self.assertEqual(r_full.kpis, r_fast.kpis)

    def test_stage2_charts_and_apptest_v2h(self) -> None:
        cfg = SimulationConfig(
            pv_kwp=15.0,
            bat_kwh=5.0,
            ev=EVConfig(battery_kwh=88.0, v2h_enabled=True),
        )
        res = run_simulation(cfg, self.profiles_15)
        assert res.df is not None
        fig = create_detail_energy_flow_chart(res.df, 150, 7, bat_kwh=5.0, ev_bat_kwh=88.0, v2h_enabled=True)
        names = {t.name for t in fig.data}
        self.assertIn("KIA V2H-Entladung", names)
        self.assertIn("KIA EV-SoC (kWh)", names)
        ev_soc_trace = next(t for t in fig.data if t.name == "KIA EV-SoC (kWh)")
        self.assertEqual(ev_soc_trace.yaxis, "y2")
        v2h_trace = next(t for t in fig.data if t.name == "KIA V2H-Entladung")
        self.assertEqual(v2h_trace.line.color, "#9467bd")

        # ev_bat_kwh == 0 -> no V2H trace even if flag True
        fig_no_ev = create_detail_energy_flow_chart(res.df, 150, 7, bat_kwh=0.0, ev_bat_kwh=0.0, v2h_enabled=True)
        self.assertNotIn("KIA V2H-Entladung", {t.name for t in fig_no_ev.data})

        fig_m = create_monthly_balance_chart(res.df)
        self.assertEqual(len(fig_m.data[0].x), 12)
        self.assertIn("Netzbezug", {t.name for t in fig_m.data})

        app_path = str(Path(__file__).resolve().parent.parent / "pv_simulation.py")
        at = AppTest.from_file(app_path).run()
        self.assertEqual(len(at.exception), 0, [e.value for e in at.exception])
        v2h_cb = next(w for w in at.sidebar.checkbox if "V2H aktivieren" in w.label)
        v2h_cb.check().run()
        self.assertEqual(len(at.exception), 0, [e.value for e in at.exception])


if __name__ == "__main__":
    unittest.main()
