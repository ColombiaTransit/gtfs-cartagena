"""Offline aggregate tests, synthetic IDs and coordinates."""
import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from probe_m2m_vehicle_identity import audit,compare

PAIR={("111","R","P"),("222","R","P")}
BASE={"idVeiculo":"synthetic-private-a","codVehicle":"synthetic-code-a",
      "busServiceId":"R","patternId":"P","pointLocationId":111,
      "latLng":{"lat":10.400123,"lng":-75.5},"arrivalTime":5}

class IdentityTests(unittest.TestCase):
    def test_cross_stop_dedup_without_retaining_identity(self):
        r,i=audit([(111,100,[BASE]),(222,108,[dict(BASE,pointLocationId=222,arrivalTime=15)])],PAIR)
        self.assertEqual(r["counts"]["release_stop_route_variant_matches"],2)
        self.assertEqual(r["distinct_usable_vehicles"],1)
        self.assertEqual(r["vehicles_seen_at_multiple_stops"],1)
        self.assertEqual(r["cross_stop_eta_difference_minutes"]["median"],10)
        for x in ("synthetic-private-a","synthetic-code-a","10.400123"):
            self.assertNotIn(x,json.dumps(r))
        self.assertEqual(len(i),1)
    def test_conflicting_codes_and_variants(self):
        r,i=audit([(111,100,[BASE,dict(BASE,codVehicle="other")])],PAIR)
        self.assertEqual(r["internal_ids_with_multiple_codes"],1)
        self.assertEqual(i,{})
        r,i=audit([(111,100,[BASE,dict(BASE,patternId="P2")])],PAIR|{("111","R","P2")})
        self.assertEqual(r["vehicles_with_variant_conflict"],1)
        self.assertEqual(i,{})
    def test_repeated_displacement_and_code_match(self):
        _,a=audit([(111,100,[BASE])],PAIR)
        _,b=audit([(111,160,[dict(BASE,latLng={"lat":10.401123,"lng":-75.5})])],PAIR)
        r=compare(a,b)
        self.assertEqual(r["matching_id_and_code"],1)
        self.assertAlmostEqual(r["position_displacement_m"]["median"],111.2,places=1)
    def test_unknown_stop_pattern_not_accepted(self):
        r,i=audit([(111,100,[dict(BASE,patternId="unknown")])],PAIR)
        self.assertEqual(r["counts"].get("release_stop_route_variant_matches",0),0)
        self.assertEqual(i,{})
