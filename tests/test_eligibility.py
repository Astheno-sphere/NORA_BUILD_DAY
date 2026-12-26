import unittest
import numpy as np
from nbd.engines import safety_lab, install_lab


class StudyInputs(unittest.TestCase):
    def test_no_eligible(self):
        rows = safety_lab.inventory(np.random.default_rng(52))
        for r in rows:
            r.update(eligible=[], annual_aadt=[1000]*5)
        study = safety_lab.run({"inventory":rows})
        self.assertEqual(study["spend"], 0)
        self.assertEqual(study["calibration"]["all"]["n"], len(rows))

    def test_bad_stage(self):
        with self.assertRaises(ValueError):
            install_lab.run({"reach_m":1})

    def test_aggregate(self):
        rows = [dict(panels=10, defects=1, install_min=4, crane_min=2)]*3
        trial = install_lab.run({"observations":rows, "blocked_stages":[0]})
        self.assertEqual(trial["params"]["defect"], .1)
        self.assertEqual(trial["before"]["stage"], [1., 0.])
        with self.assertRaises(ValueError):
            install_lab.run({"observations":[dict(rows[0], person=123)]*3})
