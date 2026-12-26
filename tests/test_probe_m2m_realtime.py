"""Offline tests: synthetic values only; never contact M2M."""
import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import probe_m2m_realtime as probe

REFS={"stop_coords":{"101":(10.4,-75.5)},"route_ids":{"201"},
      "variant_ids":{"301"},"variant_to_route":{"301":"201"}}
ROW={"pointLocationId":101,"busServiceId":201,"patternId":301,
     "arrivalTime":8,"idVeiculo":"synthetic-vehicle-only",
     "codVehicle":"synthetic-code-only","latLng":{"lat":10.411234,"lng":-75.5}}

class ProbeTests(unittest.TestCase):
    def test_metrics_and_no_raw_vehicle_values(self):
        report, transient=probe.forecast_metrics([ROW],101,301,REFS,0)
        self.assertEqual(report["arrival_units_candidate"],{"numeric_non_epoch":1})
        self.assertEqual(report["counts"]["variant_matches_requested"],1)
        self.assertEqual(report["counts"]["variant_route_consistent"],1)
        self.assertGreater(report["coordinate_distance_to_requested_stop_m"]["min"],1000)
        dumped=json.dumps(report)
        for value in ("synthetic-vehicle-only","synthetic-code-only","10.411234"):
            self.assertNotIn(value,dumped)
        self.assertEqual(len(transient),1)
    def test_movement_and_eta(self):
        _,a=probe.forecast_metrics([ROW],101,None,REFS,0)
        _,b=probe.forecast_metrics([dict(ROW,arrivalTime=7,latLng={"lat":10.412234,"lng":-75.5})],101,None,REFS,0)
        result=probe.compare(a,b)
        self.assertEqual(result["matched_unambiguous_vehicle_variant_keys"],1)
        self.assertAlmostEqual(result["coordinate_displacement_m"]["median"],111.2,places=1)
        self.assertEqual(result["arrival_numeric_delta"]["median"],-1)
    def test_duplicates_are_excluded_from_comparison(self):
        _,a=probe.forecast_metrics([ROW,ROW],101,None,REFS,0)
        self.assertEqual(a,{})
    def test_empty_and_malformed(self):
        report,_=probe.forecast_metrics([],101,None,REFS,0)
        self.assertEqual(report["records"],0)
        with self.assertRaises(ValueError):
            probe.forecast_metrics({"rows":[]},101,None,REFS,0)
    def test_epoch_candidates_and_invalid_coordinates(self):
        rows=[dict(ROW,arrivalTime=1700000010),dict(ROW,arrivalTime=1700000010000,latLng={"lat":200,"lng":-75})]
        report,_=probe.forecast_metrics(rows,101,None,REFS,1700000000)
        self.assertEqual(report["arrival_units_candidate"],{"epoch_seconds":1,"epoch_milliseconds":1})
        self.assertEqual(report["epoch_arrival_relative_seconds"]["median"],10)
        self.assertEqual(report["counts"]["coordinate_pairs"],1)

if __name__=="__main__":
    unittest.main()
