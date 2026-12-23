"""Checks on the built feed (build/gtfs): run scripts/build_gtfs.py first."""
import csv
import sys
import unittest
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import gtfs_calendar  # noqa: E402
import names  # noqa: E402


def rows(path):
    with (ROOT / path).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def seconds(t):
    h, m, s = map(int, t.split(":"))
    return h * 3600 + m * 60 + s


class Feed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.f = {n: rows(f"build/gtfs/{n}.txt") for n in ("routes", "trips", "stops", "stop_times", "calendar", "calendar_dates")}
        cls.number = {r["route_id"]: r["route_short_name"] for r in cls.f["routes"]}

    def test_routes(self):
        self.assertEqual(len(self.f["routes"]), 24)
        self.assertEqual(len(set(self.number.values())), 24)

    def test_every_route_runs_on_working_days(self):
        n = Counter((self.number[t["route_id"]], t["service_id"]) for t in self.f["trips"])
        for route in self.number.values():
            self.assertGreaterEqual(n[route, "weekday"], 10, route)
        for route in ("A111", "C017", "C018"):
            self.assertEqual(n[route, "saturday"] + n[route, "sunday"], 0, route)
        for route in ("A102", "T100E"):
            self.assertEqual(n[route, "sunday"], 0, route)

    def test_number_of_trips(self):
        n = Counter(t["service_id"] for t in self.f["trips"])
        self.assertGreater(n["weekday"], 5000)
        self.assertGreater(n["weekday"], n["saturday"])
        self.assertGreater(n["saturday"], n["sunday"])
        self.assertGreater(n["sunday"], 2000)

    def test_times_do_not_go_back(self):
        last = {}
        for s in self.f["stop_times"]:
            a, d = seconds(s["arrival_time"]), seconds(s["departure_time"])
            self.assertLessEqual(a, d)
            if s["trip_id"] in last:
                self.assertGreaterEqual(a, last[s["trip_id"]], s["trip_id"])
            last[s["trip_id"]] = d

    def test_round_trip_times(self):
        """The two directions together take as long as in the study of 2021."""
        end = {s["trip_id"]: seconds(s["arrival_time"]) for s in self.f["stop_times"]}
        start = {s["trip_id"]: seconds(s["departure_time"]) for s in self.f["stop_times"] if s["stop_sequence"] == "1"}
        shapes = defaultdict(dict)
        for t in self.f["trips"]:
            if t["shape_id"] != "20419":
                shapes[self.number[t["route_id"]]][t["shape_id"]] = (end[t["trip_id"]] - start[t["trip_id"]]) / 60
        for r in rows("data/cycle_times.csv"):
            self.assertAlmostEqual(sum(shapes[r["route"]].values()), float(r["round_trip_min"]), delta=0.2, msg=r["route"])

    def test_references(self):
        stops = {s["stop_id"] for s in self.f["stops"]}
        self.assertEqual(len(stops), len(self.f["stops"]))
        self.assertLessEqual({s["stop_id"] for s in self.f["stop_times"]}, stops)
        self.assertEqual({t["trip_id"] for t in self.f["trips"]}, {s["trip_id"] for s in self.f["stop_times"]})

    def test_no_double_departures(self):
        self.assertEqual([t["trip_id"] for t in self.f["trips"] if t["trip_id"].count("_") != 2], [])

    def test_names(self):
        for s in self.f["stops"]:
            self.assertNotRegex(s["stop_name"], r"\*| Vuelta$|  | De |^\s*$")
        for t in self.f["trips"]:
            self.assertTrue(t["trip_headsign"])

    def test_headsigns_belong_to_the_right_route(self):
        route = {t["shape_id"]: self.number[t["route_id"]] for t in self.f["trips"]}
        for h in rows("data/headsigns.csv"):
            self.assertEqual(route.get(h["shape_id"]), h["route"], h)

    def test_directions(self):
        ways = defaultdict(set)
        for t in self.f["trips"]:
            ways[self.number[t["route_id"]]].add(t["direction_id"])
        self.assertEqual({r for r, d in ways.items() if len(d) == 1}, {"A101", "A111", "C017"})


class Calendar(unittest.TestCase):
    def test_holiday_runs_as_sunday(self):
        got = {(r["service_id"], r["date"], r["exception_type"]) for r in gtfs_calendar.calendar_date_rows(date(2026, 12, 23), date(2027, 1, 31))}
        self.assertEqual(got, {(s, d, e) for d in ("20261225", "20270101", "20270111") for s, e in (("weekday", 2), ("sunday", 1))})

    def test_recent_days(self):
        self.assertEqual(gtfs_calendar.recent(date(2026, 12, 9)), [date(2026, 12, 5), date(2026, 12, 6), date(2026, 12, 7)])


class Names(unittest.TestCase):
    def test_clean(self):
        known = frozenset({"Colegio INEM"})
        for raw, good in {"Parque De La Marina": "Parque de la Marina", "Boston*": "Boston", "Colegio INEM V": "Colegio INEM",
                          "Farmacenter V": "Farmacenter V", "Clinica Blas De Lezo": "Clínica Blas de Lezo",
                          "Tenaris Vuelta": "Tenaris", "La Popa": "La Popa"}.items():
            self.assertEqual(names.clean(raw, known), good)


if __name__ == "__main__":
    unittest.main()
