# GTFS design – Transcaribe static feed (v1)

Built by `scripts/build_gtfs.py` from the Mi Bus Transcaribe API snapshot
(`raw/m2m/`, see `docs/mibus-transcaribe-api.md`), the GraphHopper running
times (`data/running_times.csv`) and the holiday calendar
(`scripts/gtfs_calendar.py`). No daily refresh: a new snapshot is
fetched by hand, and the newest date per day type is used.

The model is chosen so that GTFS-Realtime can be added later from the API's
forecast endpoints without changing the static identifiers.

## Identifiers (stable, from the API)

| GTFS | Value | API field it matches (forecast endpoints) |
|---|---|---|
| `agency_id` | `transcaribe` | |
| `route_id` | numeric line id, e.g. `9892` | `busServiceId` |
| `shape_id` | route variant `id_migracao`, e.g. `20337` | `patternId` |
| `stop_id` | numeric stop id, e.g. `242283` (also `stop_code`) | `pointLocationId` |
| `service_id` | `weekday`, `saturday`, `sunday` | |
| `trip_id` | `<id_migracao>_<service_id>_<HHMM>` of the departure from the first stop (a minute that the API gives twice is one trip), e.g. `20337_weekday_0508` | `patternId` + independently verified trip instance |
| `parent_station` | `st_<name>`, e.g. `st_bazurto` (our own; the API has no station objects) | |

A rebuild from a new snapshot keeps the same ids for the same lines, variants,
stops and departures, so realtime matching and links from other systems keep
working. Vehicles (`idVeiculo`, `codVehicle`) are not in the static feed; they
go into `VehiclePositions` / `TripUpdates.vehicle` later.

The variant (`shape_id`) and service date narrow the candidate `trip_id`s, but nearest scheduled departure is not a reliable identity. An offline benchmark on the published release demonstrated wrong unique candidates under delays and ambiguity even with multiple stop forecasts. See [trip-matching research](realtime-trip-matching-2026-12-26.md). There is no `block_id` (the API does not say which vehicle runs which trips). Do not publish a TripUpdate until the trip instance is independently resolved.

## Files

- `routes.txt`: 24 lines (A000 test lines left out; C016 is not in the API).
  `route_desc` = Troncal / Pretroncal / Alimentadora / Complementaria from the
  first letter of the number; colours per type.
- `stops.txt`: every stop of a variant (`bustop`) with the API name and
  position, plus the start and end points of the variants. Those are not in
  `allPoints`, but the nearby-stops endpoint (`busStop/{lat}/{lon}`) returns
  them with name and position: `fetch_m2m.py --terminals` stores them in
  `raw/m2m/terminals.json`. Without that file they take the end of the geometry
  and a name from the variant's destination or the open data. Names ending in a vagón
  code ("Bazurto A1", "Patio Portal C2") are platforms of a trunk station:
  `location_type=1` parent from `data/stops.csv` (OSM position, accented
  name), `platform_code` = the code. The API gives every vagón its own
  position, so the A/B order no longer has to be assumed.
- `shapes.txt`: the API geometry per variant, turned round where it runs
  against the direction of travel (all variants but the circular C017), with
  `shape_dist_traveled` in metres.
- `trips.txt`: one trip per scheduled departure (no `frequencies.txt`: the API
  has individual departures). `direction_id` 0 = IDA/CIRCULAR, 1 = VUELTA.
  `trip_headsign` = destination without vagón code.
- `stop_times.txt`: first stop at the scheduled departure (`timepoint=1`), the
  others estimated (`timepoint=0`): GraphHopper bus-profile running time per
  leg along the geometry; where GraphHopper left the line (distance >25% off,
  e.g. La Popa - Chambacú) the leg's length at the variant's median
  GraphHopper speed; plus dwell 20 s at street stops, 30 s at station
  platforms. `shape_dist_traveled` per stop.
- `calendar.txt` / `calendar_dates.txt`: three services over the feed period
  (default: build day + 182 days); Colombian holidays (`holidays` package)
  switch to `sunday`.
- `attributions.txt`: the operators per route (Transcaribe Operador,
  Transambiental, Sotramac), `is_operator=1`.
- `feed_info.txt`: publisher ColombiaTransit, contact via GitHub issues.
- Fares (Fares v2), one flat fare per leg:
  - `fare_media.txt`: Tarjeta TransCaribe (`fare_media_type=2`), contactless
    bank card / Visa (`3`).
  - `rider_categories.txt`: `general` (default) and `diferencial` (students,
    older people, disability; personalised card).
  - `fare_products.txt`: `pasaje` 3,900.00 COP on both media (from
    `raw/m2m/valorTarifa.json`, checked against Decreto 017 de 2026), and
    2,900.00 COP for `diferencial` on the card only (Decreto 0176 de 2026).
  - `fare_leg_rules.txt`: every leg costs `pasaje`.
  - `fare_transfer_rules.txt`: transfers between routes are free within 90
    minutes, any number (`transfer_count=-1`, `duration_limit=5400`,
    `duration_limit_type=1`, no fare product = cost 0). Source: Transcaribe,
    "Todo lo que debes saber para pagar tu pasaje en TransCaribe con tu tarjeta
    VISA" (2026): a 90-minute window for transfers between routes in the same
    direction without extra charge, with the same payment medium. Not
    expressible in GTFS: "same direction" (the rule allows any transfer within
    the window) and "same medium". Assumed to apply to the TransCaribe card as
    well (the 2020 news 1096 said the same for the card, with four transfers).

## Running times

GraphHopper knows no traffic, traffic lights or queues at stations. Until 23 December 2026 the feed used its times plus
the stops, and trips were far too short. `data/cycle_times.csv` has the round trip time per route: from the study
*Informe Estudio Transcaribe 2021* (table 34, programmed cycle), and for C017 from the news of 2024 (four buses, one
every 20 minutes). The build multiplies all times of a route, so that both directions together take that long. A105,
A111, A118, C001, C018 and T102 get the median factor: they are not in the study, ran another line there, or have a
cycle shorter than the driving time (T102).

Check: Transcaribe publishes its own GTFS on datos.gov.co (6xuh-6mkx, December 2026, CC BY-ND 4.0). It has the same
departures. Its trips took 1.7 times as long as ours before this change, and 1.04 times after it (median per
variant). That feed is only used for this check; nothing is copied from it.

## Known limits

- Running times are estimates and the same all day.
- Announced changes (detours, suspended routes on special days) are not in the
  API's base schedule and not in the feed.
- One stop (X101 "Frente I.E. Las Gaviotas") lies 137 m from its geometry.
- Licensing of the API data settled 2026-11-26; the feed is published as a
  GitHub release (see Publication).

## Names

`scripts/names.py` cleans the names of the API: accents and typing errors (`data/name_words.csv`), capitals, and
the marks `*`, `V` and `Vuelta` for the stop on the other side of the road. `data/headsigns.csv` gives the
destination on the bus where the API only names the last stop ("Tienda Glorimar" becomes "Crespo").
The ids do not change.

## Validation and publication

*Build and validate GTFS* runs the tests, builds the feed and runs the MobilityData validator on every pull request.
*Release GTFS* does the same and publishes, when the data or scripts change on `main` and every month on day 23.
The assets keep their names, so the current feed is always at
https://github.com/ColombiaTransit/gtfs-cartagena/releases/latest/download/transcaribe-gtfs.zip
The older release with the tag `latest` gets the same files.
