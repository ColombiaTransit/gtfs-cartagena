"""Offline ServiceAlerts replay; never fetches or publishes realtime data."""
import argparse
import csv
import datetime as dt
import io
import json
from pathlib import Path
import zipfile
from zoneinfo import ZoneInfo

COT = ZoneInfo("America/Bogota")


def instant(value):
    parsed = dt.datetime.fromisoformat(value)
    return parsed.replace(tzinfo=COT) if parsed.tzinfo is None else parsed.astimezone(COT)


def static_info(path):
    with zipfile.ZipFile(path) as z:
        def rows(name):
            return list(csv.DictReader(io.StringIO(z.read(name).decode("utf-8-sig"))))
        agency = rows("agency.txt")
        if len(agency) != 1 or agency[0]["agency_timezone"] != "America/Bogota":
            raise ValueError("Expected one Cartagena agency")
        route_map = {}
        for r in rows("routes.txt"):
            code = r["route_short_name"]
            if not code or not r["route_id"] or code in route_map:
                raise ValueError("Ambiguous route short name")
            route_map[code] = r["route_id"]
        info = rows("feed_info.txt")[0]
        return route_map, agency[0]["agency_id"], (
            dt.datetime.strptime(info["feed_start_date"], "%Y%m%d").date(),
            dt.datetime.strptime(info["feed_end_date"], "%Y%m%d").date(),
        )


def build_feed(notices, route_map, agency_id, as_of, coverage, historical_replay=False):
    from google.transit import gtfs_realtime_pb2 as pb

    now = instant(as_of)
    if not historical_replay and not coverage[0] <= now.date() <= coverage[1]:
        raise ValueError("Timestamp outside static feed coverage; use historical replay only for research")
    feed = pb.FeedMessage()
    feed.header.gtfs_realtime_version = "2.0"
    feed.header.incrementality = pb.FeedHeader.FULL_DATASET
    feed.header.timestamp = int(now.timestamp())
    seen = set()
    for n in notices:
        if n["id"] in seen:
            raise ValueError("Duplicate alert ID")
        seen.add(n["id"])
        start, end, published = (instant(n[k]) for k in ("start", "end", "published"))
        if not published <= start < end:
            raise ValueError("Invalid reviewed time range")
        codes = n["routes"]
        if not codes or len(codes) != len(set(codes)):
            raise ValueError("Missing or repeated route selectors")
        if codes != ["ALL"] and any(code not in route_map for code in codes):
            raise ValueError("Unresolved route scope: " + " ".join(codes))
        if not start <= now < end:
            continue
        if not historical_replay and not (coverage[0] <= start.date() and
                (end - dt.timedelta(microseconds=1)).date() <= coverage[1]):
            raise ValueError("Alert interval outside static feed coverage")
        ent = feed.entity.add(id=n["id"])
        alert = ent.alert
        alert.active_period.add(start=int(start.timestamp()), end=int(end.timestamp()))
        if codes == ["ALL"]:
            alert.informed_entity.add(agency_id=agency_id)
        else:
            for code in codes:
                alert.informed_entity.add(route_id=route_map[code])
        alert.cause = pb.Alert.Cause.Value(n["cause"])
        alert.effect = pb.Alert.Effect.Value(n["effect"])
        for attr, key in (("header_text", "header"), ("description_text", "description"), ("url", "source_url")):
            getattr(alert, attr).translation.add(text=n[key], language="es")
    if not feed.IsInitialized():
        raise ValueError("Invalid protobuf")
    return feed


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--gtfs", required=True, type=Path)
    p.add_argument("--notices", required=True, type=Path)
    p.add_argument("--as-of", required=True, help="ISO timestamp; naive interpreted as Colombia time")
    p.add_argument("--historical-replay", action="store_true")
    p.add_argument("--output", required=True, type=Path)
    a = p.parse_args()
    routes, agency, coverage = static_info(a.gtfs)
    feed = build_feed(json.loads(a.notices.read_text()), routes, agency,
                      a.as_of, coverage, a.historical_replay)
    a.output.write_bytes(feed.SerializeToString())
    print(f"Offline research: {len(feed.entity)} alerts; {len(feed.SerializeToString())} bytes")


if __name__ == "__main__":
    main()
