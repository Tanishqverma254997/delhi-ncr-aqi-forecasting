import unittest
from datetime import timezone,timedelta,datetime,time
from validate_weather import amount,interp,dates,steps,np
class PilotTests(unittest.TestCase):
 def test_frozen_dates(self):
  self.assertEqual(len(set(dates)),40)
  self.assertTrue(all(d.year<=2025 and d.day==15 for d in dates))
 def test_local_day(self):
  ist=timezone(timedelta(hours=5,minutes=30))
  for d in dates:
   cutoff=datetime.combine(d,time(22),ist).astimezone(timezone.utc)
   self.assertEqual((cutoff.hour,cutoff.minute),(16,30))
   for h in (0,6,12):
    times=[datetime.combine(d,time(h),timezone.utc)+timedelta(hours=18.5-h+i) for i in range(25)]
    self.assertEqual(times[0].astimezone(ist).hour,0)
    self.assertEqual(times[-1]-times[0],timedelta(days=1))
    self.assertEqual(times[-1].astimezone(ist).date(),d+timedelta(days=2))
    self.assertTrue(steps(h)[0]<=18.5-h and steps(h)[-1]>=42.5-h)
 def test_bilinear_plane_and_domain(self):
  y=np.array([29.,28.]);x=np.array([77.,78.])
  grid=2*y[:,None]+x[None,:]
  self.assertAlmostEqual(interp(grid,y,x,28.65,77.30),134.6)
  with self.assertRaises(ValueError):interp(grid,y,x,31.,77.3)
  grid[0,0]=np.nan
  with self.assertRaises(ValueError):interp(grid,y,x,28.65,77.30)
 def test_precipitation_reset(self):
  self.assertEqual(amount((0,3),2,(0,6),5),3)
  self.assertEqual(amount((0,6),5,(6,9),1),1)
  with self.assertRaises(ValueError):amount((0,3),5,(0,6),2)
  with self.assertRaises(ValueError):amount((0,3),5,(1,6),10)
 def test_real_cutout_and_hourly_mass(self):
  from validate_weather import D,hourly,unpack
  d=dates[0];h=6
  if not all((D/f'{d}-{h:02}-{f:03}.nc').exists() for f in steps(h)):self.skipTest('requires 2016 pilot cutouts')
  rows=hourly(d,h);self.assertEqual(len(rows),48)
  for point in ['Delhi','Shadipur']:
   sub=[r for r in rows if r['point']==point]
   self.assertEqual([r['hour_ist'] for r in sub],list(range(24)))
   self.assertTrue(all(r['BLH']>=0 and 0<=r['RH']<=100 and r['P']>80000 for r in sub))
   self.assertTrue(all(r['rain']>=0 for r in sub))
   self.assertEqual(sub[0]['start_utc'],'2016-01-15T18:30:00+00:00')
   self.assertEqual(sub[-1]['start_utc'],'2016-01-16T17:30:00+00:00')
 def test_predeclared_cutoff_excludes_late_cycle(self):
  import json
  from validate_weather import D
  for h,expected in [(12,False),(6,True)]:
   a=json.loads((D/f'2024-10-15-{h:02}-availability.json').read_text())
   self.assertEqual(len(a),10)
   self.assertTrue(all(v['fields_ok'] for v in a))
   self.assertEqual(all(v['archive_stamp'][:19]<='2024-10-15T16:30:00' for v in a),expected)
if __name__=='__main__':unittest.main()
