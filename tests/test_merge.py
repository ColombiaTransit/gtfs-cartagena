"""The merged feed: shared stops, fares, clashes and calendars (scripts/merge_feeds.py)."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import merge_feeds as m


def feed(route, agency, stops, end):
    days = {"weekday": "1111100", "saturday": "0000010", "sunday": "0000001"}
    names = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    trip = f"{route}-weekday"
    return {
        "agency": [{"agency_id": agency}],
        "routes": [{"route_id": route, "agency_id": agency}],
        "stops": [{"stop_id": s, "stop_name": f"{agency} {s}", "stop_lat": lat, "stop_lon": "-75.5"} for s, lat in stops],
        "trips": [{"trip_id": trip, "route_id": route, "service_id": "weekday", "shape_id": route}],
        "stop_times": [{"trip_id": trip, "stop_id": s, "stop_sequence": str(i)} for i, (s, _) in enumerate(stops)],
        "shapes": [{"shape_id": route, "shape_pt_sequence": "1"}],
        "calendar": [{"service_id": s, "start_date": "20261223", "end_date": end, **dict(zip(names, v))} for s, v in days.items()],
        "calendar_dates": [{"service_id": "sunday", "date": d, "exception_type": "1"} for d in ("20261225", "20270501") if d <= end],
        "attributions": [{"attribution_id": agency}],
        "feed_info": [{"feed_start_date": "20261223", "feed_end_date": end}],
        "fare_media": [{"fare_media_id": agency}],
        "fare_products": [{"fare_product_id": agency, "fare_media_id": agency}],
        "fare_leg_rules": [{"leg_group_id": agency, "fare_product_id": agency}],
    }


class MergeTests(unittest.TestCase):
    def setUp(self):
        self.t = feed("9891", "transcaribe", [("1", "10.4"), ("2", "10.45")], "20270623")
        self.t.update(rider_categories=[{"rider_category_id": "general"}], fare_transfer_rules=[{"from_leg_group_id": "transcaribe"}])
        self.u = feed("15", "TPC", [("1", "10.4001"), ("U0001", "10.42")], "20270322")
        self.u.update(frequencies=[{"trip_id": "15-weekday", "start_time": "05:00:00"}], networks=[{"network_id": "urbana"}],
                      route_networks=[{"network_id": "urbana", "route_id": "15"}])
        self.u["fare_leg_rules"][0]["network_id"] = "urbana"

    def test_shared_stop_is_one_stop_with_the_data_of_transcaribe(self):
        out, shared = m.merge(self.t, self.u)
        self.assertEqual(shared, {"1"})
        self.assertEqual([s["stop_id"] for s in out["stops"]], ["1", "2", "U0001"])
        self.assertEqual(out["stops"][0]["stop_name"], "transcaribe 1")
        self.assertEqual({r["trip_id"] for r in out["stop_times"] if r["stop_id"] == "1"}, {"9891-weekday", "15-weekday"})

    def test_the_fare_of_transcaribe_holds_only_for_transcaribe(self):
        out, _ = m.merge(self.t, self.u)
        self.assertEqual({r["fare_product_id"]: r["network_id"] for r in out["fare_leg_rules"]}, {"transcaribe": "sitm", "TPC": "urbana"})
        self.assertEqual({r["route_id"]: r["network_id"] for r in out["route_networks"]}, {"9891": "sitm", "15": "urbana"})

    def test_merged_feed_has_the_shorter_calendar(self):
        out, _ = m.merge(self.t, self.u)
        self.assertEqual({c["end_date"] for c in out["calendar"]}, {"20270322"})
        self.assertEqual(out["feed_info"][0]["feed_end_date"], "20270322")
        self.assertEqual([d["date"] for d in out["calendar_dates"]], ["20261225"])

    def test_a_stop_that_moved_is_not_shared(self):
        self.u["stops"][0]["stop_lat"] = "10.41"
        out, shared = m.merge(self.t, self.u)
        self.assertFalse(shared)
        self.assertIn("urbana_1", {s["stop_id"] for s in out["stops"]})

    def test_differences_are_refused(self):
        for change in (lambda u: u["routes"][0].update(route_id="9891"), lambda u: u["calendar_dates"].clear(),
                       lambda u: u["calendar"][0].update(saturday="1"), lambda u: u.update(pathways=[]),
                       lambda u: u["route_networks"].clear()):
            other = copy.deepcopy(self.u)
            change(other)
            with self.assertRaises(ValueError):
                m.merge(copy.deepcopy(self.t), other)


if __name__ == "__main__":
    unittest.main()
