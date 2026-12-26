# Transcaribe GTFS Realtime — research kickoff, 26 December 2026

Scope: Cartagena mass transit (Transcaribe), not the separate urban bus feed. This reopens research only; the static snapshot licensing decision and no scheduled live polling policy remain unchanged. No production feed, GPS/ETA publication or static GTFS change.

## Prior evidence

[Mi Bus Transcaribe APK/API analysis](mibus-transcaribe-api.md), especially sections 0, 11.5, 13 and 18; [GTFS ID design](gtfs-design.md). The APK v1.2 uses M2M Control / MeuOnibus, customer 1343. Previously working unauthenticated forecast endpoints:
- `https://zn5.m2mcontrol.com.br/api/forecast/lines/load/forecast/lines/fromPoint/{stopId}/1343`
- `https://zn5.m2mcontrol.com.br/api/forecast/lines/load/all/forecast/{stopId}/{id_migracao}/1343`

Observed on 25 November: JSON arrays with arrivalTime, pointLocationId, busServiceId, patternId, idVeiculo, codVehicle, latLng. arrivalTime unit, freshness and latLng meaning were not established. No dedicated all-vehicle feed or GPS timestamp established. News endpoint in §13 remains a candidate for Alerts.

## First recheck, 26 December (Saturday daytime in Colombia)

Direct anonymous HTTPS GET, Accept application/json, one request per endpoint, five-second pause after the first response. No authorization, cookies, or stored credentials. No raw live responses retained.

| Response UTC | Endpoint suffix | HTTP | Body bytes | Records | Elapsed |
|---|---|---:|---:|---:|---:|
| 17:28:13 | forecast/lines/fromPoint/242521/1343 (Patio Portal A1) | 200 | 2 | 0 | 5.36 s |
| 17:28:21 | all/forecast/242283/20337/1343 (Tenaris, A102 IDA) | 200 | 2 | 0 | 3.18 s |

Both returned an empty JSON array. This confirms reachability from the research execution environment but not current live prediction availability. One Saturday midday test at two stops is insufficient to infer a network outage or discontinued endpoint. Dutch-host reachability remains untested. No vehicle identifiers or coordinates were received. Do not retry refusals or establish permanent collection yet.

## Why this city is promising

The static GTFS has explicit scheduled departures and stable source-derived IDs, unlike frequency-based Barranquilla. The design maps:
- `busServiceId` to `route_id`;
- `patternId` to `shape_id`;
- `pointLocationId` to `stop_id`;
- a route variant, service calendar day and individual scheduled departure to `trip_id`.

The actual trip-instance matching remains unsolved because the forecast payload does not explicitly identify a scheduled trip. Matching must not rely solely on nearest departure when there are overlapping vehicles or uncertain running times.

## Resume checklist

1. Bounded daytime recheck across representative active trunk/feeder stops, including weekday; document successes, empties and response latency.
2. If nonempty: inspect only aggregated field types, arrivalTime units and changes; compare coordinate values in memory across stops and snapshots to establish whether latLng refers to vehicle or stop, age and GPS timestamp. Check static IDs against the current GTFS.
3. Identify whether the public app uses an alternative/smaller operation for vehicles; do not use APK embedded credentials or guess private routes.
4. Assess trip matching with explicit departures and direction, ambiguity and stale-record filtering.
5. Check published notices as a potential separate ServiceAlerts source.
6. Seek confirmation of ongoing polling and redistribution rights separately from the prior one-off static snapshot permission; only then implement production polling.


## Expanded coverage check — 26 December, 12:50–12:51 COT

The checked-in static M2M snapshot (base commit `6585736a003f268d478b898c0368bcff2756e3a1`) provided the stop/route/variant IDs. The probe selected trunk stops with active Saturday schedules and one feeder stop, not an exhaustive sample. One departure control and nine forecast calls, sequential with five-second pauses; all ten returned HTTP 200.

| Start UTC | Request (stop / variant) | Records |
|---|---|---:|
| 17:50:25 | departure / 20361 (T101 IDA, date=2026-12-26) | 1 schedule, 97 departures |
| 17:50:36 | fromPoint / 242099 (Bazurto A1) | 3 |
| 17:50:42 | fromPoint / 242211 (Bazurto A2) | 2 |
| 17:50:50 | fromPoint / 242247 (Chambacu A1) | 4 |
| 17:50:57 | fromPoint / 242333 (Chambacu A2) | 1 |
| 17:51:07 | fromPoint / 242608 (La Castellana B1) | 1 |
| 17:51:16 | fromPoint / 242544 (Villa Grande 1, A101) | 0 |
| 17:51:24 | all/forecast / 242099 / 20361 | 0 |
| 17:51:32 | all/forecast / 242333 / 20366 | 0 |
| 17:51:43 | all/forecast / 242544 / 26848 | 0 |

All eleven nonempty stop-level records contained the expected fields (arrivalTime, pointLocationId, busServiceId, patternId, idVeiculo, codVehicle, latLng, acessibilidade, trajetos). All eleven matched the requested stop, existing source-snapshot stops, routes and variants, and the variant-to-route association. All eleven had coordinates within the Cartagena region, 842–7,709 metres away from the requested stop (none within 50 m). All arrivalTime values were non-epoch integers, range 3–40. This is strong evidence against latLng simply being the queried stop coordinates. The current generator's `scripts/build_gtfs.py` matches the source-ID design for GTFS shape, route, stop and trip IDs; this is a source-snapshot join, not a byte-for-byte validation against the currently published release.

The three variant-specific queries returned empty arrays despite a working stop-level endpoint and an active scheduled-departure control. Use the stop-level endpoint for subsequent research; the cause of the variant-level empties is unknown. A single empty stop is not proof of no service.

## Follow-up measurement — 12:52–12:53 COT

Two stop-level requests followed by a 60-second pause and the same two requests again (four additional calls, all HTTP 200). Match on (idVeiculo, patternId) only in memory, exclude duplicate keys within a response. The values themselves are not saved.

| Stop | First → second UTC | Rows | Unambiguous matched keys | Position displacement (min / median / max) | arrivalTime change |
|---|---|---:|---:|---|---|
| Bazurto A1 | 17:52:00 → 17:53:13 (73 s) | 3 → 3 | 2 | 220.6 / 257.4 / 294.2 m | −2 to −1 |
| Chambacu A1 | 17:52:09 → 17:53:20 (71 s) | 4 → 4 | 4 | 21.4 / 56.2 / 240.8 m | −1 to 0 |

All six matched keys changed coordinates between samples; two at Bazurto also showed ETA changes compatible with minute-based countdown. Alongside the observed distances to stops, this supports a moving-vehicle position interpretation of latLng and relative **minutes** for arrivalTime (still not definitive provider confirmation). ETA may stay constant or increase due to recalculation, traffic, rounding or caching. No upstream GPS fix timestamp, measurement age, speed, bearing or guaranteed refresh interval has been established. HTTP retrieval time is not a GPS fix timestamp. No actual vehicle identifiers, coordinates, traces or raw rows were persisted.

## GTFS-RT feasibility and remaining gates

| Entity | Assessment | Remaining requirement |
|---|---|---|
| VehiclePositions | Strong candidate: repeated observations show changing positions tied to stable vehicle/variant keys. | Provider semantics and freshness; deduplicate across queried stops; map to trip where reliably possible; do not imply an unobserved GPS timestamp. Stop-level sampling cannot guarantee fleet-wide coverage. |
| TripUpdates | Promising: stop/route/variant joins work and arrivalTime appears to be relative minutes. | Confirm ETA unit and rounding; infer exact scheduled trip using ordered stops, travel times, direction and departure windows, rejecting ambiguous matches; validate against released GTFS and service date. A variant ID alone is not a trip ID. |
| ServiceAlerts | Separate source candidate. Existing `scripts/fetch_news.py` indexes official Transcaribe WordPress notices; curated `data/service_changes_news.csv` already includes dates, routes, change and source references. | Verify explicit validity windows and affected entities; map route codes to current GTFS IDs, filter expired notices and require review for ambiguous notices. No new alert collection or publication in this probe. |

There is no established official GTFS-RT protobuf URL. These are JSON endpoints which could support a derived feed, subject to permission. Next: confirm ETA and freshness with provider/app semantics, obtain ongoing polling and redistribution permission, verify the live-to-release joins, then prototype trip matching locally on synthetic or authorized observations. Retain the existing no-scheduled-live-polling rule; do not query all 646 stops or publish a production feed on the basis of these samples.

## Reproducibility

- [Coverage aggregates](realtime-sample-2026-12-26.json) and [repeat aggregates](realtime-repeat-2026-12-26.json), from the bounded checks above.
- `scripts/probe_m2m_realtime.py`: Python standard library, no credentials or redirects, 25-second timeout, 3 MB body cap, minimum five-second pauses, stop on HTTP/transport/schema errors, no raw row/position/vehicle-ID persistence. Default output is under build/; use only for explicitly authorized research, not a scheduled job.
- `python -m unittest discover -s tests -p test_probe_m2m_realtime.py -v`: five offline synthetic tests, all passed.
- Coverage command: `python scripts/probe_m2m_realtime.py --output build/m2m-realtime/coverage.json`
- Repeat command: `python scripts/probe_m2m_realtime.py --repeat --output build/m2m-realtime/repeat.json` (four calls, at least 60 seconds between the second and third call).

Limitations: a Saturday midday sample from one research execution environment, six representative stops, not a fleet census or uptime guarantee. Weekday coverage, provider conditions, official feed discovery, release-level joins and trip matching remain open. No static GTFS generator or release changes.

## Follow-up: published GTFS and trip matching

See [offline trip-matching benchmark](realtime-trip-matching-2026-12-26.md). All 24 routes and 46 variants match the released feed; schedule-only identity is unsafe under delays. VehiclePositions may omit unresolved trip information; never assign an uncertain TripUpdate.
