from pathlib import Path
import json
import unittest
import numpy as np
from rain_fallback import cached, decode

class RainFallbackTest(unittest.TestCase):
    def test_exact_cycle_and_accumulation_in_cached_recovery(self):
        folder=Path("data/experimental/weather_census_v1/historical-2025-11-01-2025-11-29")
        y=np.arange(33,26.99,-.25)
        x=np.arange(73,79.01,.25)
        for day in ("2025-11-17","2025-11-18"):
            for lead in (3,6):
                name=folder/"rain-fallback"/f"{day}-06-{lead:03}.json"
                if not name.is_file():
                    self.skipTest("requires cached November recovery")
                record=json.loads(name.read_text())
                values,mask=cached(folder,record,day,lead,y,x)
                self.assertEqual(values.shape,(25,25))
                self.assertFalse(mask.any())
                with self.assertRaisesRegex(ValueError,"wrong initialization"):
                    decode(folder/record["path"],"2025-11-16",lead,y,x)
                with self.assertRaisesRegex(ValueError,"one exact accumulation"):
                    decode(folder/record["path"],day,9,y,x)
                with self.assertRaisesRegex(ValueError,"checksum"):
                    cached(folder,dict(record,sha256="0"*64),day,lead,y,x)
