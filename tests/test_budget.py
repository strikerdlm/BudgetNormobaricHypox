import subprocess
import sys
import unittest
from decimal import Decimal
from pathlib import Path

import NormobaricHypoxia_Cost as budget


def gases(air, nitrogen, oxygen):
    return {"air": air, "nitrogen": nitrogen, "oxygen": oxygen}


def run_menu(answers):
    script = Path(budget.__file__).resolve()
    return subprocess.run([sys.executable, "-B", str(script)], text=True,
                          input="\n".join(answers) + "\n", capture_output=True,
                          check=True, timeout=10).stdout


class ModeledBudgetTests(unittest.TestCase):
    def test_default_program(self):
        result = budget.calculate_gas_consumption(20, 26, 20, 42.72, 5, 17853, 17838, 19654)
        self.assertAlmostEqual(result["weekly_cost_COP"], 404274.7392)
        self.assertAlmostEqual(result["total_cost_COP"], 10511143.2192)
        self.assertAlmostEqual(result["total_cost_with_contingency_COP"], 11562257.54112)
        for gas, expected in gases(444.288, 22.2144, 111.072).items():
            self.assertEqual(result[f"total_{gas}_consumption_m3"], expected)
        limits = budget.calculate_student_capacity(10, 9, 10, 20, 42.72, 5)
        self.assertEqual(limits["max_students_total"], 11)
        self.assertEqual(limits["limiting_gases"], ["air"])
        self.assertEqual([limits[f"max_students_{g}"] for g in budget.GASES], [11, 210, 46])

    def test_flow_and_volume_across_altitudes_and_schedules(self):
        flows = {0: 6, 4921: 6, 8360: 12.288768, 18000: 29.9184, 25000: 42.72, 35000: 60, 40000: 60}
        for altitude, expected_flow in flows.items():
            flow = budget.calculate_planning_parameters(altitude)["ventilation_rate_L_per_min"]
            self.assertAlmostEqual(flow, expected_flow)
            for n, weeks, minutes, recovery in [(20, 26, 20, 5), (12, 4, 17, 3)]:
                with self.subTest(altitude=altitude, sessions=n, weeks=weeks):
                    r = budget.calculate_gas_consumption(n, weeks, minutes, flow, recovery, 2, 3, 5, 0)
                    air = expected_flow * minutes * n * weeks / 1000
                    o2 = expected_flow * recovery * n * weeks / 1000
                    self.assertAlmostEqual(r["total_air_consumption_m3"], air)
                    self.assertAlmostEqual(r["total_nitrogen_consumption_m3"], air / 20)
                    self.assertAlmostEqual(r["total_oxygen_consumption_m3"], o2)
                    self.assertAlmostEqual(r["total_cost_COP"], 2 * air + 3 * air / 20 + 5 * o2)

    def test_legacy_physiology_fields_are_unavailable(self):
        for altitude in (0, 25000):
            p = budget.calculate_physiological_parameters(altitude)
            for field in ("PaO2_mmHg", "SaO2_percent", "heart_rate_bpm"):
                self.assertIsNone(p[field])
        self.assertEqual(budget.calculate_planning_parameters(0)["pressure_at_altitude_mmHg"], 760)
        self.assertAlmostEqual(budget.calculate_planning_parameters(25000)["pressure_at_altitude_mmHg"], 282.03, places=2)
        self.assertIsNone(budget.calculate_planning_parameters(40000)["pressure_at_altitude_mmHg"])

    def test_exact_capacity_and_actual_shortfall(self):
        exact = budget.calculate_student_capacity(0.30, 1, 1, 10, 10, 1)
        self.assertEqual(exact["max_students_total"], 3)
        self.assertEqual(exact["max_students_nitrogen"], 200)
        below = budget.calculate_student_capacity("0.299999999999999999999", 1, 1, 10, 10, 1)
        self.assertEqual(below["max_students_total"], 2)

    def test_zero_recovery_and_zero_stock(self):
        result = budget.calculate_student_capacity("0.30", "0.015", 0, 10, 10, 0)
        self.assertIsNone(result["max_students_oxygen"])
        self.assertEqual(result["max_students_total"], 3)
        self.assertEqual(result["limiting_gases"], ["air", "nitrogen"])
        empty = budget.calculate_student_capacity(0, 1, 0, 10, 10, 0)
        self.assertEqual(empty["max_students_total"], 0)
        self.assertEqual(empty["limiting_gases"], ["air"])


class MeasuredBudgetTests(unittest.TestCase):
    def test_metered_inventory_and_quoted_refills(self):
        draw, stock = gases(".30", ".02", ".15"), gases("1.8", ".5", 1)
        self.assertEqual(budget.capacity_from_draw(draw, stock)["limiting_gases"], ["air", "oxygen"])
        self.assertEqual(budget.capacity_from_draw(draw, stock)["max_students_total"], 6)
        result = budget.calculate_refill_budget(draw, 24, stock, gases(2, 1, 1), gases(100000, 80000, 90000))
        self.assertEqual([result[f"{g}_refills"] for g in budget.GASES], [3, 0, 3])
        self.assertEqual(result["purchase_cost_COP"], 570000)
        self.assertEqual(result["purchase_with_contingency_COP"], 627000)

    def test_refill_rounding_on_both_sides(self):
        for air, expected in [(".3", 3), (".30000000000000000001", 4)]:
            with self.subTest(air=air):
                result = budget.calculate_refill_budget(gases(air, 0, 0), 1, gases(0, 0, 0),
                                                        gases(".1", 1, 1), gases(10, 5, 20), 0)
                self.assertEqual(result["air_refills"], expected)
        covered = budget.calculate_refill_budget(gases(".1", 0, 0), 3, gases(".3", 0, 0),
                                                 gases(1, 1, 1), gases(9, 9, 9))
        self.assertEqual(covered["purchase_cost_COP"], 0)

    def test_volumetric_rates_and_fractional_contingency(self):
        report = budget.consumption_from_draw(gases(1, ".5", ".25"), 3, 2, gases(10, 8, 20), Decimal(".025"))
        self.assertEqual(report["weekly_cost_COP"], 57)
        self.assertEqual(report["total_cost_COP"], 114)
        self.assertEqual(report["total_cost_with_contingency_COP"], 116.85)

    def test_zero_session_program(self):
        draw = gases(1, 0, 0)
        self.assertEqual(budget.consumption_from_draw(draw, 3, 0, gases(10, 8, 20))["total_cost_COP"], 0)
        self.assertEqual(budget.calculate_refill_budget(draw, 0, gases(0, 0, 0), gases(1, 1, 1),
                                                       gases(1, 1, 1))["air_refills"], 0)

    def test_invalid_scenarios(self):
        draw = gases(1, 0, 0)
        for call in (lambda: budget.capacity_from_draw(gases(0, 0, 0), gases(0, 1, 2)),
                     lambda: budget.capacity_from_draw(draw, gases(-1, 1, 1)),
                     lambda: budget.capacity_from_draw(draw, {"air": 2}),
                     lambda: budget.consumption_from_draw(draw, 1.5, 3, gases(1, 2, 3)),
                     lambda: budget.consumption_from_draw(draw, 1, 3, gases(1, float("nan"), 3)),
                     lambda: budget.calculate_refill_budget(draw, 1, gases(1, 2, 3), gases(0, 1, 1), gases(1, 1, 1)),
                     lambda: budget.modeled_session_draw(20, float("inf"), 5)):
            with self.subTest(call=call), self.assertRaises(ValueError):
                call()


class InteractiveTests(unittest.TestCase):
    def test_run_all_uses_one_scenario(self):
        output = run_menu(["4", "20", "5", "25000", "20", "26", "17853", "17838", "19654", ".10",
                           "10", "9", "10", "", "5"])
        self.assertEqual(output.count("Simulated altitude (ft) ["), 1)
        self.assertIn("11,562,257.54", output)
        self.assertIn("max students total: 11", output)
        self.assertNotIn("PaO2", output)

    def test_measured_purchase_menu(self):
        output = run_menu(["6", "1", ".3", ".02", ".15", "8", "3", "1.8", ".5", "1", ".1", "", "", "",
                           "y", "2", "1", "1", "100000", "80000", "90000", "", "5"])
        self.assertIn("limiting gases: air, oxygen", output)
        self.assertIn("purchase cost COP: 570,000.00", output)
        self.assertIn("purchase with contingency COP: 627,000.00", output)

    def test_menu_reprompts_for_invalid_input_and_skips_unused_oxygen(self):
        output = run_menu(["3", "0", "10", "0", "0", ".3", "1", "0", "", "5"])
        self.assertIn("Invalid input", output)
        self.assertIn("max students oxygen: unused gas", output)


if __name__ == "__main__":
    unittest.main()
