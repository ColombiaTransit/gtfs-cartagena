"""Synthetic static GTFS fixture, no network or production observations."""
import datetime as dt
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from research_trip_matching import StaticIndex, Observation, TZ

class MatchTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        p=Path(self.temp.name)/"test.zip"
        tables={
          "routes":"route_id\n1\n",
          "stops":"stop_id\nA\nB\n",
          "trips":"route_id,service_id,trip_id,shape_id\n1,D,T1,P\n1,D,T2,P\n1,D,night,P\n1,H,holiday,P\n1,D,loop,L\n",
          "calendar":"service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\nD,1,1,1,1,1,1,1,20261201,20261231\n",
          "calendar_dates":"service_id,date,exception_type\nD,20261225,2\nH,20261225,1\n",
          "stop_times":"trip_id,arrival_time,stop_id,stop_sequence\nT1,12:00:00,A,1\nT1,12:10:00,B,2\nT2,12:04:00,A,1\nT2,12:14:00,B,2\nnight,24:10:00,A,1\nholiday,12:00:00,A,1\nloop,13:00:00,A,1\nloop,13:02:00,A,3\n"}
        with zipfile.ZipFile(p,"w") as z:
            for name,data in tables.items():z.writestr(name+".txt",data)
        self.index=StaticIndex(p)

    def obs(self,stop,h,m,day=26,shape="P",eta=0):
        return Observation("1",shape,stop,dt.datetime(2026,12,day,h,m,tzinfo=TZ),eta)

    def test_unique_candidate(self):
        result=self.index.match([self.obs("A",11,55,eta=5)],60)
        self.assertEqual(result["status"],"unique_candidate")
        self.assertEqual(result["trip_id"],"T1")

    def test_ambiguous_never_forces_nearest(self):
        result=self.index.match([self.obs("A",12,2)],180)
        self.assertEqual(result,{"status":"ambiguous","candidate_count":2})

    def test_intersection(self):
        result=self.index.match([self.obs("A",12,2),self.obs("B",12,10)],180)
        self.assertEqual(result["trip_id"],"T1")
        self.assertEqual(result["stop_sequences"],[1,2])

    def test_holiday_exceptions(self):
        result=self.index.match([self.obs("A",12,0,day=25)],60)
        self.assertEqual(result["trip_id"],"holiday")

    def test_previous_service_day_after_midnight(self):
        result=self.index.match([self.obs("A",0,10,day=27)],60)
        self.assertEqual(result["trip_id"],"night")
        self.assertEqual(result["service_date"],"2026-12-26")

    def test_loop_ambiguity(self):
        result=self.index.match([self.obs("A",13,1,shape="L")],90)
        self.assertEqual(result["status"],"ambiguous_stop_sequence")

    def test_inconsistent_variant_and_missing(self):
        result=self.index.match([self.obs("A",12,0),self.obs("A",13,0,shape="L")],60)
        self.assertEqual(result["status"],"inconsistent_variant")
        self.assertEqual(self.index.match([self.obs("B",15,0)],60)["status"],"none")

    def test_invalid_eta(self):
        with self.assertRaises(ValueError):
            self.index.match([self.obs("A",12,0,eta=-1)],60)

if __name__=="__main__":
    unittest.main()
