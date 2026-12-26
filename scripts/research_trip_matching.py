#!/usr/bin/env python3
"""Offline Transcaribe GTFS trip matching research (no network, no live data).
An ETA in minutes is a hypothesis; a unique candidate is not verified identity.
"""
import argparse
import bisect
import collections
import csv
import datetime as dt
import hashlib
import functools
import io
import json
import zipfile
from pathlib import Path
from zoneinfo import ZoneInfo
from dataclasses import dataclass

TZ = ZoneInfo("America/Bogota")
WEEK = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

def seconds(value):
    h, m, s = map(int, value.split(":"))
    return h * 3600 + m * 60 + s

def date(value):
    return dt.datetime.strptime(value, "%Y%m%d").date()

def midnight(day):
    return dt.datetime.combine(day, dt.time(), TZ)

@dataclass(frozen=True)
class Observation:
    route_id: str
    shape_id: str
    stop_id: str
    observed_at: dt.datetime
    eta_minutes: float

    def predicted_at(self):
        if self.observed_at.utcoffset() is None or not 0 <= self.eta_minutes <= 120:
            raise ValueError("Observations require timezone-aware retrieval time and ETA 0–120 minutes")
        return self.observed_at.astimezone(TZ) + dt.timedelta(minutes=self.eta_minutes)

class StaticIndex:
    def __init__(self, path):
        with zipfile.ZipFile(path) as z:
            def read(name):
                if name + ".txt" not in z.namelist():
                    return []
                with z.open(name + ".txt") as fh:
                    return list(csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig")))
            self.routes = {r["route_id"]: r for r in read("routes")}
            self.stops = {r["stop_id"]: r for r in read("stops")}
            self.trips = {r["trip_id"]: r for r in read("trips")}
            self.calendar = {r["service_id"]: r for r in read("calendar")}
            self.exceptions = collections.defaultdict(dict)
            for r in read("calendar_dates"):
                self.exceptions[date(r["date"])][r["service_id"]] = r["exception_type"]
            self.stop_times = collections.defaultdict(list)
            events = collections.defaultdict(list)
            self.max_seconds = 0
            for r in read("stop_times"):
                trip = self.trips[r["trip_id"]]
                if r["stop_id"] not in self.stops:
                    raise ValueError("Unknown GTFS stop")
                sec = seconds(r["arrival_time"])
                seq = int(r["stop_sequence"])
                self.max_seconds = max(self.max_seconds, sec)
                self.stop_times[r["trip_id"]].append((seq, r["stop_id"], sec))
                key = (trip["route_id"], trip["shape_id"], r["stop_id"], trip["service_id"])
                events[key].append((sec, r["trip_id"], seq))
        self.events = {}
        for key, rows in events.items():
            ordered = sorted(rows)
            self.events[key] = ([r[0] for r in ordered], ordered)
        for rows in self.stop_times.values():
            rows.sort()

    @functools.lru_cache(maxsize=400)
    def services(self, day):
        active = {sid for sid, row in self.calendar.items()
                  if date(row["start_date"]) <= day <= date(row["end_date"])
                  and row[WEEK[day.weekday()]] == "1"}
        for sid, action in self.exceptions.get(day, {}).items():
            if action == "1":
                active.add(sid)
            elif action == "2":
                active.discard(sid)
        return frozenset(active)

    def candidates(self, obs, tolerance_seconds):
        """Map (trip_id, service_date) to all feasible stop_sequences."""
        if not 0 <= tolerance_seconds <= 3600:
            raise ValueError("Tolerance must be 0–3600 seconds")
        target = obs.predicted_at()
        lo = target - dt.timedelta(seconds=tolerance_seconds)
        hi = target + dt.timedelta(seconds=tolerance_seconds)
        # GTFS times may exceed 24:00:00; look back by the actual maximum.
        day = lo.date() - dt.timedelta(days=self.max_seconds // 86400)
        result = collections.defaultdict(set)
        while day <= hi.date():
            lower = (lo - midnight(day)).total_seconds()
            upper = (hi - midnight(day)).total_seconds()
            for service in self.services(day):
                key = (obs.route_id, obs.shape_id, obs.stop_id, service)
                entry = self.events.get(key)
                if entry is None:
                    continue
                times, rows = entry
                for _, trip, seq in rows[bisect.bisect_left(times, lower):bisect.bisect_right(times, upper)]:
                    result[(trip, day)].add(seq)
            day += dt.timedelta(days=1)
        return dict(result)

    def match(self, observations, tolerance_seconds):
        """Intersect observations known to be for the same vehicle and variant.
        Reject inconsistent or ambiguous input. Never force a nearest trip.
        """
        if not observations:
            raise ValueError("At least one observation required")
        if len({(o.route_id, o.shape_id) for o in observations}) != 1:
            return {"status": "inconsistent_variant", "candidate_count": 0}
        matches = [self.candidates(o, tolerance_seconds) for o in observations]
        keys = set(matches[0]).intersection(*(set(m) for m in matches[1:]))
        result = {"status": "none" if not keys else "ambiguous", "candidate_count": len(keys)}
        if len(keys) == 1:
            trip, day = next(iter(keys))
            if any(len(m[(trip, day)]) != 1 for m in matches):
                result["status"] = "ambiguous_stop_sequence"
            else:
                result.update(status="unique_candidate", trip_id=trip,
                              service_date=day.isoformat(),
                              stop_sequences=[next(iter(m[(trip, day)])) for m in matches])
        return result

def source_joins(index, root):
    root = Path(root)
    lines = json.loads((root / "allLines.json").read_text())
    points = json.loads((root / "allPoints.json").read_text())
    route_ids = {str(r["id"]) for r in lines if not str(r.get("numero", "")).startswith("A000")}
    variants = {(str(r["id"]), str(v["id_migracao"])) for r in lines
                if str(r["id"]) in route_ids for v in r["trajetos"]}
    actual = {(r["route_id"], r["shape_id"]) for r in index.trips.values()}
    point_ids = {str(r["id"]) for r in points}
    scheduled_stops = {r[1] for rows in index.stop_times.values() for r in rows}
    return {"source_routes": len(route_ids), "source_routes_in_gtfs": len(route_ids & index.routes.keys()),
            "source_route_variants": len(variants), "source_route_variants_in_gtfs": len(variants & actual),
            "gtfs_route_variants": len(actual), "gtfs_route_variants_in_source": len(variants & actual),
            "source_points": len(point_ids), "source_points_in_gtfs": len(point_ids & index.stops.keys()),
            "gtfs_scheduled_stop_ids": len(scheduled_stops), "gtfs_scheduled_stop_ids_in_allPoints": len(scheduled_stops & point_ids)}

def benchmark(index, day, delays=(-8,-3,0,3,8), tolerances=(2,5,10)):
    """Synthetic arrivals uniformly shifted from published scheduled times.
    No vehicle IDs or actual live observations used. Three observations at
    representative early/middle/late stop occurrences of the same known trip.
    """
    services = index.services(day)
    counters = {(delay,tol,n): collections.Counter() for delay in delays for tol in tolerances for n in (1,3)}
    tested = 0
    for tid, trip in index.trips.items():
        if trip["service_id"] not in services:
            continue
        rows = index.stop_times[tid]
        if len(rows) < 3:
            continue
        # Avoid selecting the same occurrence twice.
        chosen = [rows[len(rows)//4], rows[len(rows)//2], rows[3*len(rows)//4]]
        if len({r[0] for r in chosen}) != 3:
            continue
        tested += 1
        for delay in delays:
            obs = [Observation(trip["route_id"],trip["shape_id"],stop,
                   midnight(day)+dt.timedelta(seconds=sec,minutes=delay-5),5) for _,stop,sec in chosen]
            for tol in tolerances:
                for n, subset in ((1,obs[1:2]),(3,obs)):
                    result = index.match(subset,tol*60)
                    status = result["status"]
                    if status == "unique_candidate":
                        status = "unique_correct" if (result["trip_id"] == tid and result["service_date"] == day.isoformat()) else "unique_wrong"
                    counters[(delay,tol,n)][status] += 1
    return {"service_date":day.isoformat(),"active_services":sorted(services),"eligible_trips":tested,
            "scenarios":[{"synthetic_delay_minutes":delay,"tolerance_minutes":tol,"observations":n,**dict(count)}
                         for (delay,tol,n),count in counters.items()]}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gtfs",type=Path)
    parser.add_argument("--root",default="raw/m2m")
    parser.add_argument("--dates",nargs="+",default=["2026-12-26","2026-12-28","2026-12-25"])
    parser.add_argument("--output",type=Path,default=Path("build/m2m-realtime/trip-matching.json"))
    args=parser.parse_args()
    idx=StaticIndex(args.gtfs)
    report={"method":"Offline static join and synthetic schedule-delay benchmark (not live matching)",
            "gtfs_file":args.gtfs.name,"gtfs_sha256":hashlib.sha256(args.gtfs.read_bytes()).hexdigest(),
            "static_counts":{"routes":len(idx.routes),"trips":len(idx.trips),
                             "stop_times":sum(map(len,idx.stop_times.values())),"stops":len(idx.stops)},
            "source_joins":source_joins(idx,args.root),
            "benchmarks":[benchmark(idx,dt.date.fromisoformat(d)) for d in args.dates]}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k!="benchmarks"},indent=2))
    for b in report["benchmarks"]:
        print(b["service_date"],b["active_services"],b["eligible_trips"])

if __name__=="__main__":
    main()
