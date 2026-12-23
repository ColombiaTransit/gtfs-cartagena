"""Check the built feed and print the release notes in Markdown."""
import csv
import io
import json
import sys
import zipfile
from collections import defaultdict
from datetime import date
from pathlib import Path

import gtfs_calendar

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/ColombiaTransit/gtfs-cartagena"


def main(directory):
    def count(level, folder="validation"):
        notices = json.loads((directory / folder / "report.json").read_text())["notices"]
        return sum(n.get("totalNotices", 0) for n in notices if n.get("severity") == level)

    if count("ERROR") or count("ERROR", "validation-metropolitana"):
        raise SystemExit("Validator errors; refusing release")
    with zipfile.ZipFile(directory / "gtfs-cartagena-metropolitana.zip") as z:
        rows = lambda name: csv.DictReader(io.StringIO(z.read(name + ".txt").decode()))
        all_routes = len({(r["agency_id"], r["route_short_name"]) for r in rows("routes")})
        all_stops, all_end = sum(s["location_type"] != "1" for s in rows("stops")), next(rows("feed_info"))["feed_end_date"]
    with zipfile.ZipFile(directory / "transcaribe-gtfs.zip") as z:
        rows = lambda name: csv.DictReader(io.StringIO(z.read(name + ".txt").decode()))
        routes, stops, trips, info = list(rows("routes")), list(rows("stops")), list(rows("trips")), next(rows("feed_info"))
        first = {s["trip_id"]: s["departure_time"][:5] for s in rows("stop_times") if s["stop_sequence"] == "1"}
    day = lambda d: f"{d[:4]}-{d[4:6]}-{d[6:]}"
    dates = defaultdict(list)
    for path in (ROOT / "raw/m2m/departure").iterdir():
        d = date.fromisoformat(path.name)
        if not gtfs_calendar.festivos(d, d):
            dates[gtfs_calendar.service_of(d)].append(path.name)
    newest = {k: max(v) for k, v in dates.items()}
    starts = defaultdict(list)
    for t in trips:
        starts[t["route_id"], t["service_id"]].append(first[t["trip_id"]])

    def cell(route, service):
        s = starts.get((route, service))
        return f"{len(s)} ({min(s)}-{max(s)})" if s else "-"

    table = "\n".join(f"| {r['route_short_name']} | {r['route_long_name']} | " + " | ".join(cell(r["route_id"], s) for s in ("weekday", "saturday", "sunday")) + " |" for r in routes)
    stations = sum(s["location_type"] == "1" for s in stops)
    print(f"""GTFS feeds for Cartagena de Indias. Unofficial: made by ColombiaTransit, not by Transcaribe, the DATT or the bus companies.

- [gtfs-cartagena-metropolitana.zip]({REPO}/releases/latest/download/gtfs-cartagena-metropolitana.zip): Transcaribe and the [city buses](https://github.com/ColombiaTransit/gtfs-cartagena-urbanas) (*busetas*) in one feed. **Best for a trip planner.** {all_routes} routes, {all_stops} stops and platforms, valid until {day(all_end)}. Where both use the same stop, it is in the feed once. MobilityData validator: errors 0, warnings {count('WARNING', 'validation-metropolitana')}. **The city buses are much less certain than Transcaribe:** most headways are from 2019 and some routes may have changed. The [notes of the city bus feed](https://github.com/ColombiaTransit/gtfs-cartagena-urbanas/releases/latest) list all assumptions.
- [transcaribe-gtfs.zip]({REPO}/releases/latest/download/transcaribe-gtfs.zip): Transcaribe only.

Do not load both: all trips of Transcaribe would then be there twice.

The rest of these notes is about Transcaribe.

**Departures from the first stop are the planned times of Transcaribe. The times at all other stops are estimates.**

Valid from {day(info['feed_start_date'])} to {day(info['feed_end_date'])}. {len(routes)} routes, {len(stops) - stations} stops and platforms, {stations} stations, {len(trips)} trips. MobilityData validator: errors 0, warnings {count('WARNING')}.

## Sources and assumptions

- **Routes, stops, lines and departures:** the app *Mi Bus Transcaribe*. The departures are those of {newest['weekday']} (working days), {newest['saturday']} (Saturdays) and {newest['sunday']} (Sundays).
- **Public holidays** run as Sundays. On some special days Transcaribe runs another timetable or stops earlier, for example on 31 December. That is not in the feed.
- **Times between stops:** calculated over the streets with GraphHopper, with extra time at every stop. They are then made longer, so that a round trip takes as long as in a study for Transcaribe of 2021. Routes that are not in that study get the same average factor. The time is the same all day, so buses can be slower in the rush hour and faster in the evening.
- **Names:** spelling and accents are corrected. Some destinations are the name of the area instead of the last stop.
- **Fares:** COP 3,900 (Decreto 017 of 2026), or COP 2,900 with the reduced fare (Decreto 0176 of 2026). Transfers within 90 minutes are free. Transcaribe says that this holds for trips in the same direction; GTFS cannot show that.

## Known limits

- **Detours of X103 and X104:** Transcaribe announced detours for road works on Avenida del Consulado (X103) and Avenida Pedro Romero (X104) in 2025 and 2026. No end date was found. The feed shows the normal routes, so some stops may be out of use.
- **Route C016** is not in the feed. It is no longer in the app, and A118 has almost the same stops.
- **Transfers to the city buses** are not free: the two systems have separate fares.
- **X101:** the position of the stop *Frente I.E. Las Gaviotas* is about 140 m from the line.

## Routes

Number of trips in both directions, with the first and last departure.

| Route | Name | Working days | Saturdays | Sundays and holidays |
|---|---|---|---|---|
{table}

Corrections are welcome as an [issue]({REPO}/issues), in Spanish or English. [docs/gtfs-design.md]({REPO}/blob/main/docs/gtfs-design.md) describes how the feed is made.

Running times, station positions and some checks use data © OpenStreetMap contributors, available under the [ODbL](https://www.openstreetmap.org/copyright). Cartagena open data is used under CC BY.

> **En español:** feed no oficial de Transcaribe. Las salidas desde la primera parada son las programadas por Transcaribe; las horas en las demás paradas son estimadas. Los festivos operan como domingo. No incluye desvíos ni horarios especiales. El archivo gtfs-cartagena-metropolitana.zip incluye también las busetas; sus recorridos y la mayoría de sus frecuencias son de 2019.""")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
