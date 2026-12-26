import dataclasses
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from research_vehicle_positions import Observation,reduce_positions,serialize_prototype,build_prototype
try:
    from google.transit import gtfs_realtime_pb2 as pb
except ImportError:
    pb=None

NOW=1800000000
V={("R","P"),("R","P2")}
BASE=Observation("synthetic-v1","synthetic-c1","R","P",10.4,-75.5,NOW-5,NOW-10)
def row(**kw):
    return dataclasses.replace(BASE,**kw)

class VehicleTests(unittest.TestCase):
    def reduce(self,*rows):
        return reduce_positions(rows,NOW,V)
    def test_select_latest_fix_not_latest_http_receipt(self):
        chosen,r=self.reduce(row(fix_at=NOW-30,received_at=NOW-1),BASE)
        self.assertEqual(chosen,[BASE])
        self.assertEqual(r["deduplicated_rows"],1)
    def test_timestamp_required(self):
        chosen,r=self.reduce(row(fix_at=None),row(fix_at=NOW-91),row(fix_at=NOW+1))
        self.assertEqual(chosen,[])
        self.assertEqual(r["missing_authoritative_fix_time"],1)
        self.assertEqual(r["invalid_or_stale_fix"],2)
    def test_id_conflict(self):
        chosen,r=self.reduce(BASE,row(vehicle_code="different"))
        self.assertEqual(chosen,[])
        self.assertEqual(r["identity_conflict_vehicles"],1)
    def test_public_code_conflict(self):
        chosen,r=self.reduce(BASE,row(vehicle_id="different"))
        self.assertEqual(chosen,[])
        self.assertEqual(r["identity_conflict_vehicles"],2)
    def test_variant_and_coordinate_conflict(self):
        chosen,r=self.reduce(BASE,row(shape_id="P2"))
        self.assertFalse(chosen)
        self.assertEqual(r["variant_conflict_vehicles"],1)
        chosen,r=self.reduce(BASE,row(lat=10.41))
        self.assertFalse(chosen)
        self.assertEqual(r["same_fix_position_conflict_vehicles"],1)
    def test_unknown_variant_or_bad_location(self):
        chosen,r=self.reduce(row(shape_id="UNKNOWN"),row(lat=90))
        self.assertFalse(chosen)
        self.assertEqual(r["unknown_route_variant"],1)
        self.assertEqual(r["invalid_coordinate"],1)
    @unittest.skipIf(pb is None,"optional research protobuf dependency")
    def test_protobuf_roundtrip(self):
        chosen,_=self.reduce(BASE)
        wire,reasons=build_prototype([BASE],NOW,V)
        self.assertEqual(reasons["vehicles_accepted"],1)
        f=pb.FeedMessage.FromString(wire)
        self.assertTrue(f.IsInitialized())
        self.assertEqual(f.header.timestamp,NOW)
        self.assertEqual(f.entity[0].vehicle.timestamp,NOW-10)
        self.assertEqual(f.entity[0].vehicle.vehicle.id,"synthetic-v1")
        self.assertFalse(f.entity[0].vehicle.HasField("trip"))
        self.assertFalse(f.entity[0].vehicle.HasField("stop_id"))
        with self.assertRaises(ValueError):
            serialize_prototype([],NOW)
        with self.assertRaises(ValueError):
            build_prototype([row(fix_at=None)],NOW,V)

if __name__=="__main__":
    unittest.main()
