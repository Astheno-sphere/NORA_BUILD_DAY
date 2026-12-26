import unittest

import numpy as np

from nbd.engines.winter import route_timeline, salt_budget


class WinterBudgetTests(unittest.TestCase):
    def test_mass_conservation(self):
        for loss in (0, 0.2, 1):
            m = salt_budget([2, 4], 3, 10, 2, loss)
            np.testing.assert_allclose(m["salt_applied_kg"], [60, 120])
            np.testing.assert_allclose(m["salt_loss_kg"] + m["salt_remaining_kg"], [72, 144])

    def test_invalid_parameters(self):
        for args in [(0, 10, 1, 0), (3, -1, 1, 0), (3, 1, np.nan, 0), (3, 1, 0, 1.1)]:
            with self.assertRaises(ValueError):
                salt_budget([1], *args)

    def test_service_and_return(self):
        d = np.array([[0, 5, 8], [5, 0, 3], [8, 3, 0]])
        rows, fleet = route_timeline([[2, 1], []], d, [0, 2, 4], [60, 120], 60, 100)
        np.testing.assert_allclose(rows["start_min"], [15, 8])
        np.testing.assert_allclose(rows["finish_min"], [17, 12])
        np.testing.assert_allclose(rows["hopper_deficit_kg"], [80, 20])
        self.assertEqual(fleet["trucks_over_capacity"], 1)
        self.assertEqual(fleet["hopper_deficit_kg"], 80)
        self.assertAlmostEqual(fleet["fleet_hours_optimised"], 22 / 60)
