import unittest
from datetime import datetime, date, time, timedelta, timezone
from hashlib import sha256
import json

from summarize_census import C,D,HOURS,WINDOWS,leads,evaluate,day_ledger,season
from airport_check import read_temperature
from bulletin_check import integrate

class CensusTests(unittest.TestCase):

    def test_all_window_brackets(self):
        bounds={"pm":(18.5,42.5),"future":(16.5,34.5),"elapsed":(10.5,16.5),
                "full":(10.5,34.5),"future_pm":(16.5,42.5),"full_pm":(10.5,42.5)}
        for window,(a,b) in bounds.items():
            for cycle in HOURS:
                f=leads(window,cycle)
                self.assertLessEqual(f[0]+cycle,a)
                self.assertGreaterEqual(f[-1]+cycle,b)
                self.assertLess(a-(f[0]+cycle),3)
                self.assertLess(f[-1]+cycle-b,3)
        self.assertLess(leads("full",12)[0],0)
        self.assertEqual(len(leads("full_pm",6)),13)

    def test_archive_gate_inclusive_and_all_leads(self):
        origin=datetime(2020,1,1,6,tzinfo=timezone.utc)
        cutoff=origin.replace(hour=16,minute=30)
        stamps={3:cutoff,6:origin}
        self.assertEqual(evaluate(stamps,[3,6],origin,cutoff),(True,True))
        self.assertEqual(evaluate(stamps,[3,6,9],origin,cutoff),(False,False))
        for bad in [cutoff+timedelta(microseconds=1),origin-timedelta(seconds=1)]:
            self.assertEqual(evaluate({3:bad,6:origin},[3,6],origin,cutoff),(True,False))

    def test_real_fallback_joint_window(self):
        row=day_ledger(date(2024,10,15))
        self.assertIn("S",row["full_pm_06"])
        self.assertEqual(row["full_12"],"pre_init")
        self.assertEqual(row["actual_receipt"],"unknown")

    def test_elapsed_and_future_rain_partition(self):
        knots=list(range(3,40,3))
        t=[3*k+2 for k in knots]
        rain=[0.25*i for i in range(1,len(knots))]
        a=integrate(4.5,10.5,knots,t,rain)
        b=integrate(10.5,28.5,knots,t,rain)
        d=integrate(4.5,28.5,knots,t,rain)
        self.assertAlmostEqual((6*a[0]+18*b[0])/24,d[0])
        self.assertAlmostEqual(a[1]+b[1],d[1])
        self.assertGreater(d[1],0)

    def test_station_temperature_qc(self):
        self.assertEqual(read_temperature("-0012,1"),-1.2)
        self.assertEqual(read_temperature("+0220,5"),22.0)
        self.assertIsNone(read_temperature("+9999,1"))
        self.assertIsNone(read_temperature("+0220,3"))

    def test_independent_raw_decode(self):
        paths=sorted(C.glob("*-moisture.json"))
        self.assertEqual(len(paths),4)
        for p in paths:
            d=json.loads(p.read_text())
            self.assertLess(abs(d["TMP"]["value"]-d["check"]["ncss_T"]),0.001)
            self.assertLess(abs(d["RH"]["value"]-d["check"]["ncss_RH"]),0.001)
            self.assertLess(abs(d["RH"]["value"]-d["check"]["rh_td"]),0.5)
            self.assertLess(abs(d["RH"]["value"]-d["check"]["rh_q"]),0.5)
            self.assertEqual(d["RH"]["unit"],"[%]")

    def test_all_seasons(self):
        self.assertEqual([season(m) for m in range(1,13)],
                         ["DJF","DJF","MAM","MAM","MAM","JJAS","JJAS","JJAS","JJAS","ON","ON","DJF"])

if __name__=="__main__":
    unittest.main()
