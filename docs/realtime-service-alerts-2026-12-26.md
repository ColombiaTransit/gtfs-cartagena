# Transcaribe GTFS-RT ServiceAlerts research — 2026-12-26

## Official source and scope

The operator already publishes service notices via WordPress. The existing
`scripts/fetch_news.py` and `data/service_changes_news.csv` are useful for
discovery, but the CSV is not an authoritative live status API.

Two bounded GET requests on 2026-12-26:
- `https://transcaribe.gov.co/index.php/wp-json/wp/v2/noticia?per_page=25&_fields=id,date,modified,slug,link,title,content`: 25 posts returned; latest date 2026-11-28.
- Same endpoint with `after=2026-11-28T23:59:59&per_page=10&_fields=id,date,link,title`: HTTP 200, X-WP-Total=0, response `[]`.

This does not prove that the system had no later service changes. Official notices
refer to the operator's WhatsApp channel for operational updates:
https://whatsapp.com/channel/0029VawqMjFEKyZDzUcLa53Y — not queried;
no access, API or redistribution permission established for this channel.
The WordPress source is delayed/incomplete as a real-time source.

## Existing CSV review

44 records: 15 route suspensions, 14 detours, 13 service-day changes, one
extra stop, one extra trip. Four rows have no end date (X103 twice and X104
twice); no automatic indefinite alerts should be generated. X104 January
2026 is known to have been superseded by a March notice, but the latter has
no verified closure either. X106-ext appears in 14 records; C016 in four
and EXTRA in one. These are not exact route_short_name matches in the
current GTFS. An extension suspension must not cancel the parent X106.
Never silently drop unknown selectors or convert them into a systemwide
alert. The source typo in the Independence schedule concerning feeder
closing time must not be used to fabricate precise intervals.

## Manually reviewed proof of concept

Six independently reviewed alert entities from three official notices in
`realtime-alerts-sample-2026-12-26.json` (Spanish summaries, dates interpreted
in America/Bogota; not automatic extraction):

- [Ironman notice 10234](https://transcaribe.gov.co/index.php/noticia/programe-sus-viajes-con-antelacion-este-domingo-transcaribe-activa-desvios-por-el-ironman-70-3/):
  2026-11-29 05:30–12:00 COT (10:30–17:00 UTC), DETOUR; separate route groups
  for eight Centro/Bocagrande routes, T102 and C001.
- [Parade notice 10215](https://transcaribe.gov.co/index.php/noticia/durante-todo-el-jueves-transcaribe-activa-desvio-en-su-ruta-t102-portal-crespo/):
  2026-11-12 entire calendar day, DETOUR for T102.
- [Independence notice 10211](https://transcaribe.gov.co/index.php/noticia/estos-son-los-cambios-en-la-operacion-de-transcaribe-durante-las-fiestas-de-la-independencia/):
  NO_SERVICE for explicitly named entire routes on civic weekdays Nov 11–12
  and Nov 13; X106 extension is noted in text, not selected as a whole route.
  Regular Saturday/Sunday and the holiday were not selected for this proof
  of concept; compare the actual static calendars before generating alerts
  for a scheduled service-day change.

The November 30 free-fare news (10231) is outside the disruption test.
No stop-level selectors: exact station/stop and variant relationships
require separate confirmation. Route-level detour is a general warning
and does not imply every stop or direction is affected. OTHER_CAUSE is
used for event/civic changes rather than asserting an incident cause.

## Static binding and local replay

Static release `v2026.12.23-4`, SHA256
`be3f7863b59b45390d588e51805b2f63055a695bc8128ce332bafcf4ae026efe`.
Valid 2026-12-23 through 2027-06-23. Historical notices predate coverage:
the join verifies current identifiers only, not the actual historical GTFS.
The script refuses dates outside coverage unless explicit historical
replay is enabled. Exact short-name-to-route-ID mapping is required.
GTFS-RT 2.0 FULL_DATASET; stable IDs; Spanish header/description and source
URL; finite impact window, used also as active_period for this prototype.
For simplicity it is shown only during the actual impact interval, not
in advance; future production should separately model announcement times.

| Route | route_id |
|---|---|
| T101 | 9905 |
| T103 | 9907 |
| X101 | 9910 |
| X102 | 9908 |
| X103 | 9909 |
| X104 | 9911 |
| X105 | 9912 |
| X106 | 9913 |
| T102 | 9906 |
| C001 | 9902 |

Local protobuf outputs:
- 2026-11-29 06:00 COT, historical replay: 3 alerts, 10 distinct route IDs, 1166 bytes.
- 2026-11-29 12:00 COT: 0 alerts, 15 bytes.
- 2026-12-26 12:00 COT, normal as-of validation: 0 alerts, 15 bytes.
  Empty means no eligible reviewed notice, not verified normal operation.

Run (optional dependency, no network requests from script):
```sh
python -m pip install gtfs-realtime-bindings==3.0.0
python -m unittest discover -s tests -p test_research_service_alerts.py -v
python scripts/research_service_alerts.py --gtfs build/transcaribe-gtfs.zip \
  --notices docs/realtime-alerts-sample-2026-12-26.json \
  --as-of 2026-11-29T06:00:00 --historical-replay \
  --output /tmp/transcaribe-research-alerts.pb
```
9 local unit tests passed with installed bindings. No binary committed,
no service polling, no publication and no change to the static feed.

## Production prerequisites

Confirm permission for the chosen realtime data and an official up-to-date
source or operator-provided endpoint. Add verified revision/retraction and
source freshness handling; report unavailable/unknown rather than a false
all-clear; review ambiguous times, scope and long-running changes before
generation; verify actual static feed calendar/route/stop IDs; separate
announcements and effect intervals; validate generated feed and monitor.
Do not publish this sample, use it for scheduled alerts, or subscribe to
WhatsApp automatically. Spec:
https://gtfs.org/documentation/realtime/feed-entities/service-alerts/
and https://gtfs.org/documentation/realtime/reference/.
