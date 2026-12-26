#!/usr/bin/env python3
"""Bounded anonymous forecast feasibility check using public, documented M2M endpoints.
Never persist response rows, vehicle identifiers or individual positions.
"""
import argparse
import collections
import datetime as dt
import json
import math
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo
API = "https://zn5.m2mcontrol.com.br/api/forecast/lines/load"
CLIENT = 1343
TZ = ZoneInfo("America/Bogota")
LIMIT = 3_000_000
# Source: checked-in static stop lists and 2026-12-05 Saturday schedules.
PLAN = [
    ("from_point",242099,None,"Bazurto A1 (T101, X103)"),
    ("from_point",242211,None,"Bazurto A2 (T101, X103)"),
    ("from_point",242247,None,"Chambacu A1 (T101, T102, T103)"),
    ("from_point",242333,None,"Chambacu A2 (T101, T102, T103)"),
    ("from_point",242608,None,"La Castellana B1 (T101, T103)"),
    ("from_point",242544,None,"Villa Grande 1 (A101)"),
    ("variant",242099,20361,"Bazurto A1 / T101 IDA"),
    ("variant",242333,20366,"Chambacu A2 / T103 VUELTA"),
    ("variant",242544,26848,"Villa Grande 1 / A101 circular"),
]
CONTROL = ("departure",None,20361,"T101 IDA scheduled departures")
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
def utc(): return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
def numeric(v):
    if isinstance(v,bool): return None
    if isinstance(v,(int,float)) and math.isfinite(v): return float(v)
    if isinstance(v,str):
        try:
            n=float(v)
            if math.isfinite(n): return n
        except ValueError: pass
    return None

def elapsed_summary(values, digits=1):
    return {"n":len(values),"min":round(min(values),digits),"median":round(statistics.median(values),digits),"max":round(max(values),digits)} if values else {"n":0}
def coord(v):
    if not isinstance(v,dict):return None
    a,b=numeric(v.get("lat")),numeric(v.get("lng"))
    if a is None or b is None or not -90<=a<=90 or not -180<=b<=180:return None
    return (a,b)
def dist(a,b):
    lat1,lat2=map(math.radians,(a[0],b[0]))
    h=math.sin((lat2-lat1)/2)**2+math.cos(lat1)*math.cos(lat2)*math.sin(math.radians(b[1]-a[1])/2)**2
    return 6371000*2*math.asin(math.sqrt(min(1,h)))
def idval(v):
    return str(v) if isinstance(v,(int,str)) and not isinstance(v,bool) and str(v) else None

def forecast_metrics(rows,stop,variant,refs,now):
    if not isinstance(rows,list) or any(not isinstance(r,dict) for r in rows):raise ValueError("unexpected forecast schema")
    fields=collections.Counter(); types=collections.Counter(); units=collections.Counter(); durations=[]; relative_epoch=[]; distances=[]
    counts=collections.Counter(); vehicles=set(); key_records={}; dupe=set()
    for r in rows:
        fields.update(k for k in ("arrivalTime","pointLocationId","busServiceId","patternId","idVeiculo","codVehicle","latLng","acessibilidade","trajetos") if r.get(k) is not None)
        v=r.get("arrivalTime");types[type(v).__name__]+=1;n=numeric(v)
        if n is not None:
            if 946684800000<=n<=4102444800000:units["epoch_milliseconds"]+=1;relative_epoch.append(n/1000-now)
            elif 946684800<=n<=4102444800:units["epoch_seconds"]+=1;relative_epoch.append(n-now)
            else:units["numeric_non_epoch"]+=1;durations.append(n)
        rstop=idval(r.get("pointLocationId"));route=idval(r.get("busServiceId"));pat=idval(r.get("patternId"));vid=idval(r.get("idVeiculo"))
        if vid:vehicles.add(vid)
        if rstop==str(stop):counts["stop_matches_requested"]+=1
        if rstop in refs["stop_coords"]:counts["stop_in_snapshot"]+=1
        if route in refs["route_ids"]:counts["route_in_snapshot"]+=1
        if pat in refs["variant_ids"]:counts["variant_in_snapshot"]+=1
        if refs["variant_to_route"].get(pat)==route and pat and route:counts["variant_route_consistent"]+=1
        if variant is not None and pat==str(variant):counts["variant_matches_requested"]+=1
        c=coord(r.get("latLng"))
        if c:
            counts["coordinate_pairs"]+=1
            if 9.8<c[0]<10.7 and -75.9<c[1]<-75.1:counts["coordinates_in_cartagena_region"]+=1
            if refs["stop_coords"].get(str(stop)):
                delta=dist(c,refs["stop_coords"][str(stop)]);distances.append(delta)
                if delta<=50:counts["coordinates_within_50m_requested_stop"]+=1
        if vid and pat:
            key=(vid,pat)
            if key in key_records:dupe.add(key)
            else:key_records[key]=(c,n)
    for k in dupe:key_records.pop(k,None)
    return {"records":len(rows),"fields_present":dict(fields),"arrival_types":dict(types),"arrival_units_candidate":dict(units),
        "non_epoch_numeric_arrival":elapsed_summary(durations),"epoch_arrival_relative_seconds":elapsed_summary(relative_epoch),
        "counts":dict(counts),"distinct_vehicle_ids":len(vehicles),"coordinate_distance_to_requested_stop_m":elapsed_summary(distances)},key_records

def compare(a,b):
    common=a.keys() & b.keys()
    coords=[dist(a[k][0],b[k][0]) for k in common if a[k][0] and b[k][0]]
    times=[b[k][1]-a[k][1] for k in common if a[k][1] is not None and b[k][1] is not None]
    return {"matched_unambiguous_vehicle_variant_keys":len(common),"coordinate_displacement_m":elapsed_summary(coords),
            "arrival_numeric_delta":elapsed_summary(times)}

def refs(root):
    root=Path(root)
    pts=json.loads((root/"allPoints.json").read_text())
    lines=json.loads((root/"allLines.json").read_text())
    return {"stop_coords":{str(x["id"]):coord(x.get("latLng")) for x in pts},
       "route_ids":{str(x["id"]) for x in lines if not str(x.get("numero","")).startswith("A000")},
       "variant_ids":{str(v["id_migracao"]) for x in lines if not str(x.get("numero","")).startswith("A000") for v in x["trajetos"]},
       "variant_to_route":{str(v["id_migracao"]):str(x["id"]) for x in lines if not str(x.get("numero","")).startswith("A000") for v in x["trajetos"]}}

def request(entry,date):
    kind,stop,var,label=entry
    if kind=="from_point":suffix=f"forecast/lines/fromPoint/{stop}/{CLIENT}"
    elif kind=="variant":suffix=f"all/forecast/{stop}/{var}/{CLIENT}"
    elif kind=="departure":suffix=f"departure/{var}/{CLIENT}?"+urllib.parse.urlencode({"date":date})
    else:raise ValueError("unknown query kind")
    meta={"started_utc":utc(),"kind":kind,"stop_id":stop,"pattern_id":var,"label":label,"path":suffix}
    t=time.monotonic()
    try:
        req=urllib.request.Request(API+"/"+suffix,headers={"Accept":"application/json","User-Agent":"ColombiaTransit-realtime-research/1.0"})
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=25) as r:
            meta["http_status"]=r.status
            meta["content_type"]=r.headers.get_content_type()
            raw=r.read(LIMIT+1)
        meta["body_bytes"]=len(raw)
        if len(raw)>LIMIT:raise ValueError("size bound exceeded")
        rows=json.loads(raw)
        if not isinstance(rows,list) or any(not isinstance(x,dict) for x in rows):raise ValueError("unexpected response structure")
        meta["result"]="ok"
        return meta,rows
    except urllib.error.HTTPError as e:
        meta.update(result="http_error",http_status=e.code)
    except (ValueError,TypeError,KeyError,urllib.error.URLError,OSError) as e:
        meta.update(result="request_error",error_type=type(e).__name__)
    finally:
        meta.update(finished_utc=utc(),elapsed_seconds=round(time.monotonic()-t,2))
    return meta,None

def run(root,output,pause,repeat=False):
    ref=refs(root)
    day=dt.datetime.now(TZ).date().isoformat()
    result={"method":"Direct anonymous GET; bounded; aggregate metrics only; no live identifiers or coordinates retained",
            "source":API,"date_colombia":day,"pause_seconds":pause,"samples":[]}
    previous={}
    # Repeat mode: two samples of two active stops spaced by at least 60 seconds.
    plan=[PLAN[0],PLAN[2],PLAN[0],PLAN[2]] if repeat else [CONTROL]+PLAN
    result["mode"]="repeat" if repeat else "coverage"
    for i,entry in enumerate(plan):
        meta,rows=request(entry,day)
        kind,stop,var,label=entry
        if rows is not None:
            if kind=="departure":
                deps=[str(t) for r in rows for t in (r.get("partidas") or [])]
                meta.update(records=len(rows),scheduled_departures=len(deps),first_departure=deps[0] if deps else None,last_departure=deps[-1] if deps else None)
            else:
                report,records=forecast_metrics(rows,stop,var,ref,time.time());meta.update(report)
                prior=previous.get(stop)
                if prior is not None:
                    prior_kind,prior_started,prior_records=prior
                    meta["same_stop_previous_query_comparison"]=compare(prior_records,records)
                    meta["same_stop_previous_query_comparison"].update(previous_kind=prior_kind,elapsed_start_seconds=(dt.datetime.fromisoformat(meta["started_utc"])-dt.datetime.fromisoformat(prior_started)).total_seconds())
                previous[stop]=(kind,meta["started_utc"],records)
        result["samples"].append(meta)
        p=Path(output);p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n")
        print(json.dumps({k:meta.get(k) for k in ("label","kind","result","http_status","records","scheduled_departures","elapsed_seconds")}),flush=True)
        if rows is None:break
        if i<len(plan)-1:time.sleep(max(60,pause) if repeat and i==1 else pause)
    return result
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--root",default="raw/m2m")
    p.add_argument("--output",default="build/m2m-realtime/metrics.json")
    p.add_argument("--pause",type=int,default=5)
    p.add_argument("--repeat",action="store_true",help="Repeat two stop-level queries after a 60-second pause")
    a=p.parse_args()
    if not 5<=a.pause<=60:p.error("pause 5..60 seconds")
    result=run(a.root,a.output,a.pause,a.repeat)
    if any(s["result"]!="ok" for s in result["samples"]):raise SystemExit(1)
