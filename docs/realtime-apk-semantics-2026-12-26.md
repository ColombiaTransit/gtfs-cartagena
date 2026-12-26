# Transcaribe GTFS-RT — APK semantics and route-variant coverage

Research date: 26 December 2026. Follow-up to [realtime research](realtime-research-2026-12-26.md). This is an offline analysis of the user-supplied APK and our own GTFS release, supplemented by published operator documentation. No further live endpoint calls, credentials, private operational API access, permanent polling, or new production feed.

## Input and method

- Original user-provided `MIBUS+Transcaribe_1.2_APKPure.xapk`, version 1.2, package `br.com.m2m.meuonibus.transcaribe`, uploaded 25 November 2026.
- XAPK SHA-256 `9ab124e7e7e2626ff0ce581554af5f898b5d22f8587b3ff95cdbbb1118a59057`.
- Embedded base APK SHA-256 `a5bde65b21b3ab6da72433670b052a157550b26091e3f292ee92e61efbe63d32`.
- ZIP inspection and static Dalvik bytecode inspection using Androguard 4.1.3: both classes.dex and classes2.dex inventoried; relevant application/commons classes and Gson SerializedName field annotations examined in classes.dex. The application was not installed or executed. Only the public forecast endpoint keys in assets/config.properties were inspected and recorded; embedded authentication data was not used or copied. Neither APK nor decompiled code is committed here.

## Confirmed semantics

| JSON field | App field / use | Interpretation |
|---|---|---|
| arrivalTime | LinhaOnibus.tempoChegada (String); DateTimeHelper formatter | Integer relative minutes for passenger display |
| latLng.lat / lng | LinhaOnibus.latLong / Coordenada.latitude / longitude | Coordinates plotted on the bus marker, not the stop marker |
| codVehicle | LinhaOnibus.codVeiculo | Public-facing vehicle code; used to select the same bus from variant response |
| busServiceId | LinhaOnibus.idLinha (int) | Numeric route ID |
| patternId | LinhaOnibus.idLinhaSentido (int) | Numeric route variant ID |
| pointLocationId | LinhaOnibus.idPontoLinha (int) | Stop ID |
| acessibilidade | LinhaOnibus.acessibilidade (int) | Any nonzero value is treated as accessible by the UI; do not infer equipment type or formal GTFS accessibility from that alone. |

The details above are traceable to Gson SerializedName annotations in `br.com.m2m.meuonibuscommons.models.LinhaOnibus` and `Coordenada`. In particular, prior observations of movement and ETA countdown now have independent client-code corroboration.

### Arrival time

- `ListaLinhasFragment$LinhasAdapter.getView` reads tempoChegada and invokes `DateTimeHelper.formatHoursMinutes`; `OnibusDetalheFragment$3.setLinha` uses the simple formatter.
- Both formatter methods parse a decimal integer; values <=0 (and parse failures mapped to -1) display the at-stop message, 1 displays the nearby message, >=2 displays minutes, and >=60 is formatted in hours/minutes. For conversion, integer input is multiplied by 60,000 before using millisecond time units.
- Therefore arrivalTime is **minutes**, not seconds, milliseconds, an epoch or an absolute wall-clock time.
- Do not interpret <=0 or invalid input as an observed arrival or proof of a stopped vehicle. One is rounded/qualitative in the UI. The rounding rule, reference epoch of the prediction, server computation age and uncertainty remain unknown; a derived arrival estimate is not an authoritative timestamp.

### Vehicle location

`OnibusDetalheFragment.setBusLocalization` directly plots latLong on the bus marker; `setBusStopLocalization` independently uses latLongPonto, populated from the selected PontoOnibus in `ListaLinhasFragment$LinhasAdapter.getView`. The detail callback updates the bus position on a fresh response. This confirms the app's intended meaning of latLng. It does not prove a specific GPS receiver or age of the coordinate fix.

The model has no field for a GPS fix timestamp, measurement age, exact scheduled trip, block, speed or bearing. The previously observed idVeiculo is returned in the API but is not mapped by this app's LinhaOnibus model; the detail screen follows codVehicle. Their actual stability/uniqueness over days and across operators must be checked before either is adopted as a public FeedEntity ID.

### Client refresh

| Screen | Static seconds field | Value |
|---|---|---:|
| Stop/line predictions | ListaLinhasFragment.SECONDS_CALL_LINES_INFORMATION | 30 s |
| Bus detail | OnibusDetalheFragment.SECONDS_CALL_BUS_INFORMATION | 30 s |

The two startTask() methods call Timer.scheduleAtFixedRate with a zero initial delay and a period of seconds × 1,000. This is the app's selected-screen refresh cadence, not a server update guarantee, fleet-wide rate limit, or permission to replicate the cadence over many stops. `MeuOnibusWS.getPrevisaoPonto` uses 10-second connect and 30-second read timeouts.

## Public forecast endpoints — app call chain verified

The known paths in assets/config.properties and MeuOnibusWS are:

- `forecast/lines/load/forecast/lines/fromPoint/{stopId}/1343`: `getPrevisaoPonto(String)` uses plain HttpURLConnection and parses a JSON array as LinhaOnibus. An asynchronous alternate code path uses the app's authenticated HTTP helper; no auth is needed for the previously successful anonymous observations.
- `forecast/lines/load/all/forecast/{stopId}/{patternId}/1343`: `OnibusDetalheFragment.loadLinhaInformacao` passes codVeiculo, idPonto and idLinhaSentido to `MeuOnibusWS.getLinhaInformacao`; only the latter two integers are substituted into the URL. The callback `MeuOnibusWS$6.onSuccess` scans the JSON array for matching codVehicle, returning the first matching record or null. This confirms stop ID then numeric variant ID, NOT route ID or vehicle ID. The app code uses its authenticated helper for this operation. Prior anonymous probes returned 200/empty in the tested cases; do not infer access rights or retry with embedded credentials.

This means the variant operation is not a fleet-wide endpoint; it is still scoped to a stop and pattern. No additional public all-vehicles operation, dedicated official GTFS-RT protobuf, or independent trip assignment is established from the inspected forecast configuration/call paths and public searches. The departure operation remains a scheduled list (PrevisaoTrajeto fields partidas, primeiraPartida, ultimaPartida), not actual runs.

## Operator-side evidence

- [Official MiBus launch announcement](https://transcaribe.gov.co/index.php/noticia/transcaribe-lanza-oficialmente-su-aplicacion-mibus-transcaribe-para-dispositivos-ios-y-android/), April 2025: describes passenger-facing real-time locations and arrival information.
- [Google Play listing](https://play.google.com/store/apps/details?id=br.com.m2m.meuonibus.transcaribe): names Sonda Mobility and describes the stop/route selection workflow.
- [Transcaribe management report (May 2024), page 156](https://transcaribe.gov.co/Centro%20de%20Documentacion/Acta_Informe%20de%20Gestion_Patricia%20Hernandez%20Guzman_03052024.pdf#page=156): documents MAIOR (Clever Devices) for planning/scheduling and SINÓPTICO PLUS (SONDA) for fleet operations, including position, route progression and runtime. It describes an intended bidirectional API integration, tested export of schedules as JSON into Sinóptico, and work on vehicle blocks. The report explicitly states the integration had not yet entered production at that date. It is not evidence of present-day public API availability or access to actual assignments. This is the most promising **operator contact** path for a supported realtime feed and trip/block identifiers, not a target for private API probing.
- [2023 procurement preliminary analysis, page 30](https://www.transcaribe.gov.co/documentos/Licitaciones%202023/TC-SO-001-2023/ANALISIS%20PRELIMINAR%20SOLICITUD%20DE%20OFERTA%20A%20UNA%20CANTIDAD%20DETERMINADA%20DE%20OFERENTES%20N%20001%20DE%202023.pdf#page=30): sets an interoperability/real-time operations objective, mentioning GTFS as an example. This is not a commitment to publish GTFS-RT.
- [Official open-data GTFS dataset 6xuh-6mkx](https://www.datos.gov.co/Transporte/Datos-de-Operaci-n-del-Sistema-Integrado-de-Transp/6xuh-6mkx) describes scheduled GTFS routes, stops, trips and calendars; it is not a verified realtime endpoint.

## Offline alternative: select representative stops, not all stops

If a supported system-wide operation is unavailable **and** permission for ongoing collection is obtained, representative stops can be studied instead of blindly polling all 646 API points. Using ColombiaTransit's release `v2026.12.23-4` (SHA-256 `be3f7863b59b45390d588e51805b2f63055a695bc8128ce332bafcf4ae026efe`), compute an offline greedy multicover of the 46 static route variants. Only interior stops are eligible per pattern; explicitly no-pickup and names containing descenso are excluded. There are 587 eligible stops.

| Static coverage target | Greedy stops selected | All 46 variants covered? |
|---|---:|---|
| At least one distinct eligible stop per variant | 16 | Yes |
| At least two | 34 | Yes |
| At least three | 53 | Yes |

This is a deterministic heuristic, not a proven optimal solution. The selection represents static stop-to-pattern reachability and no vehicle has been measured by this analysis. It cannot guarantee live predictions, direction/route activity on a given day, all vehicles, or adequate temporal coverage. Results are not a polling plan or authorization. The 16-stop, 34-stop and 53-stop lists with IDs and covered shape_ids are in [coverage JSON](realtime-stop-coverage-2026-12-26.json).

Reproduce offline with `python scripts/research_realtime_stop_coverage.py build/transcaribe-gtfs.zip --output build/m2m-realtime/stop-coverage.json`. Three unit tests pass (`python -m unittest discover -s tests -p test_research_realtime_stop_coverage.py -v`).

## Recommended next gates

1. Request an official supported interface from Transcaribe/SONDA for active vehicles, assignment to scheduled trip/block, source fix time, prediction timestamp, stable IDs, GTFS linkage, permitted reuse and update cadence. Ask whether MAIOR/Sinóptico has an available GTFS-RT export or supported feed.
2. With explicit permission, verify representative live coverage and repeated vehicle identity across stops, sparser sampling and stale observations; never label HTTP receipt time as a GPS fix.
3. Keep VehiclePositions separate from TripUpdates until trip IDs can be established. Do not equate exact numeric ETA units with exact trip identity.
4. No automatic polling or publication is authorized by this research.
