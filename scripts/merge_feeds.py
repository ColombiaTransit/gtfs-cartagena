"""Merge the Transcaribe feed and the city bus feed into one feed for Cartagena.

The city bus feed uses the stop IDs of Transcaribe for stops that are the same. In the merged feed the routes of both
share those stops, with the name and place of the Transcaribe feed. The merged feed has the calendar of the city buses,
which is the shorter one. Both feeds must be built for the same start date.

    python scripts/merge_feeds.py transcaribe.zip urbanas.zip output.zip
"""
import argparse
import csv
import io
import json
import math
import zipfile
from pathlib import Path

KEYS = {
    "agency": ("agency_id",), "routes": ("route_id",), "stops": ("stop_id",), "trips": ("trip_id",),
    "stop_times": ("trip_id", "stop_sequence"), "shapes": ("shape_id", "shape_pt_sequence"),
    "attributions": ("attribution_id",), "networks": ("network_id",), "route_networks": ("route_id",),
    "fare_products": ("fare_product_id", "rider_category_id", "fare_media_id"), "fare_media": ("fare_media_id",),
    "fare_leg_rules": ("leg_group_id",),
}
ONLY_TRANSCARIBE = ("rider_categories", "fare_transfer_rules")
ONLY_URBAN = ("frequencies", "calendar", "calendar_dates")
NETWORK = "sitm"
SAME_STOP_METRES = 60
MIN_SHARED = 250
CONTACT = "https://github.com/ColombiaTransit/gtfs-cartagena/issues"


def load(path):
    with zipfile.ZipFile(path) as z:
        return {n.removesuffix(".txt"): list(csv.DictReader(io.StringIO(z.read(n).decode("utf-8-sig"), newline=""))) for n in z.namelist()}


def distance(a, b):
    lat, lon = float(a["stop_lat"]) - float(b["stop_lat"]), float(a["stop_lon"]) - float(b["stop_lon"])
    return math.hypot(lat * 110600, lon * 109500)


def shared_stops(transcaribe, urban):
    """Give the shared IDs. A stop that Transcaribe moved to another place gets its own ID for the city buses."""
    known = {s["stop_id"]: s for s in transcaribe["stops"]}
    shared, renamed = set(), {}
    for s in urban["stops"]:
        if s["stop_id"] in known:
            if distance(s, known[s["stop_id"]]) <= SAME_STOP_METRES:
                shared.add(s["stop_id"])
            else:
                renamed[s["stop_id"]] = f"urbana_{s['stop_id']}"
    return shared, renamed


def check_calendars(transcaribe, urban):
    """Both feeds use the services weekday, saturday and sunday, so they must mean the same."""
    days = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    pattern = [{c["service_id"]: tuple(c[d] for d in days) for c in t["calendar"]} for t in (transcaribe, urban)]
    if pattern[0] != pattern[1]:
        raise ValueError("The feeds have different service days")
    start, end = urban["calendar"][0]["start_date"], urban["calendar"][0]["end_date"]
    if any(not c["start_date"] <= start <= end <= c["end_date"] for c in transcaribe["calendar"]):
        raise ValueError("The Transcaribe feed does not cover the calendar of the city buses")
    dates = [{(d["service_id"], d["date"], d["exception_type"]) for d in t["calendar_dates"] if start <= d["date"] <= end} for t in (transcaribe, urban)]
    if dates[0] != dates[1]:
        raise ValueError(f"The feeds have different public holidays: {sorted(dates[0] ^ dates[1])}")


def merge(transcaribe, urban):
    unknown = (set(transcaribe) | set(urban)) - set(KEYS) - set(ONLY_TRANSCARIBE) - set(ONLY_URBAN) - {"feed_info"}
    if unknown:
        raise ValueError(f"No rule to merge these files: {sorted(unknown)}")
    check_calendars(transcaribe, urban)
    shared, renamed = shared_stops(transcaribe, urban)
    for row in urban["stops"] + urban["stop_times"]:
        row["stop_id"] = renamed.get(row["stop_id"], row["stop_id"])
    # Alone, the fare of Transcaribe holds for every route. Here it must not hold for the city buses.
    transcaribe["networks"] = [{"network_id": NETWORK, "network_name": "Transcaribe"}]
    transcaribe["route_networks"] = [{"network_id": NETWORK, "route_id": r["route_id"]} for r in transcaribe["routes"]]
    for rule in transcaribe["fare_leg_rules"]:
        rule["network_id"] = NETWORK
    out = {"feed_info": [{**urban["feed_info"][0], "feed_contact_url": CONTACT}]}
    out.update({n: transcaribe[n] for n in ONLY_TRANSCARIBE})
    out.update({n: urban[n] for n in ONLY_URBAN})
    for name, key in KEYS.items():
        ids = lambda rows: {tuple(r.get(c, "") for c in key) for r in rows}
        extra = [r for r in urban[name] if name != "stops" or r["stop_id"] not in shared]
        clash = ids(transcaribe[name]) & ids(extra)
        if clash:
            raise ValueError(f"The same ID in both feeds, in {name}: {sorted(clash)[:5]}")
        out[name] = transcaribe[name] + extra
    check_links(out)
    return out, shared


def check_links(t):
    ids = lambda name, column: {r[column] for r in t[name]}
    links = [("routes", "agency_id", "agency"), ("trips", "route_id", "routes"), ("trips", "service_id", "calendar"),
             ("trips", "shape_id", "shapes"), ("stop_times", "trip_id", "trips"), ("stop_times", "stop_id", "stops"),
             ("frequencies", "trip_id", "trips"), ("route_networks", "network_id", "networks"),
             ("fare_leg_rules", "network_id", "networks"), ("fare_leg_rules", "fare_product_id", "fare_products")]
    for name, column, target in links:
        missing = ids(name, column) - ids(target, column)
        if missing:
            raise ValueError(f"{name}.{column} not in {target}: {sorted(missing)[:5]}")
    if ids("routes", "route_id") != ids("route_networks", "route_id"):
        raise ValueError("A route has no fare network")


def write(tables, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, rows in sorted(tables.items()):
            f = io.StringIO(newline="")
            writer = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in rows for k in r)), restval="", lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
            z.writestr(f"{name}.txt", f.getvalue())


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("transcaribe", type=Path)
    parser.add_argument("urban", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    tables, shared = merge(load(args.transcaribe), load(args.urban))
    if len(shared) < MIN_SHARED:
        raise SystemExit(f"Only {len(shared)} shared stops; expected at least {MIN_SHARED}")
    write(tables, args.output)
    print(json.dumps({"shared_stops": len(shared), **{k: len(v) for k, v in tables.items()}}))


if __name__ == "__main__":
    main()
