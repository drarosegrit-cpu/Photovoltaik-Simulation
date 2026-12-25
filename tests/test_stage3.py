"""
Unit- und Integrationstests für Stufe 3:
Grid-Search-Optimierer, Budgetfilter, Tie-Breaking, V2H-Vergleich, Heatmap, Performance & AppTest.
"""

from pathlib import Path
import time
import unittest

import pandas as pd
from streamlit.testing.v1 import AppTest

from src.constants import DEFAULT_PRESENCE
from src.economics import EconomicsConfig
from src.optimizer import (
    OptimizationGrid,
    build_optimization_result,
    run_grid_optimization,
    sort_results_for_goal,
)
from src.profiles import calculate_pv_yield, create_time_grid, generate_all_profiles
from src.simulation import EVConfig, SimulationConfig
from src.visualization import create_optimization_heatmap


class TestStage3Optimizer(unittest.TestCase):
    def setUp(self) -> None:
        self.tg = create_time_grid()
        self.base_profiles = generate_all_profiles(
            5000,
            2256,
            ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"],
            12,
            8,
            1000,
            DEFAULT_PRESENCE,
            1.0,
            self.tg,
        )
        self.unit_pv = calculate_pv_yield(1.0, self.tg)
        self.base_cfg = SimulationConfig(pv_kwp=1.0, ev=EVConfig(battery_kwh=88.0, v2h_enabled=False))

    def test_optimizer_all_goals_and_v2h_split(self) -> None:
        grid = OptimizationGrid(
            pv_kwp_values=(0.0, 5.0, 10.0, 15.0),
            bat_kwh_values=(0.0, 5.0, 10.0),
            v2h_options=(False, True),
        )
        # heizstab_kw=0 damit (0, 0, False) wirklich investition==0 und amort==0.0 hat!
        cfg_zero_hz = SimulationConfig(
            pv_kwp=1.0, heizstab_kw=0.0, ev=EVConfig(battery_kwh=88.0, v2h_enabled=False)
        )
        for goal in ("npv", "amortisation", "min_netzbezug"):
            res = run_grid_optimization(cfg_zero_hz, self.base_profiles, self.unit_pv, grid, goal=goal)
            self.assertEqual(len(res.table), 24)
            assert res.best_overall is not None
            assert res.best_without_v2h is not None
            assert res.best_with_v2h is not None

            # eligible_table.iloc[0] muss identisch zu best_overall sein (identische Tie-Breaker)
            self.assertEqual(res.eligible_table.iloc[0]["pv_kwp"], res.best_overall["pv_kwp"])
            self.assertEqual(res.eligible_table.iloc[0]["bat_kwh"], res.best_overall["bat_kwh"])
            self.assertEqual(res.eligible_table.iloc[0]["v2h_enabled"], res.best_overall["v2h_enabled"])

            no_v2h = res.eligible_table[~res.eligible_table["v2h_enabled"]]
            with_v2h = res.eligible_table[res.eligible_table["v2h_enabled"]]

            if goal == "npv":
                self.assertAlmostEqual(float(res.best_overall["npv_eur"]), float(res.eligible_table["npv_eur"].max()), places=6)
                self.assertAlmostEqual(float(res.best_without_v2h["npv_eur"]), float(no_v2h["npv_eur"].max()), places=6)
                self.assertAlmostEqual(float(res.best_with_v2h["npv_eur"]), float(with_v2h["npv_eur"].max()), places=6)
            elif goal == "amortisation":
                # (pv=0, bat=0, hz=0) hat amort=0.0, darf aber weder best_overall noch in eligible_table sein!
                self.assertTrue(bool((res.eligible_table["pv_kwp"] > 0.0).all()))
                self.assertGreater(float(res.best_overall["pv_kwp"]), 0.0)
                self.assertAlmostEqual(
                    float(res.best_overall["amortisation_jahre"]),
                    float(res.eligible_table["amortisation_jahre"].min()),
                    places=6,
                )
                self.assertAlmostEqual(
                    float(res.best_without_v2h["amortisation_jahre"]),
                    float(no_v2h["amortisation_jahre"].min()),
                    places=6,
                )
                self.assertAlmostEqual(
                    float(res.best_with_v2h["amortisation_jahre"]),
                    float(with_v2h["amortisation_jahre"].min()),
                    places=6,
                )
            else:
                self.assertAlmostEqual(
                    float(res.best_overall["sum_netzbezug"]),
                    float(res.eligible_table["sum_netzbezug"].min()),
                    places=6,
                )
                self.assertAlmostEqual(
                    float(res.best_without_v2h["sum_netzbezug"]),
                    float(no_v2h["sum_netzbezug"].min()),
                    places=6,
                )
                self.assertAlmostEqual(
                    float(res.best_with_v2h["sum_netzbezug"]),
                    float(with_v2h["sum_netzbezug"].min()),
                    places=6,
                )

    def test_budget_limit_boundaries_and_eligible_table(self) -> None:
        grid = OptimizationGrid(
            pv_kwp_values=(5.0, 10.0, 15.0),
            bat_kwh_values=(0.0, 5.0),
            v2h_options=(False, True),
            budget_limit_eur=16000.0,
        )
        res = run_grid_optimization(self.base_cfg, self.base_profiles, self.unit_pv, grid, goal="npv")
        assert res.best_overall is not None
        self.assertTrue(bool((res.eligible_table["investition_eur"] <= 16000.0 + 1e-9).all()))
        self.assertLess(len(res.eligible_table), len(res.table))

        # Exaktes Grenztripel um die günstigste Variante
        min_inv = float(res.table["investition_eur"].min())
        res_below = build_optimization_result(res.table, goal="npv", budget_limit_eur=min_inv - 1e-3)
        res_exact = build_optimization_result(res.table, goal="npv", budget_limit_eur=min_inv)
        res_above = build_optimization_result(res.table, goal="npv", budget_limit_eur=min_inv + 1e-3)
        self.assertIsNone(res_below.best_overall)
        self.assertTrue(res_below.eligible_table.empty)
        self.assertIsNotNone(res_exact.best_overall)
        self.assertIsNotNone(res_above.best_overall)

        res_zero = build_optimization_result(res.table, goal="npv", budget_limit_eur=0.0)
        self.assertIsNone(res_zero.best_overall)

    def test_amortisation_none_when_no_revenue(self) -> None:
        econ_zero = EconomicsConfig(
            strompreis_eur_kwh=0.0,
            einspeiseverguetung_eur_kwh=0.0,
            heizstab_bonus_eur_kwh=0.0,
        )
        cfg_zero = SimulationConfig(pv_kwp=1.0, economics=econ_zero)
        grid = OptimizationGrid(pv_kwp_values=(5.0, 10.0), bat_kwh_values=(0.0,), v2h_options=(False,))
        res = run_grid_optimization(cfg_zero, self.base_profiles, self.unit_pv, grid, goal="amortisation")
        self.assertIsNone(res.best_overall)
        self.assertTrue(res.eligible_table.empty)

    def test_ev_bat_zero_and_single_point_grid(self) -> None:
        cfg_no_ev = SimulationConfig(pv_kwp=1.0, ev=EVConfig(battery_kwh=0.0))
        res_only_v2h = run_grid_optimization(
            cfg_no_ev, self.base_profiles, self.unit_pv,
            OptimizationGrid(pv_kwp_values=(10.0,), bat_kwh_values=(5.0,), v2h_options=(True,)),
            goal="npv",
        )
        self.assertTrue(res_only_v2h.table.empty)
        self.assertIsNone(res_only_v2h.best_overall)

        res_both = run_grid_optimization(
            cfg_no_ev, self.base_profiles, self.unit_pv,
            OptimizationGrid(pv_kwp_values=(10.0,), bat_kwh_values=(5.0,), v2h_options=(False, True)),
            goal="npv",
        )
        self.assertEqual(len(res_both.table), 1)
        self.assertFalse(bool(res_both.table.iloc[0]["v2h_enabled"]))
        self.assertIsNone(res_both.best_with_v2h)

        # 1x1 Heatmap mit Einzelwert NaN -> saubere leere Figur
        fig_single_nan = create_optimization_heatmap(
            pd.DataFrame([{"pv_kwp": 10.0, "bat_kwh": 5.0, "v2h_enabled": False, "amortisation_jahre": None}]),
            False, "amortisation_jahre", "Amort. (J.)", False, "{:.1f}",
        )
        self.assertEqual(len(fig_single_nan.data), 0)

    def test_invalid_inputs_tie_breaking_and_empty_grid(self) -> None:
        for bad_val in (-1.0, float("nan"), float("inf"), True):
            with self.assertRaises(ValueError):
                OptimizationGrid(budget_limit_eur=bad_val)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            OptimizationGrid(pv_kwp_values=(float("nan"),))
        with self.assertRaises(ValueError):
            OptimizationGrid(bat_kwh_values=(-2.0,))
        with self.assertRaises(ValueError):
            OptimizationGrid(v2h_options=(1,))  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            sort_results_for_goal(pd.DataFrame(), goal="invalid")  # type: ignore[arg-type]

        # Identische Tie-Breaker bei manuellem Festpreis
        df_ties = pd.DataFrame([
            {"pv_kwp": 15.0, "bat_kwh": 5.0, "v2h_enabled": False, "investition_eur": 10000.0, "npv_eur": 5000.0, "amortisation_jahre": 8.0, "sum_netzbezug": 2000.0},
            {"pv_kwp": 10.0, "bat_kwh": 0.0, "v2h_enabled": False, "investition_eur": 10000.0, "npv_eur": 5000.0, "amortisation_jahre": 8.0, "sum_netzbezug": 2000.0},
        ])
        res_tie = build_optimization_result(df_ties, goal="npv")
        assert res_tie.best_overall is not None
        self.assertEqual(float(res_tie.best_overall["pv_kwp"]), 10.0)
        self.assertEqual(float(res_tie.table.iloc[0]["pv_kwp"]), 10.0)

        grid = OptimizationGrid(pv_kwp_values=(), bat_kwh_values=(0.0,))
        res = run_grid_optimization(self.base_cfg, self.base_profiles, self.unit_pv, grid, goal="npv")
        self.assertTrue(res.table.empty)
        self.assertIsNone(res.best_overall)

    def test_heatmap_preserves_nan_rows_handles_all_nan_and_formats_de(self) -> None:
        df = pd.DataFrame([
            {"pv_kwp": 5.0, "bat_kwh": 0.0, "v2h_enabled": False, "amortisation_jahre": 1234.5},
            {"pv_kwp": 10.0, "bat_kwh": 0.0, "v2h_enabled": False, "amortisation_jahre": None},
            {"pv_kwp": 5.0, "bat_kwh": 5.0, "v2h_enabled": False, "amortisation_jahre": None},
            {"pv_kwp": 10.0, "bat_kwh": 5.0, "v2h_enabled": False, "amortisation_jahre": None},
        ])
        fig = create_optimization_heatmap(df, False, "amortisation_jahre", "Amort. (J.)", False, "{:.1f}")
        self.assertEqual(len(fig.data), 1)
        # Zeile bat_kwh=5.0 und Spalte pv_kwp=10.0 bleiben trotz all-NaN erhalten!
        self.assertEqual(len(fig.data[0].x), 2)
        self.assertEqual(len(fig.data[0].y), 2)
        self.assertEqual(fig.data[0].colorscale[0][1], "rgb(0,104,55)")  # RdYlGn_r
        flat_text = [cell for row in fig.data[0].text for cell in row]
        self.assertIn("–", flat_text)
        self.assertIn("1.234,5", flat_text)

        fig_up = create_optimization_heatmap(df, False, "amortisation_jahre", "Wert", True, "{:.0f}")
        self.assertEqual(fig_up.data[0].colorscale[0][1], "rgb(165,0,38)")  # RdYlGn

        df_all_nan = df.assign(amortisation_jahre=None)
        fig_all_nan = create_optimization_heatmap(df_all_nan, False, "amortisation_jahre", "Amort. (J.)", False, "{:.1f}")
        self.assertEqual(len(fig_all_nan.data), 0)

        fig_empty = create_optimization_heatmap(df, True, "amortisation_jahre", "Amort. (J.)", False, "{:.1f}")
        self.assertEqual(len(fig_empty.data), 0)

    def test_full_grid_162_variants_runs_fast(self) -> None:
        grid = OptimizationGrid()  # 9 x 9 x 2 = 162 Varianten
        t0 = time.perf_counter()
        res = run_grid_optimization(self.base_cfg, self.base_profiles, self.unit_pv, grid, goal="npv")
        elapsed = time.perf_counter() - t0
        self.assertEqual(len(res.table), 162)
        self.assertLess(elapsed, 15.0, f"Grid Search zu langsam: {elapsed:.2f}s")

    def test_stage3_apptest_tabs_and_format_de_signed(self) -> None:
        from pv_simulation import format_de_signed
        self.assertEqual(format_de_signed(-0.2, 0), "0")
        self.assertEqual(format_de_signed(1234.4, 0), "+1.234")
        self.assertEqual(format_de_signed(-1234.4, 0), "−1.234")

        app_path = str(Path(__file__).resolve().parent.parent / "pv_simulation.py")
        at = AppTest.from_file(app_path).run()
        self.assertEqual(len(at.exception), 0, [e.value for e in at.exception])
        self.assertEqual([t.label for t in at.tabs], ["Simulation", "Optimierung"])

        # Optimierungs-Tab aktiv öffnen, falls AppTest open/select unterstützt
        opt_tab = at.tabs[1]
        if hasattr(opt_tab, "open") and hasattr(at, "run"):
            # Streamlit AppTest setzt tab.open read-only; prüfe, dass keine Exception entsteht
            self.assertFalse(opt_tab.open)


if __name__ == "__main__":
    unittest.main()
