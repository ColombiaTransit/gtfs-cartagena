# Transcaribe GTFS-RT — vehicle identity, deduplication and wire-format feasibility

Date: 26 December 2026. Follow-up to the [first realtime observations](realtime-research-2026-12-26.md), [trip-matching research PR #60](https://github.com/ColombiaTransit/gtfs-cartagena/pull/60) and [APK semantics/coverage PR #61](https://github.com/ColombiaTransit/gtfs-cartagena/pull/61). No permanent or scheduled collection and no published GTFS-RT feed.

## Bounded cross-stop identity experiment

One-off research only, six anonymous GET requests to the already-established public fromPoint endpoint. Three previously tested trunk stops in each of two rounds, sequential with five-second minimum pauses between responses and next calls, then 60 seconds between rounds. The stop choices have overlapping route variants. No embedded credentials, alternate private routes, raw live rows, individual coordinates or actual vehicle IDs were retained. Response rows are processed in memory; only aggregate metrics and public stop IDs/timestamps of requests are saved.

All six requests returned HTTP 200 on Saturday 26 December (16:04–16:05 COT; 21:04–21:05 UTC). The previously verified release `v2026.12.23-4`, `transcaribe-gtfs.zip` SHA-256 `be3f7863b59b45390d588e51805b2f63055a695bc8128ce332bafcf4ae026efe`, was used to validate stop/route/shape associations.

| Stop (ID) | Round 1 rows | Round 2 rows |
|---|---:|---:|
| Bazurto A1 (242099) | 4 | 4 |
| Chambacu A1 (242247) | 3 | 3 |
| La Castellana B1 (242608) | 0 | 0 |
| Total prediction rows | 7 | 7 |

| Metric | Round 1 | Round 2 |
|---|---:|---:|
| Rows with internal ID and public code | 7 | 7 |
| Rows matching exact stop/route/shape combination in release | 7 | 7 |
| Rows with coordinates in Cartagena region | 7 | 7 |
| Distinct vehicle internal IDs / public codes | 6 / 6 | 6 / 6 |
| ID/code conflicts observed | 0 | 0 |
| Route/variant conflicts for same vehicle observed | 0 | 0 |
| Vehicles with predictions at multiple queried stops | 1 | 1 |
| Pair coordinate separation | 20.1 m | 137.1 m |
| Time between paired HTTP receipts | 8 s | 11 s |
| Absolute difference in paired ETA values | 10 min | 8 min |

All six internal IDs from the first round also appeared in the second, with the same public codes and route variants. Median coordinate displacement between the selected per-vehicle observations was 406.0 m (range 0.0–525.5 m) over HTTP receipt separations of 80–83 seconds. One vehicle did not change coordinate; without an authoritative upstream fix timestamp, stationary motion versus repeated/stale fix cannot be distinguished. The paired coordinate separations between different stops are compatible with sequential retrieval, but do not validate actual speed. Absolute ETA differences across stops are not measured travel times and do not resolve a trip instance.

All 14 associations are present in stop_times/trips of the released GTFS. This is a static association check, not a calendar/actual trip assignment check. None of the explicit timestamp aliases searched in the returned rows was non-null; absence of those aliases does not prove that no timestamp exists in another representation or supported interface. The full aggregate output is [identity sample](realtime-identity-sample-2026-12-26.json).

**Conclusion:** duplicate forecasts at different stops occur in real observations. Short-term matching by the internal ID and public code is promising, not proof of persistent identity across days/operators. A vehicle position must be consolidated once per vehicle, rather than one VehiclePosition per stop prediction. The probe selects the latest HTTP receipt only to compare observations in memory; it does not pretend that this is the latest GPS fix.

## Conservative offline VehiclePositions prototype

`scripts/research_vehicle_positions.py` accepts typed synthetic or independently authorized observations and implements explicit quality gates:

- Source vehicle ID and code both required; group by internal ID; quarantine a fresh group on an ID-to-code conflict, code-to-ID conflict or inconsistent route/variant.
- Route/variant must be known, location must be finite and inside a coarse Cartagena bounding box. This is only a region check, not route map matching.
- Independently supplied authoritative source-fix timestamp required. A receipt timestamp or feed header timestamp is **not** a source fix timestamp.
- Reject stale (>90 seconds), future or impossible timestamps. The 90-second limit follows the [GTFS realtime best-practice freshness recommendation](https://gtfs.org/documentation/realtime/realtime-best-practices/). Requiring a fix time is a deliberately conservative local research decision; the GTFS-RT protocol permits an omitted vehicle timestamp, but then ageing cannot be evaluated reliably from M2M observations.
- Select the most recent source fix, not the most recently fetched HTTP response. Equal source-fix timestamps with >20 m disagreement quarantine the group. The 20 m threshold is a prototype assumption, not calibrated for this city.
- Do not use the queried stop as the vehicle's current/next stop. Do not invent trip_id, trip descriptor, speed, bearing or service status.
- Serialize only a nonempty accepted set as GTFS-RT v2.0 FULL_DATASET using official MobilityData Python bindings; header timestamp is generation time, vehicle.timestamp is source fix time. Entity and vehicle IDs are taken from the accepted synthetic source values in tests. Real ID uniqueness and stable namespace policy are still unresolved. If no verified fix is available, raise rather than produce a misleading healthy empty feed.
- No live converter, web service, publishing, polling cadence, persistence or authentication mechanism is implemented. No real data is serialized from this experiment. A downstream consumer may not render a vehicle without a trip/route descriptor; interoperability must be tested separately.

Per the [GTFS-RT reference](https://gtfs.org/documentation/realtime/reference/#message-vehicleposition), a VehiclePosition can omit the trip descriptor when the actual trip is unresolved. The [Vehicle Positions guide](https://gtfs.org/documentation/realtime/feed-entities/vehicle-positions/) distinguishes the moment a position was measured from the feed generation timestamp. A known shape ID is not a trip ID. The missing verified source fix remains a blocker for the conservative prototype to accept actual M2M observations.

## Reproducibility

- `scripts/probe_m2m_vehicle_identity.py` imports the existing bounded request helper, checks the released GTFS stop/route/variant index and saves aggregate metrics only. Manual, six calls maximum, stops on any failed response; never scheduled.
- `python -m unittest discover -s tests -p test_probe_m2m_vehicle_identity.py -v`: four synthetic, offline tests.
- `python -m pip install -r requirements-realtime-research.txt` (optional package for offline protobuf testing).
- `python -m unittest discover -s tests -p test_research_vehicle_positions.py -v`: seven tests, including serialize/decode using actual GTFS-RT bindings. All passed locally with gtfs-realtime-bindings 3.0.0; the protobuf test skips when the optional dependency is absent, so static build requirements remain unchanged.
- `python scripts/probe_m2m_vehicle_identity.py build/transcaribe-gtfs.zip --output build/m2m-realtime/identity.json` only for separately approved bounded research. Not a production collection configuration.

## Remaining research

1. Obtain a supported authoritative fix time, source update freshness semantics and fleet-wide endpoint/coverage from Transcaribe/SONDA. Ongoing collection and redistribution permissions are still open.
2. With permission, verify IDs across days and operators, weekday coverage, and calibrated rejection rules; assess route-map positioning and transitions.
3. Validate consumer behavior for VehiclePositions without a fully identified trip. TripUpdates remain blocked by missing independent trip assignment.
4. Continue separately with official notices for ServiceAlerts; no change to the static GTFS was made.
