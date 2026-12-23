#!/usr/bin/env python3
"""
Build the static GTFS feed for Transcaribe from the API snapshot (raw/m2m/),
the GraphHopper running times (data/running_times.csv) and the holiday
calendar. See docs/gtfs-design.md for the model and the identifiers.

Usage: python scripts/build_gtfs.py [--start YYYY-MM-DD] [--end YYYY-MM-DD]  (default: today in Bogotá + 182 days)
Writes build/gtfs/*.txt and build/transcaribe-gtfs.zip.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtfs_calendar  # noqa: E402
import names  # noqa: E402
from match_stops import Line, latlon, norm, xy  # noqa: E402
from running_times import orient, positions  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
M2M = ROOT / "raw" / "m2m"
BUILD = ROOT / "build"
OUT = BUILD / "gtfs"

EXCLUDE = ("A000",)                    # test lines
OUTBOUND_ONLY = {20419}                # X106 to the Gobernación: leaves the centre, like the VUELTA of X106
DWELL_STREET = 20                      # s at a street stop
DWELL_STATION = 30                     # s at a trunk station platform
FARE_GENERAL = 3900                    # COP, since 23 Jan 2026
TRANSFER_WINDOW_S = 90 * 60             # free transfers within 90 minutes
FARE_REDUCED = 2900                    # COP, tarifa diferencial since May 2026
FALLBACK_KMH = 20                      # where GraphHopper has nothing usable
ROUTE_TYPES = {"T": ("Troncal", "E4572E"), "X": ("Pretroncal", "2E86AB"),
               "A": ("Alimentadora", "2D7246"), "C": ("Complementaria", "00A6A6")}
CODE = re.compile(r"^(?P<base>.*?)\s+(?P<code>[A-F]\d|desc)$", re.I)


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def hms(sec: float) -> str:
    s = int(round(sec))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def write(name: str, rows: list[dict], fields: list[str] | None = None) -> None:
    fields = fields or list(rows[0])
    with (OUT / name).open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def stations_from_repo() -> dict[str, dict]:
    """Trunk stations (name, position) from data/stops.csv, keyed by normalised name."""
    out = {}
    path = ROOT / "data" / "stops.csv"
    for r in csv.DictReader(path.open(encoding="utf-8")) if path.exists() else []:
        if r["location_type"] == "1":
            out[norm(r["stop_name"])] = {"id": r["stop_id"], "name": r["stop_name"],
                                         "lat": float(r["stop_lat"]), "lon": float(r["stop_lon"])}
    # names the API uses for them
    for alias, target in {"delicias": "las delicias", "chambacu": "chambacu", "los angeles": "los angeles",
                          "maria auxiliadora": "maria auxiliadora", "republica del libano": "republica del libano",
                          "transferencia santa lucia": "santa lucia"}.items():
        if target in out:
            out.setdefault(alias, out[target])
    return out


def sample_dates() -> dict[str, list[str]]:
    """Dates in the snapshot per service day type, newest first. The newest is used, the
    others are only compared with it. Public holidays are left out: the API still shows
    some routes on them that do not run."""
    out = {svc: [] for svc in gtfs_calendar.SERVICES}
    for path in sorted((M2M / "departure").iterdir(), reverse=True):
        day = date.fromisoformat(path.name)
        if not gtfs_calendar.festivos(day, day):
            out[gtfs_calendar.service_of(day)].append(path.name)
    return out


def time_factors(variants: list[dict]) -> dict[str, float]:
    """How much longer a trip takes than GraphHopper says, per route number. From the round
    trip times in data/cycle_times.csv, mostly the Transcaribe study of 2021; the median of those
    for the routes that are not in it. GraphHopper knows no traffic, lights or queues."""
    with (ROOT / "data" / "cycle_times.csv").open(encoding="utf-8", newline="") as fh:
        cycle = {r["route"]: float(r["round_trip_min"]) * 60 for r in csv.DictReader(fh)}
    ours = Counter()
    for v in variants:
        if v["vid"] not in OUTBOUND_ONLY:
            ours[v["line"]["numero"]] += v["offsets"][-1][0]
    out = {n: cycle[n] / t for n, t in ours.items() if n in cycle}
    middle = statistics.median(out.values())
    return {n: out.get(n, middle) for n in ours}


def station_of(name: str, stations: dict) -> tuple[dict, str] | None:
    m = CODE.match(name.strip())
    base, code = (m["base"], m["code"].upper() if m["code"].lower() != "desc" else "DESC") if m else (name.strip(), "")
    st = stations.get(norm(base))
    return (st, code) if st else None


def main() -> int:
    ap = argparse.ArgumentParser()
    today = datetime.now(ZoneInfo("America/Bogota")).date()
    ap.add_argument("--start", default=today.isoformat())
    ap.add_argument("--end", default=None, help="default: START + 182 days")
    args = ap.parse_args()
    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end) if args.end else start + timedelta(days=182)
    samples = sample_dates()
    with (ROOT / "data" / "headsigns.csv").open(encoding="utf-8", newline="") as fh:
        headsigns = {r["shape_id"]: r["headsign"] for r in csv.DictReader(fh)}
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob("*.txt"):
        f.unlink()

    lines = [l for l in read_json(M2M / "allLines.json") if not str(l["numero"]).startswith(EXCLUDE)]
    points = {p["id"]: p for p in read_json(M2M / "allPoints.json")}
    patterns = {}
    for l in lines:
        for p in read_json(M2M / "pattern" / f"{l['id']}.json"):
            patterns[p["id"]] = p
    stations = stations_from_repo()

    # open-data names of the first/last stop per route and direction, for terminals
    od_ends = {}
    sp = ROOT / "data" / "stop_positions.csv"
    if sp.exists():
        rows = list(csv.DictReader(sp.open(encoding="utf-8")))
        for r in rows:
            od_ends.setdefault((r["route"], r["direction"], "first"), r["name"])
            od_ends[(r["route"], r["direction"], "last")] = r["name"]

    # running times per variant and leg
    legs = defaultdict(dict)
    for r in csv.DictReader((ROOT / "data" / "running_times.csv").open(encoding="utf-8")):
        legs[int(r["variant"])][int(r["seq"])] = r

    def direction(nome: str) -> str:
        n = nome.upper()
        return "VUELTA" if "VUELTA" in n else "CIRCULAR" if "CIRCULAR" in n else "IDA"

    # ---------------------------------------------------------------- variants
    variants = []
    terminal_names: dict[int, Counter] = defaultdict(Counter)
    terminal_pts: dict[int, list] = defaultdict(list)
    for l in lines:
        for t in l["trajetos"]:
            vid = t["id_migracao"]
            pat = patterns.get(vid)
            bus = read_json(M2M / "bustop" / f"{vid}.json")
            if not pat or len(pat["polyLine"]) < 2:
                print(f"skip {l['numero']} {vid}: no geometry", file=sys.stderr)
                continue
            raw = [(p["lat"], p["lng"]) for p in pat["polyLine"]]
            raw = [(round(la, 7), round(lo, 7)) for la, lo in raw]
            raw = [p for i, p in enumerate(raw) if i == 0 or p != raw[i - 1]]   # drop repeated points
            pts, _ = orient(raw, bus)
            dirn = direction(t["nome"])
            s_id, e_id = t["startPoint"]["id_migracao"], t["endPoint"]["id_migracao"]
            terminal_pts[s_id].append(pts[0])
            terminal_pts[e_id].append(pts[-1])
            if pat.get("type"):
                terminal_names[e_id][pat["type"].strip()] += 2
            for key, tid in (("first", s_id), ("last", e_id)):
                n = od_ends.get((l["numero"], dirn, key))
                if n:
                    terminal_names[tid][n] += 1
            variants.append({"line": l, "t": t, "vid": vid, "pts": pts, "bus": bus, "dir": dirn,
                             "headsign": pat.get("type", "").strip()})

    # ---------------------------------------------------------------- stops
    stops: dict[str, dict] = {}
    parents: dict[str, dict] = {}

    def add_stop(sid: int, name: str, lat: float, lon: float):
        key = str(sid)
        if key in stops:
            return
        row = {"stop_id": key, "stop_code": key, "stop_name": name.strip(), "stop_lat": round(lat, 7),
               "stop_lon": round(lon, 7), "location_type": 0, "parent_station": "", "platform_code": ""}
        st = station_of(name, stations)
        if st:
            station, code = st
            parents.setdefault(station["id"], {"stop_id": station["id"], "stop_code": "", "stop_name": station["name"],
                                               "stop_lat": round(station["lat"], 7), "stop_lon": round(station["lon"], 7),
                                               "location_type": 1, "parent_station": "", "platform_code": ""})
            row.update(parent_station=station["id"], platform_code="" if code == "DESC" else code,
                       stop_name=f"{station['name']} {code}".strip() if code != "DESC" else f"{station['name']} (descenso)")
        stops[key] = row

    for v in variants:
        for b in v["bus"]:
            p = points.get(b["id"], {"latLng": b["latLng"], "name": b["name"]})
            add_stop(b["id"], p["name"], p["latLng"]["lat"], p["latLng"]["lng"])
    # start/end points: from the nearby-stops endpoint (raw/m2m/terminals.json) when
    # fetched; else the end of the geometry and a name from the destination/open data
    tpath = M2M / "terminals.json"
    terminals = {s["id"]: s for s in read_json(tpath)} if tpath.exists() else {}
    for tid, pts in terminal_pts.items():
        if tid in terminals:
            t = terminals[tid]
            add_stop(tid, t["name"], t["latLng"]["lat"], t["latLng"]["lng"])
            continue
        name = terminal_names[tid].most_common(1)[0][0] if terminal_names[tid] else f"Terminal {tid}"
        lat = statistics.median(p[0] for p in pts)
        lon = statistics.median(p[1] for p in pts)
        print(f"terminal {tid} ({name}) not in terminals.json: end of the geometry", file=sys.stderr)
        add_stop(tid, name, lat, lon)

    raw_names = frozenset(s["stop_name"] for s in stops.values())
    for s in stops.values():
        if not s["parent_station"]:
            s["stop_name"] = names.clean(s["stop_name"], raw_names)

    # ---------------------------------------------------------------- routes, shapes, trips, stop_times
    routes, shapes, trips, stop_times, attributions = [], [], [], [], []
    seen_routes = set()
    departures = {svc: {} for svc in samples}
    for v in variants:
        for svc, ds in samples.items():
            got = []
            for d in ds:
                path = M2M / "departure" / d / f"{v['vid']}.json"
                j = read_json(path) if path.exists() else []
                got.append(tuple(j[0].get("partidas", [])) if j else ())
            if len(set(got)) > 1:
                print(f"warning: {v['line']['numero']} {v['vid']} {svc} differs between {ds}", file=sys.stderr)
            departures[svc][v["vid"]] = list(got[0])

    for v in variants:
        l, t, vid = v["line"], v["t"], v["vid"]
        rid = str(l["id"])
        if rid not in seen_routes:
            seen_routes.add(rid)
            kind, colour = ROUTE_TYPES.get(l["numero"][0], ("", "666666"))
            long_name = re.sub(rf"^{re.escape(l['numero'])}\s*", "", l["name"]).strip().title()
            long_name = " - ".join(names.clean(x) for x in re.split(r"\s*-\s*", long_name))
            if l["numero"].endswith("E"):
                long_name += " (expreso)"
            routes.append({"route_id": rid, "agency_id": "transcaribe", "route_short_name": l["numero"],
                           "route_long_name": long_name, "route_desc": kind, "route_type": 3,
                           "route_color": colour, "route_text_color": "FFFFFF"})
            for e in l.get("empresas", []):
                attributions.append({"attribution_id": f"{rid}_{e['id']}", "route_id": rid,
                                     "organization_name": e["nome"].strip(), "is_operator": 1})

        line = Line([xy(*p) for p in v["pts"]])
        cum = [0.0]
        for a, b in zip(line.pts, line.pts[1:]):
            cum.append(cum[-1] + ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5)
        for i, (la, lo) in enumerate(v["pts"]):
            shapes.append({"shape_id": str(vid), "shape_pt_lat": round(la, 7), "shape_pt_lon": round(lo, 7),
                           "shape_pt_sequence": i, "shape_dist_traveled": round(cum[i], 1)})

        seq_stops = ([{"id": t["startPoint"]["id_migracao"], "lat": v["pts"][0][0], "lon": v["pts"][0][1]}]
                     + [{"id": b["id"], "lat": b["latLng"]["lat"], "lon": b["latLng"]["lng"]} for b in v["bus"]]
                     + [{"id": t["endPoint"]["id_migracao"], "lat": v["pts"][-1][0], "lon": v["pts"][-1][1]}])
        pos = positions(line, seq_stops)
        for i in range(1, len(pos)):                 # strictly increasing along the shape
            pos[i] = max(pos[i], pos[i - 1] + 1)

        # running time per leg: GraphHopper where it followed the line, else the line at the
        # variant's median GraphHopper speed (or FALLBACK_KMH)
        vl = legs.get(vid, {})
        ok = [r for r in vl.values() if not r["check"] and r["gh_time_s"] and float(r["gh_time_s"]) > 0
              and float(r["shape_dist_m"]) > 50]
        speed = statistics.median(float(r["gh_dist_m"]) / float(r["gh_time_s"]) for r in ok) if ok else FALLBACK_KMH / 3.6
        offsets, t_now = [], 0.0
        for i, s in enumerate(seq_stops):
            if i:
                r = vl.get(i)
                d = pos[i] - pos[i - 1]
                run = float(r["gh_time_s"]) if r and not r["check"] and r["gh_time_s"] else d / speed
                t_now += run
            arr = t_now
            st = stops[str(s["id"])]
            dwell = 0 if i in (0, len(seq_stops) - 1) else (DWELL_STATION if st["parent_station"] else DWELL_STREET)
            t_now += dwell
            offsets.append((arr, t_now))
        v.update(offsets=offsets, pos=pos, seq_stops=seq_stops)

    factors = time_factors(variants)
    for v in variants:
        l, vid, pos, seq_stops = v["line"], v["vid"], v["pos"], v["seq_stops"]
        rid = str(l["id"])
        k = factors[l["numero"]]
        offsets = [(arr * k, dep * k) for arr, dep in v["offsets"]]

        headsign = CODE.sub(lambda m: m["base"], v["headsign"]) if v["headsign"] else ""
        headsign = headsigns.get(str(vid)) or names.clean(headsign).removeprefix("Transferencia ")
        direction_id = 1 if v["dir"] == "VUELTA" or vid in OUTBOUND_ONLY else 0
        for svc in samples:
            # the API lists some departures twice; for passengers that is one trip
            for hhmm in dict.fromkeys(departures[svc].get(vid, [])):
                h, m = map(int, hhmm.split(":"))
                base = h * 3600 + m * 60
                tag = f"{h:02d}{m:02d}"
                trip_id = f"{vid}_{svc}_{tag}"
                trips.append({"route_id": rid, "service_id": svc, "trip_id": trip_id, "trip_headsign": headsign,
                              "direction_id": direction_id, "shape_id": str(vid)})
                for i, (s, (arr, dep)) in enumerate(zip(seq_stops, offsets)):
                    stop_times.append({"trip_id": trip_id, "arrival_time": hms(base + arr),
                                       "departure_time": hms(base + dep), "stop_id": str(s["id"]),
                                       "stop_sequence": i + 1, "shape_dist_traveled": round(pos[i], 1),
                                       "timepoint": 1 if i == 0 else 0})

    # ---------------------------------------------------------------- write
    write("agency.txt", [{"agency_id": "transcaribe", "agency_name": "Transcaribe",
                          "agency_url": "https://transcaribe.gov.co", "agency_timezone": "America/Bogota",
                          "agency_lang": "es"}])
    write("routes.txt", sorted(routes, key=lambda r: r["route_short_name"]))
    write("stops.txt", list(parents.values()) + sorted(stops.values(), key=lambda s: int(s["stop_id"])))
    write("shapes.txt", shapes)
    write("trips.txt", trips)
    write("stop_times.txt", stop_times)
    write("attributions.txt", attributions)
    gtfs_calendar.write(start, end, OUT)
    write("feed_info.txt", [{"feed_publisher_name": "ColombiaTransit",
                             "feed_publisher_url": "https://colombiatransit.co",
                             "feed_lang": "es",
                             "feed_contact_url": "https://github.com/ColombiaTransit/gtfs-cartagena/issues",
                             "feed_start_date": start.strftime("%Y%m%d"),
                             "feed_end_date": end.strftime("%Y%m%d"),
                             "feed_version": today.isoformat()}])

    # Fares v2: a flat fare per leg. General fare: raw/m2m/valorTarifa.json
    # and Decreto 017 de 2026; reduced fare: Decreto 0176 de 2026, personalised card only.
    fare_general = FARE_GENERAL
    vt = M2M / "valorTarifa.json"
    if vt.exists():                                 # "$ 3.900,00" -> 3900
        fare_general = int(read_json(vt)["valor"].replace("$", "").strip().split(",")[0].replace(".", ""))
        if fare_general != FARE_GENERAL:
            print(f"warning: app fare {fare_general} differs from {FARE_GENERAL}", file=sys.stderr)
    write("fare_media.txt", [
        {"fare_media_id": "tarjeta", "fare_media_name": "Tarjeta TransCaribe", "fare_media_type": 2},
        {"fare_media_id": "sin_contacto", "fare_media_name": "Tarjeta bancaria sin contacto", "fare_media_type": 3}])
    write("rider_categories.txt", [
        {"rider_category_id": "general", "rider_category_name": "General", "is_default_fare_category": 1,
         "eligibility_url": ""},
        {"rider_category_id": "diferencial", "rider_category_name": "Tarifa diferencial",
         "is_default_fare_category": 0, "eligibility_url": "https://transcaribe.gov.co"}])
    write("fare_products.txt", [
        {"fare_product_id": "pasaje", "fare_product_name": "Pasaje", "rider_category_id": "general",
         "fare_media_id": "tarjeta", "amount": f"{fare_general:.2f}", "currency": "COP"},
        {"fare_product_id": "pasaje", "fare_product_name": "Pasaje", "rider_category_id": "general",
         "fare_media_id": "sin_contacto", "amount": f"{fare_general:.2f}", "currency": "COP"},
        {"fare_product_id": "pasaje", "fare_product_name": "Pasaje (tarifa diferencial)",
         "rider_category_id": "diferencial", "fare_media_id": "tarjeta", "amount": f"{FARE_REDUCED:.2f}",
         "currency": "COP"}])
    write("fare_leg_rules.txt", [{"leg_group_id": "sitm", "fare_product_id": "pasaje"}])
    # transfers: free between routes within 90 minutes, any number, same payment medium
    # (Transcaribe, "Todo lo que debes saber para pagar tu pasaje ... con tu tarjeta VISA").
    # "Same direction" cannot be expressed in GTFS; no fare_product_id = transfer costs 0.
    write("fare_transfer_rules.txt", [{"from_leg_group_id": "sitm", "to_leg_group_id": "sitm",
                                       "transfer_count": -1, "duration_limit": TRANSFER_WINDOW_S,
                                       "duration_limit_type": 1, "fare_transfer_type": 0,
                                       "fare_product_id": ""}])

    zpath = BUILD / "transcaribe-gtfs.zip"
    zpath.unlink(missing_ok=True)
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(OUT.glob("*.txt")):
            z.write(f, f.name)
    print(f"{len(routes)} routes, {len(stops) + len(parents)} stops ({len(parents)} stations), "
          f"{len(variants)} shapes, {len(trips)} trips, {len(stop_times)} stop_times -> {zpath}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
