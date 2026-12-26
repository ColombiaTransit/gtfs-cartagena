#!/usr/bin/env python3
"""Offline greedy stop/variant crosswalk; theoretical coverage, not live coverage."""
import argparse
import collections
import csv
import hashlib
import io
import json
from pathlib import Path
import zipfile

def select_stops(eligible, variants, redundancy):
    if redundancy < 1:
        raise ValueError("redundancy must be positive")
    needed = {p: redundancy for p in variants}
    selected = []
    remaining = set(eligible)
    while remaining and any(needed.values()):
        def gain(s):
            return sum(needed.get(p, 0) > 0 for p in eligible[s])
        stop = min(remaining, key=lambda s: (-gain(s), s))
        if not gain(stop):
            break
        remaining.remove(stop)
        selected.append(stop)
        for p in eligible[stop] & needed.keys():
            needed[p] = max(0, needed[p] - 1)
    return selected, {p: n for p, n in sorted(needed.items()) if n}

def inventory(path):
    with zipfile.ZipFile(path) as z:
        def read(name):
            with z.open(name + ".txt") as fh:
                return list(csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig")))
        trips = {r["trip_id"]: r for r in read("trips")}
        stops = {r["stop_id"]: r["stop_name"] for r in read("stops")}
        times = collections.defaultdict(list)
        for row in read("stop_times"):
            times[row["trip_id"]].append(row)
    variants = {t["shape_id"] for t in trips.values()}
    eligible = collections.defaultdict(set)
    for tid, rows in times.items():
        # No first/last stops, explicit nonboarding or named alighting stops.
        for r in sorted(rows, key=lambda r: int(r["stop_sequence"]))[1:-1]:
            if r.get("pickup_type") == "1" or "descenso" in stops[r["stop_id"]].casefold():
                continue
            eligible[r["stop_id"]].add(trips[tid]["shape_id"])
    plans = []
    for redundancy in (1, 2, 3):
        selected, unmet = select_stops(eligible, variants, redundancy)
        plans.append({"target_distinct_stops_per_variant":redundancy,
                      "selected_count":len(selected),"unmet":unmet,
                      "selection":[{"stop_id":s,"stop_name":stops[s],"shape_ids":sorted(eligible[s])} for s in selected]})
    return {"method":"Offline greedy set multicover, no live requests; excludes endpoints, alighting-only name and pickup_type=1",
            "release_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
            "eligible_stop_count":len(eligible),"variant_count":len(variants),"plans":plans}

if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("gtfs",type=Path)
    p.add_argument("--output",type=Path,default=Path("build/m2m-realtime/stop-coverage.json"))
    a=p.parse_args()
    out=inventory(a.gtfs)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(out,indent=2,ensure_ascii=False)+"\n")
    print([(x["target_distinct_stops_per_variant"],x["selected_count"],x["unmet"]) for x in out["plans"]])
