import unittest

import numpy as np
import pandas as pd

from nbd.engines.solar_lab import run


class SolarReplay(unittest.TestCase):
    def test_meter_and_degradation(self):
        idx = pd.date_range("2023-01-01","2024-01-01",inclusive="left",tz="Europe/Oslo",freq="h")
        frame = pd.DataFrame(dict(time=idx, load_kw=10., spot=.5, import_fee=.2,
                                  peak_NOK_kW=idx.month, pv_observed_kw=0., poa_wm2=0.))
        r = run({"csv": frame.to_csv(index=False), "life_years": 2,
                 "replace_soh":.5, "calendar_fade":.1})
        self.assertEqual(r["pv_comparison"]["mae_kw"], 0)
        self.assertAlmostEqual(r["annual_ledger"][1]["capacity"],360.)
        for b in r["monthly_bills"]:
            self.assertAlmostEqual(b["baseline_nok"],b["project_nok"])
            self.assertAlmostEqual(b["project_nok"], 7*np.sum(idx.month == b["month"])+10*b["month"])
        frame.loc[0,"peak_NOK_kW"]=25
        with self.assertRaises(ValueError):
            run({"csv":frame.to_csv(index=False)})
