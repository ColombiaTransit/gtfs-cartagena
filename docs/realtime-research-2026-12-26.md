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
