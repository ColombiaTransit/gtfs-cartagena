# GTFS Cartagena

GTFS feed for Transcaribe, the mass transit system of Cartagena de Indias, Colombia: 24 trunk, pre-trunk, feeder and complementary routes.

| Download | Contents |
|---|---|
| [gtfs-cartagena-metropolitana.zip](https://github.com/ColombiaTransit/gtfs-cartagena/releases/latest/download/gtfs-cartagena-metropolitana.zip) | Transcaribe and the city buses, with shared stops. Best for a trip planner |
| [transcaribe-gtfs.zip](https://github.com/ColombiaTransit/gtfs-cartagena/releases/latest/download/transcaribe-gtfs.zip) | Transcaribe only |

Do not load both: all trips of Transcaribe would then be there twice.

This feed is unofficial. Departures from the first stop are the planned times of Transcaribe. The times at all other stops are estimates. The [release notes](https://github.com/ColombiaTransit/gtfs-cartagena/releases/latest) list all assumptions. The city buses (*transporte público colectivo*) come from [gtfs-cartagena-urbanas](https://github.com/ColombiaTransit/gtfs-cartagena-urbanas), which also has its own release and notes. They are much less certain.

## Sources

- **Mi Bus Transcaribe**, the app of Transcaribe: routes, stops, lines and departures. See the [notes on its API](docs/mibus-transcaribe-api.md). Rights were settled on 26 November 2026.
- **GraphHopper with OpenStreetMap:** running times. © OpenStreetMap contributors, [ODbL](https://www.openstreetmap.org/copyright).
- **Datos Abiertos Cartagena** (CC BY) and the news and route maps on transcaribe.gov.co: used for checks and station names.

## Building and releasing

```sh
pip install -r requirements.txt
python scripts/build_gtfs.py
python -m unittest discover -s tests
```

This writes `build/transcaribe-gtfs.zip`. The calendar covers 26 weeks from the build date; use `--start` for another date.

*Build and validate GTFS* does the same with the MobilityData validator. *Release GTFS* publishes the feed when the data or scripts change on `main`, and every month to extend the calendar. The download addresses stay the same.

Both workflows also build the city bus feed from the `main` branch of its repository and join the feeds with `scripts/merge_feeds.py`. A change in the city bus feed reaches the combined feed with the next monthly release. To have it at once, start *Release GTFS* by hand.

## Updating the timetable

1. Start *Fetch Mi Bus Transcaribe API snapshot*. Without dates it takes the last working day, Saturday and Sunday. The newest date of each day type goes into the feed.
2. If stops or lines have changed, start *Running times with GraphHopper*.
3. Start *Release GTFS*, or wait for the monthly release.

The timetable of 2, 5 and 6 December 2026 was the same as that of November, so the new buses of 30 November did not change it.

## Files

| Path | Contents |
|---|---|
| `raw/m2m/` | Snapshot of the app: routes, stops, lines and departures per date |
| `data/running_times.csv` | Running time between stops |
| `data/cycle_times.csv` | Round trip time per route, to scale the running times |
| `data/name_words.csv`, `data/headsigns.csv` | Corrected names and destinations |
| `data/service_changes_news.csv` | Detours and special days from the news (not in the feed) |
| [docs/gtfs-design.md](docs/gtfs-design.md) | Model of the feed, ids and assumptions |
| [docs/stop-positions.md](docs/stop-positions.md) | Earlier work with open data and route maps |
| [docs/onderzoek.md](docs/onderzoek.md) | Research notes, in Dutch |

## Realtime research

[GTFS-RT research kickoff](docs/realtime-research-2026-12-26.md) — earlier forecast API evidence, current recheck and open questions. No realtime feed is running.

[Vehicle identity, deduplication and offline GTFS-RT prototype](docs/realtime-vehicle-identity-2026-12-26.md) — bounded cross-stop observations, release joins and synthetic protobuf validation.

## Next steps

- Find out if the detours of X103 and X104 still apply ([#33](https://github.com/ColombiaTransit/gtfs-cartagena/issues/33)).
- Add special days, such as 31 December.
- Improve the city buses: see the next steps in [gtfs-cartagena-urbanas](https://github.com/ColombiaTransit/gtfs-cartagena-urbanas).
