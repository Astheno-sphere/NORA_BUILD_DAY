"""Adversarial regression cases reproduced against the previous implementation."""
from types import SimpleNamespace
import unittest

from evals.grade import grade_one
from nbd.engines.regret import soc_check
from nbd.provenance import data_input, level_of, overall_level, provenance_issues
from nbd.report import GATES, Refused, Report, brief_html


def passed_report(*args, **kwargs):
    report = Report("run-test", "Test", *args, **kwargs).add("k", 1.0, "NOK", "fixture")
    for gate in GATES:
        report.gate(gate, True)
    return report


def good_demo():
    inputs = [data_input("x", "Example input", "synthetic", "fixture", 3)]
    return SimpleNamespace(
        kpis={"cost": 1.0}, data_source="x:synthetic", data_inputs=inputs,
        assumptions=["demonstration only"], pilot="collect measurements",
        approach=["Baseline: a", "Simulate: b", "Optimise: c"],
    )


class WhispererTests(unittest.TestCase):
    def test_false_like_verdicts_never_pass(self):
        for bad in ("false", 1, None, [], {}):
            with self.subTest(bad=bad), self.assertRaises(Refused):
                Report("r", "Test").gate(GATES[0], bad)

    def test_invalid_numbers_or_metadata_refused(self):
        for value, unit, source in [
            (float("nan"), "NOK", "fixture"),
            (float("inf"), "NOK", "fixture"),
            ("2", "NOK", "fixture"),
            (True, "NOK", "fixture"),
            (10 ** 1000, "NOK", "fixture"),
            (1.0, " ", "fixture"),
            (1.0, "NOK", "\t"),
        ]:
            with self.subTest(value=repr(value)[:50]), self.assertRaises(Refused):
                Report("r", "Test").add("k", value, unit, source)

    def test_report_rechecks_mutation_and_presentation_boundary(self):
        report = passed_report()
        output = report.build()
        output["gates"][GATES[0]]["passed"] = "false"
        with self.assertRaises(Refused):
            brief_html(output)
        self.assertTrue(report.build()["gates"][GATES[0]]["passed"])
        report.entries["k"]["value"] = float("nan")
        with self.assertRaises(Refused):
            report.build()

    def test_report_rejects_live_label_without_support(self):
        with self.assertRaises(Refused):
            passed_report("live").build()
        with self.assertRaises(Refused):
            passed_report("live", good_demo().data_inputs).build()
        self.assertIn("Method, not company results.", brief_html(passed_report().build()))

    def test_soc_invalid_vectors_and_parameters(self):
        for charge, discharge in [
            ([0.0], [0.0, 10_000.0]),
            ([float("nan")], [10_000.0]),
            ([float("inf")], [float("inf")]),
            ([0.0, -1.0], [0.0, -1.0]),
            ([], []),
            ([[0.0]], [[0.0]]),
        ]:
            with self.subTest(charge=charge, discharge=discharge):
                self.assertTrue(soc_check({"charge": charge, "discharge": discharge}, 100))
        nominal = {"charge": [1.0, 0.0], "discharge": [0.0, 1.0]}
        self.assertFalse(soc_check(nominal, 100))
        self.assertTrue(soc_check(nominal, float("nan")))
        self.assertTrue(soc_check(nominal, 100, eta=0))
        self.assertTrue(soc_check(nominal, 100, soc0=1.5))

    def test_provenance_does_not_promote_substrings(self):
        self.assertEqual(level_of("not live"), "labelled")
        inputs = [data_input("x", "x", "labelled", "assumption", 0)]
        self.assertEqual(overall_level(inputs, "live"), "labelled")
        self.assertTrue(provenance_issues("live", inputs))
        self.assertTrue(provenance_issues("live", [data_input("x", "x", "live", "source", 0)]))
        self.assertTrue(provenance_issues("x:labelled x:labelled", inputs + inputs))

    def test_grader_blocks_single_hard_failure_even_with_high_average(self):
        self.assertTrue(grade_one("real-method", good_demo())["passed"])
        demo = good_demo()
        demo.assumptions = [" "]
        result = grade_one("assumptions-missing", demo)
        self.assertGreater(result["score"], .8)
        self.assertFalse(result["passed"])
        self.assertEqual(result["penalties"][0]["severity"], "high")
        demo = good_demo()
        demo.data_source = "bogus source"
        self.assertFalse(grade_one("false-provenance", demo)["passed"])
        demo = good_demo()
        demo.kpis = {"cost": float("nan")}
        self.assertFalse(grade_one("bad-metric", demo)["passed"])


if __name__ == "__main__":
    unittest.main()
