# Transcaribe GTFS-RT — released-feed joins and trip-matching benchmark

Date: 26 December 2026. Follow-up to [realtime research](realtime-research-2026-12-26.md) and merged PR #59. Offline experiment only: no new M2M live API requests, no raw vehicle data, no production feed, and no change to the static feed generator.

## Released static GTFS

Downloaded ColombiaTransit's own [transcaribe-gtfs.zip, v2026.12.23-4](https://github.com/ColombiaTransit/gtfs-cartagena/releases/download/v2026.12.23-4/transcaribe-gtfs.zip).
SHA-256: `be3f7863b59b45390d588e51805b2f63055a695bc8128ce332bafcf4ae026efe`.
Service period: 2026-12-23 through 2027-06-23. 24 routes, 46 variants, 12,531 trip templates, 293,233 stop_times, 638 stops including 19 parent stations. Latest scheduled arrival is 25:16:45, so service-date rollover matters.

| Join | Count |
|---|---:|
| M2M non-test routes present in released routes.txt | 24/24 |
| M2M non-test route/variant pairs present in released trips.txt | 46/46 |
| Released route/variant pairs present in M2M snapshot | 46/46 |
| M2M allPoints IDs present in released stops.txt | 619/646 |
| Released stop IDs actually referenced in stop_times present in allPoints | 619/619 |

27 allPoints entries are not in the published feed; a forecast using one must not be blindly linked. These counts compare the **checked-in static snapshot** with the actual released archive. They do not prove that every future realtime identifier will still match. Every stop sampled in the earlier coverage check exists in the release and has scheduled trips. Raw live rows were deliberately not retained, so no retrospective row-by-row live-to-release validation is claimed.

## Offline candidate model

`scripts/research_trip_matching.py` indexes trips and stop arrivals by (route_id, shape_id, stop_id, service_id). It applies calendar.txt and calendar_dates.txt and searches the relevant service dates, including previous-day arrivals with GTFS times >24h. Input observations are hypothetical stop forecasts with an aware retrieval time and arrivalTime interpreted provisionally as relative minutes. Candidate scheduled arrivals must be within a configurable symmetric tolerance from the predicted arrival.

For multiple observations of a known same vehicle/variant, intersect trip/service-date candidates. The prototype explicitly reports no candidate, multiple candidates, inconsistent variants, ambiguous stop occurrence (loops), or a unique **candidate**. No nearest-neighbour fallback and no GTFS-RT serialization. It does not check observed stop order, vehicle continuity, actual running times, or upstream measurement time; callers would need verified semantics and those checks. A unique candidate is not proof of identity if the real delay lies outside the tolerance.

## Full-schedule synthetic benchmark

All 12,531 trip templates tested on three representative dates: Saturday 26 Dec (3,930), weekday Monday 28 Dec (5,961), and Christmas holiday Friday 25 Dec (2,640; service exception selects Sunday). This is an offline simulation, not live weekday coverage.

For each trip, take one middle stop or three early/middle/late stop occurrences; create a hypothetical 5-minute ETA ending at the scheduled stop arrival plus a uniform synthetic delay of -8, -3, 0, +3 or +8 minutes. Compare with scheduled arrivals using tolerances of ±2, ±5 or ±10 minutes. Count uniquely correct, uniquely wrong, ambiguous and no-candidate outcomes. The generator uses the same relative stop times for all trips of a given pattern; a constant delay therefore shifts all observations together. It is not a realistic distribution of delays, and the results are not empirical accuracy estimates.

Selected Monday results, one observation per trip (three observations give exactly the same results in these selected scenarios):

| Actual synthetic delay | Candidate tolerance | Correct unique | Wrong unique | Ambiguous | None |
|---:|---:|---:|---:|---:|---:|
| 0 min | ±2 min | 5,705 | 0 | 256 | 0 |
| +3 min | ±2 min | 0 | 1,697 | 102 | 4,162 |
| +3 min | ±5 min | 1,922 | 0 | 4,039 | 0 |
| +8 min | ±5 min | 0 | 2,807 | 2,731 | 423 |
| +8 min | ±10 min | 130 | 0 | 5,831 | 0 |

At +8 min with ±5 min tolerance, 47.1% of all weekday trip templates are uniquely assigned to the wrong trip. Increasing tolerance includes the correct trip but leaves 97.8% ambiguous at +8 min / ±10 min. The Saturday and holiday experiments show the same fundamental limitation. The full scenario matrix is in [aggregate JSON](realtime-trip-matching-sample-2026-12-26.json).

**Conclusion:** neither closest departure nor a unique candidate from an arbitrarily narrow window is safe. Multiple stop predictions sampled for the same variant cannot remove a shared timing offset. Geometry alone is not a trip identifier either, since simultaneous buses on the same pattern share the route.

## Next technical path

1. Prioritize VehiclePositions separately. Per the [GTFS-RT reference](https://gtfs.org/documentation/realtime/reference/#message-vehicleposition), the vehicle's trip descriptor can be omitted/incomplete if the actual trip is unresolved; do not make up a trip ID, next stop or position-fix timestamp. Route/variant metadata can remain research-side until appropriate mapping is confirmed. Verify GPS timestamp/freshness, ID stability, permissions and deduplication before publication.
2. Seek an operator-provided departure/trip assignment, vehicle duty/block identifier or equivalent. Revisit APK/UI semantics for the ETA unit and timestamps, not private operations or embedded credentials.
3. If no assignment exists, test an authorized bounded observation around first/terminal stops, with GPS progress and observed departures, direction and vehicle/variant continuity. A terminal event is a potential anchor, not guaranteed proof (late starts and overtaking still possible). Maintain unresolved states; if a vehicle can be assigned more than one trip or multiple vehicles are assigned the same trip, withhold the trip match. Evaluate against independent ground truth.
4. Only then derive TripUpdates. The [GTFS-RT reference](https://gtfs.org/documentation/realtime/reference/#message-tripupdate) requires a resolved trip descriptor; do not emit fake trip identifiers or apply delays computed against the wrong schedule.
5. The official service-notice source remains a separate ServiceAlerts path.

No permission for ongoing live collection or redistribution is inferred from this offline work. No new production polling scheduled.

## Reproduce

From repository root, with the downloaded release asset supplied locally:
```bash
python scripts/research_trip_matching.py build/transcaribe-gtfs.zip --output build/m2m-realtime/trip-matching.json
python -m unittest discover -s tests -p test_research_trip_matching.py -v
```

All eight new synthetic tests pass, including ambiguous/no-match, multi-observation intersection, holiday exceptions, >24h prior service dates, repeated stop occurrences, invalid ETA and inconsistent variant. Existing five probe tests also pass. No external Python dependencies for this experiment.
