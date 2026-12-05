import unittest,json
from pathlib import Path
import numpy as np
import pandas as pd

class StagedInterpolation(unittest.TestCase):
    def test_vectorized_outputs_against_reference(self):
        cache=Path("data/experimental/weather_census_v1")
        batch=cache/"historical-2021-02-26-2021-02-27"
        for day in ("2021-02-26","2021-02-27"):
            path=cache/"operational-staging"/day/"hourly.parquet"
            if not path.exists():self.skipTest("requires locally staged weather")
            actual=pd.read_parquet(path)
            expected=json.loads((batch/(day+"-windows.json")).read_text())["points"]
            for name,station in (("Delhi","Delhi_reference"),("Shadipur","site_113")):
                for window,rows in expected[name].items():
                    found=actual[(actual.point==station)&(actual.window==window)].sort_values("start_utc")
                    ref=pd.DataFrame(rows)
                    self.assertEqual(found.start_utc.tolist(),pd.to_datetime(ref.start_utc,utc=True).tolist())
                    for key in ("PRES_L1","HPBL_L1","precip_mm","TMP_L103_2","R_H_L103_2","DPT_L103_2","SPF_H_L103_2",
                                "U_GRD_L103_10","V_GRD_L103_10","TMP_L100_850","TMP_L100_925","HGT_L100_850","HGT_L100_925"):
                        base=key.rsplit("_",1)
                        ref_key="".join(base) if base[-1].isdigit() else key
                        np.testing.assert_allclose(found[key],ref[ref_key],rtol=1e-10,atol=1e-8)
