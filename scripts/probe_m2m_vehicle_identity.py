#!/usr/bin/env python3
"""Bounded anonymous, aggregate-only M2M vehicle identity research.
No credentials, raw rows, real identifiers or positions saved. No production polling.
"""
import argparse
import collections
import datetime as dt
import csv
import io
import json
import statistics
import time
import zipfile
from pathlib import Path
from probe_m2m_realtime import request, coord, dist, idval, numeric, TZ

# Known active trunk stops with overlapping patterns; no new API paths.
STOPS = [(242099, "Bazurto A1"), (242247, "Chambacu A1"), (242608, "La Castellana B1")]
TIMESTAMP_NAMES = {"timestamp","gpsTimestamp","positionTimestamp","lastUpdate","lastUpdated","positionTime","serverTime","fixTime","dataHora","dataHoraGps","dateTime"}

def release_pairs(path):
    with zipfile.ZipFile(path) as z:
        def rows(n):
            with z.open(n+".txt") as f:
                yield from csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig"))
        trips={r["trip_id"]:(r["route_id"],r["shape_id"]) for r in rows("trips")}
        return {(r["stop_id"],*trips[r["trip_id"]]) for r in rows("stop_times")}

def summary(values):
    return {"n":len(values),"min":round(min(values),1),"median":round(statistics.median(values),1),"max":round(max(values),1)} if values else {"n":0}

def audit(rows_by_stop, pairs):
    """rows_by_stop: list of (stop_id, receipt epoch seconds, list of JSON objects).
    Return aggregates only and an in-memory normalized observation index.
    """
    counts=collections.Counter()
    vehicle_codes=collections.defaultdict(set)
    code_vehicles=collections.defaultdict(set)
    grouped=collections.defaultdict(list)
    timestamp_fields=collections.Counter()
    for stop,receipt,rows in rows_by_stop:
        for r in rows:
            counts["rows"]+=1
            vid,code=idval(r.get("idVeiculo")),idval(r.get("codVehicle"))
            route,variant=idval(r.get("busServiceId")),idval(r.get("patternId"))
            stop_reported=idval(r.get("pointLocationId"))
            c=coord(r.get("latLng"))
            eta=numeric(r.get("arrivalTime"))
            if vid:counts["with_idVeiculo"]+=1
            if code:counts["with_codVehicle"]+=1
            if vid and code:
                vehicle_codes[vid].add(code)
                code_vehicles[code].add(vid)
            if stop_reported==str(stop):counts["requested_stop_matches"]+=1
            valid_pair=(str(stop),route,variant) in pairs
            if valid_pair:counts["release_stop_route_variant_matches"]+=1
            if c and 9.8<c[0]<10.7 and -75.9<c[1]<-75.1:counts["in_region_coordinates"]+=1
            else:c=None
            if eta is not None and eta>=0 and eta.is_integer():counts["nonnegative_integer_eta"]+=1
            for key in TIMESTAMP_NAMES & r.keys():
                if r[key] is not None:timestamp_fields[key]+=1
            if vid and code and c and valid_pair and stop_reported==str(stop):
                grouped[vid].append((str(stop),route,variant,receipt,c,code,eta))
    conflict_ids={v for v,codes in vehicle_codes.items() if len(codes)>1}
    conflict_codes={c for c,ids in code_vehicles.items() if len(ids)>1}
    variant_conflicts=sum(len({(r[1],r[2]) for r in records})>1 for records in grouped.values())
    duplicates=0
    cross_stop_dist=[]
    cross_stop_span=[]
    cross_stop_eta_diff=[]
    usable={}
    for vid,records in grouped.items():
        if vid in conflict_ids or any(r[5] in conflict_codes for r in records):continue
        if len({(r[1],r[2]) for r in records})!=1:continue
        # For cross-stop distances compare each distinct-stop pair only once.
        if len({r[0] for r in records})>1:
            duplicates+=1
            for i,a in enumerate(records):
                for b in records[i+1:]:
                    if a[0]==b[0]:continue
                    cross_stop_dist.append(dist(a[4],b[4]))
                    cross_stop_span.append(abs(a[3]-b[3]))
                    if a[6] is not None and b[6] is not None:cross_stop_eta_diff.append(abs(a[6]-b[6]))
        # Receipt time is NOT GPS fix time. This is only a comparison representative.
        usable[vid]=max(records,key=lambda r:r[3])
    return {"counts":dict(counts),"distinct_internal_ids":len(vehicle_codes),"distinct_public_codes":len(code_vehicles),
            "internal_ids_with_multiple_codes":len(conflict_ids),"public_codes_with_multiple_ids":len(conflict_codes),
            "vehicles_with_variant_conflict":variant_conflicts,"distinct_usable_vehicles":len(usable),
            "vehicles_seen_at_multiple_stops":duplicates,"cross_stop_position_distance_m":summary(cross_stop_dist),
            "cross_stop_receipt_span_seconds":summary(cross_stop_span),"cross_stop_eta_difference_minutes":summary(cross_stop_eta_diff),
            "known_timestamp_fields_present":dict(timestamp_fields)},usable

def compare(a,b):
    common=a.keys() & b.keys()
    consistent=[k for k in common if a[k][1:3]==b[k][1:3]]
    return {"matching_ids":len(common),"matching_id_and_code":sum(a[k][5]==b[k][5] for k in common),
            "matching_id_and_variant":len(consistent),
            "position_displacement_m":summary([dist(a[k][4],b[k][4]) for k in consistent]),
            "receipt_span_seconds":summary([b[k][3]-a[k][3] for k in consistent])}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gtfs",type=Path)
    parser.add_argument("--output",type=Path,default=Path("build/m2m-realtime/identity.json"))
    args=parser.parse_args()
    pairs=release_pairs(args.gtfs)
    report={"method":"Two bounded rounds of three public stop queries, at least five seconds between calls, 60 seconds between rounds; aggregate metrics only",
            "date_colombia":dt.datetime.now(TZ).date().isoformat(),"rounds":[]}
    previous=None
    for i in range(2):
        received=[]
        metadata=[]
        for j,(stop,label) in enumerate(STOPS):
            meta,rows=request(("from_point",stop,None,label),report["date_colombia"])
            metadata.append({**meta,"records":len(rows) if rows is not None else None})
            if rows is None:break
            received.append((stop,dt.datetime.fromisoformat(meta["finished_utc"]).timestamp(),rows))
            if j<len(STOPS)-1:time.sleep(5)
        metrics,index=audit(received,pairs)
        report["rounds"].append({"requests":metadata,"metrics":metrics})
        if previous is not None:report["between_rounds"]=compare(previous,index)
        previous=index
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
        print(json.dumps({"round":i+1,"requests":len(metadata),"metrics":metrics}),flush=True)
        if len(received)!=len(STOPS):raise SystemExit(1)
        if i==0:time.sleep(60)

if __name__=="__main__":
    main()
