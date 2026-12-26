import datetime as dt
import json
from pathlib import Path
import unittest

from scripts.research_service_alerts import build_feed, instant

try:
    from google.transit import gtfs_realtime_pb2 as pb
except ImportError:
    pb = None

ROOT = Path(__file__).resolve().parents[1]
NOTICES = json.loads((ROOT / "docs/realtime-alerts-sample-2026-12-26.json").read_text())
ROUTES = dict(zip("T101 T103 X101 X102 X103 X104 X105 X106 T102 C001 A111 C017 C018 A102 T100E".split(),
                  "9905 9907 9910 9908 9909 9911 9912 9913 9906 9902 9899 9923 10009 9892 9904".split()))
COVERAGE = (dt.date(2026, 12, 23), dt.date(2027, 6, 23))


@unittest.skipIf(pb is None, "optional gtfs-realtime-bindings not installed")
class ServiceAlertsTest(unittest.TestCase):
    def feed(self, stamp, replay=True, notices=NOTICES):
        return build_feed(notices, ROUTES, "transcaribe", stamp, COVERAGE, replay)

    def test_ironman_roundtrip(self):
        f = self.feed("2026-11-29T05:30:00")
        f = pb.FeedMessage.FromString(f.SerializeToString())
        self.assertEqual(len(f.entity), 3)
        ids = {x.route_id for e in f.entity for x in e.alert.informed_entity}
        self.assertEqual(ids, set(ROUTES[c] for c in "T101 T103 X101 X102 X103 X104 X105 X106 T102 C001".split()))
        self.assertTrue(all(e.alert.effect == pb.Alert.DETOUR for e in f.entity))
        self.assertEqual(f.entity[0].alert.active_period[0].start, int(instant("2026-11-29T10:30:00+00:00").timestamp()))
        self.assertTrue(all(e.alert.url.translation[0].text.startswith("https://transcaribe.gov.co/") for e in f.entity))

    def test_expiry_and_start(self):
        for stamp in ("2026-11-29T05:29:59", "2026-11-29T12:00:00", "2026-12-26T12:00:00"):
            self.assertEqual(len(self.feed(stamp).entity), 0)

    def test_valid_static_feed_now_empty(self):
        self.assertEqual(len(self.feed("2026-12-26T12:00:00", False).entity), 0)

    def test_no_historical_export_without_explicit_replay(self):
        with self.assertRaises(ValueError):
            self.feed("2026-11-29T06:00:00", False)

    def test_civic_route_scope(self):
        f = self.feed("2026-11-12T12:00:00")
        self.assertEqual(len(f.entity), 2)
        cancelled = next(e.alert for e in f.entity if e.alert.effect == pb.Alert.NO_SERVICE)
        self.assertEqual({x.route_id for x in cancelled.informed_entity}, {"9899", "9923", "10009"})
        self.assertNotIn("9913", {x.route_id for e in f.entity for x in e.alert.informed_entity})

    def test_unknown_and_variant_rejected(self):
        for code in ("X106-ext", "C016", "EXTRA", "ALL"):
            with self.assertRaises(ValueError):
                self.feed("2026-11-29T06:00:00", notices=[dict(NOTICES[0], routes=["T101", code])])

    def test_duplicate_rejected(self):
        with self.assertRaises(ValueError):
            self.feed("2026-11-29T06:00:00", notices=[NOTICES[0], NOTICES[0]])

    def test_agency_selector(self):
        f = self.feed("2026-11-29T06:00:00", notices=[dict(NOTICES[0], routes=["ALL"])])
        self.assertEqual(f.entity[0].alert.informed_entity[0].agency_id, "transcaribe")

    def test_timezone(self):
        self.assertEqual(instant("2026-11-29T05:30:00"), instant("2026-11-29T10:30:00Z"))


if __name__ == "__main__":
    unittest.main()
