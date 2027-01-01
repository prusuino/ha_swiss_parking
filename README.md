# Swiss Parking

[![marketplace_badge](https://img.shields.io/badge/Marketplace-Default-41BDF5.svg)](https://hacs.xyz/docs/marketplace/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/prusuino/ha_swiss_parking/blob/main/LICENSE)
[![Release](https://img.shields.io/github/v/release/prusuino/ha_swiss_parking)](https://github.com/prusuino/ha_swiss_parking/releases)
[![Validate](https://github.com/prusuino/ha_swiss_parking/actions/workflows/validate.yml/badge.svg)](https://github.com/prusuino/ha_swiss_parking/actions/workflows/validate.yml)
[![Tests](https://github.com/prusuino/ha_swiss_parking/actions/workflows/tests.yml/badge.svg)](https://github.com/prusuino/ha_swiss_parking/actions/workflows/tests.yml)
[![Home Assistant](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2Fprusuino%2Fha_swiss_parking%2Fmain%2Fhacs.json&query=%24.homeassistant&label=Home%20Assistant&suffix=%2B&color=41BDF5)](https://www.home-assistant.io/)
[![Quality scale](https://img.shields.io/badge/Quality%20Scale-Platinum-e5e4e2.svg)](https://developers.home-assistant.io/docs/core/integration-quality-scale/)
[![Downloads](https://img.shields.io/github/downloads/prusuino/ha_swiss_parking/total?label=Downloads&color=brightgreen)](https://github.com/prusuino/ha_swiss_parking/releases)
<a href="https://www.buymeacoffee.com/prusuino"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me a Coffee" height="20"></a>

![Swiss Parking](readme_header.png)

A Home Assistant custom integration that shows the live number of free parking spaces in the car parks of Swiss cities, sourced from each city's official parking-guidance system (Parkleitsystem).

## Highlights

- **Free spaces, live**: one sensor per car park with status, capacity and occupancy, refreshed every 2 minutes from the city's official parking-guidance system.
- **Six cities so far**: Zürich, Basel, Winterthur, Bern, Frauenfeld and St. Gallen — one entry per city.
- **SBB P+Rail**: the estimated occupancy of the car parks at more than 400 railway stations all over Switzerland, with the typical next 24 hours; you pick the stations.
- **On the map**: a marker per car park, labelled with the number of free spaces, with a fixed entity id that is the same in every language.
- **Follows the city**: car parks that appear in or disappear from a feed are picked up automatically.
- **Honest about age**: a record older than 24 hours is not shown as live, and every city reports its last update in the same ISO 8601 form.
- **Set up in a minute**: pick a city, the feed is probed before the entry is created; German, English, French and Italian; diagnostics download.
- **Ask your voice assistant**: with a language model behind it, it knows which car park still has room ([how it works](https://github.com/prusuino/ha_swiss_parking#voice-assistant)).

![Example dashboard for Zurich with the free spaces per car park, a ranking and the history of the last 24 hours](docs/dashboard.png)

[![Open in Marketplace](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=prusuino&repository=ha_swiss_parking&category=integration)

## Supported cities

| City | Car parks | Source |
|---|---|---|
| Zürich | ~37 | PLS Parkleitsystem Stadt Zürich (RSS, CC-0) |
| Basel | 17 | Kanton Basel-Stadt open data portal (JSON) |
| Winterthur | 13 | Stadtplan Winterthur (WFS) |
| Bern | ~12 | Berner Parkhäuser (XML) |
| Frauenfeld | 7 | Stadt Frauenfeld / Kanton Thurgau open data portal (JSON) |
| St. Gallen | 14 | City of St. Gallen open data portal (JSON, CC BY-NC 4.0) |
| SBB P+Rail | 430+ stations | opentransportdata.swiss (JSON), **estimated** occupancy |

There is no national aggregator for parking data in Switzerland — each city publishes its own feed in its own format, so each city has its own small adapter. Other cities either publish no machine-readable real-time feed at all, or their feed requires an access token (Geneva). New adapters are welcome — open an issue if your city publishes a feed.

## What it provides

One config entry per city (add the integration again for another city):

| Entity | Type | Description |
|---|---|---|
| `sensor.parking_<city>_<garage>` | Sensor | State = currently free spaces of one car park. Attributes: status (`open` / `closed` / `unknown`, shown translated in the UI), capacity, occupancy %, address, link, coordinates, last update (ISO 8601). |
| `geo_location.parking_<city>_<garage>` (markers created before 1.3.0 keep their localized id — see [Addressing the map markers](https://github.com/prusuino/ha_swiss_parking#addressing-the-map-markers)) | Geo-location | One map marker per car park with known coordinates, labeled with the live number of free spaces ("158 free") or "Closed", refreshed in place on every update; the marker goes unavailable while the city's feed is unreachable. State = distance from your Home Assistant home zone (km). Attributes: status label, free, total, address, link, last update (ISO 8601). Zürich's feed contains no coordinates, so Zürich creates sensors only. Frauenfeld reports open surface lots (no open/closed state). |

Data refreshes every 2 minutes (P+Rail: every 30 minutes). Garages appearing in or disappearing from a feed are picked up automatically.

## SBB P+Rail

Choose **SBB P+Rail** in the list of cities, then the stations you want. Each station gets

| Entity | Description |
|---|---|
| `sensor.parking_sbb_p_rail_<station>` | Estimated occupancy in percent. Attributes: `level` (`low` / `medium` / `high` / `unknown`), capacity (`total`), `forecast` (the typical occupancy of the next 24 hours: a list of `time` and `occupancy_percent`), address, coordinates, link, last update. The forecast is not stored in the history. |
| `geo_location.parking_sbb_p_rail_<station>` | Map marker, labelled with the estimate ("≈ 62 %"). |

The SBB does not count cars at these car parks: the value is **an estimate**, so there is no number of free spaces. The source file is rebuilt every half hour and holds all stations (under 1 MB per download); the integration picks yours locally. Only stations with an estimate or a forecast are offered. Other stations can be chosen later under **Configure**; a station you have already chosen stays in that list even while it has no estimate. An estimate from a file older than three hours is not shown.

## Addressing the map markers

Since 1.3.0 a new map marker gets the same fixed, language-independent entity id as its sensor: `geo_location.parking_<city>_<garage>`. Markers that existed before keep the id they have — Home Assistant applies a suggested id only when an entity is first registered — and those ids were derived from the localized name: the same car park is `geo_location.parkhaus_bahnhof_parking` on a German instance and `geo_location.car_park_bahnhof_parking` on an English one (French `geo_location.parking_…`, Italian `geo_location.parcheggio_…`). A card or template written against one of those ids does not carry over to another instance, so do not address markers by entity id — use their `source` attribute, which is always `swiss_parking`:

- **Map card** — `geo_location_sources` draws every marker of this integration (also the ones hidden from the auto-generated overview) and follows car parks as they come and go:

  ```yaml
  type: map
  geo_location_sources:
    - swiss_parking
  ```

  On Home Assistant 2025.4 or newer the source can be given as an object, which puts the live number of free spaces on the marker label:

  ```yaml
  type: map
  geo_location_sources:
    - source: swiss_parking
      label_mode: attribute
      attribute: status
  ```

- **Templates** — filter the `geo_location` domain on the `source` attribute instead of naming entities:

  ```jinja
  {{ states.geo_location
     | selectattr('attributes.source', 'eq', 'swiss_parking')
     | rejectattr('attributes.free', 'none')
     | selectattr('attributes.free', 'gt', 0)
     | map(attribute='name') | list }}
  ```

  This lists the car parks with at least one free space, in any language.

What does stay the same in every language is a marker's unique id (config entry + garage id), which is what the entity registry keys on — so renaming a marker or changing its visibility in the registry survives restarts and updates.

The map markers are hidden from Home Assistant's auto-generated default dashboard (which would draw every `geo_location` entity in the system); a Map card with `geo_location_sources` as above shows them regardless. This only applies when a marker is first created — one you made visible yourself stays visible.

## Voice assistant

If your voice assistant uses a language model (one of Home Assistant's conversation integrations for cloud or local models, with **Assist** selected under *Control Home Assistant*), it can look for a parking space by itself, from Home Assistant 2026.10 on. There is nothing to configure. Ask for example:

- "Which car park in Basel still has room?"
- "How many spaces are free at the Bern railway station car park?"
- "How full is the P+Rail in Olten usually at eight in the morning?"

It works for all six cities and for every P+Rail station with an estimate, not only for the ones you have set up. Good to know:

- **Other towns are not covered.** The assistant is told so and says it, instead of guessing.
- **P+Rail is an estimate.** Nothing is counted there, so it gets a percentage and never a number of free spaces.
- **Sparing.** A city you have not set up is read when you ask and kept for two minutes, the P+Rail file for half an hour.
- **Your own cities and stations.** If you expose one of their sensors to the assistant (**Settings → Voice assistants → Expose**), the language model is told their names, so "is there still room?" works. Without that, they are not passed on. What you ask, and the answers, go to the model you have chosen.
- **Not without a language model.** Home Assistant's built-in assistant only understands fixed sentences and does not use this.

## Use cases

- **Before you leave**: a dashboard with the car parks near your destination, or the one with the most room in a city.
- **On the way**: a notification when your usual car park is nearly full, so you drive to another one or take the train.
- **Park and ride**: the typical occupancy of a station's P+Rail car park over the next 24 hours tells whether the later train still works.
- **On the map**: the car parks of a city with their number of free spaces (not in Zürich, whose feed has no positions).

## Automations

The state of a car park's sensor is its number of free spaces, so a numeric trigger is all it takes. Replace the entity id with one of yours.

**A word when a car park is nearly full**:

```yaml
alias: Car park nearly full
triggers:
  - trigger: numeric_state
    entity_id: sensor.parking_bern_bahnhof
    below: 20
actions:
  - action: persistent_notification.create
    data:
      message: "Only {{ states('sensor.parking_bern_bahnhof') }} free spaces left."
```

For a list of all car parks with free spaces, see the template under [Addressing the map markers](https://github.com/prusuino/ha_swiss_parking#addressing-the-map-markers).

## Language

Device names, the status of a car park and the map labels follow your Home Assistant language — German, English, French, and Italian are supported, with English as the fallback. Every sensor and map marker is named after its car park as the city's feed spells it, below the city's device (for example *Parkhäuser Bern Bahnhof*). Entity ids do not depend on the language.

## Installation

### Home Assistant Marketplace (recommended)

1. Open **Settings → Marketplace** (Home Assistant 2026.11 or newer; on older versions open **HACS**), search for **"Swiss Parking"** and download it — or use the button, which opens the integration directly in your Marketplace:

   [![Open in Marketplace](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=prusuino&repository=ha_swiss_parking&category=integration)

2. Restart Home Assistant.

The integration is listed in the Marketplace default catalog (formerly the HACS default store), so no custom repository is needed.

### Manual

1. Copy the `custom_components/swiss_parking` folder into your Home Assistant `config/custom_components/` directory.
2. Restart Home Assistant.

## Setup

1. Go to **Settings → Devices & Services → Add Integration**.
2. Search for **"Swiss Parking"**.
3. Pick a city (or SBB P+Rail and then the stations) — the feed is probed live before the entry is created. Add the integration again for another city.

## Removal

1. **Settings → Devices & services → Swiss Parking**, open the entry's menu (⋮) and choose **Delete**; repeat for every city. The entities, their history, the map markers and the device go with the entry.
2. Remove the integration itself in the **Marketplace** (or HACS), then restart Home Assistant. With a manual installation, delete `custom_components/swiss_parking` instead.

## Troubleshooting

- **All sensors and markers of a city are unavailable.** The city's feed is unreachable; they recover on the next successful update. After three failed refreshes in a row a notice appears under **Settings → Repairs**.
- **A car park reports "unknown" instead of a number.** Its record in the feed is older than 24 hours, or, for Basel, Bern, Frauenfeld and St. Gallen, the whole feed has not been updated for more than 60 minutes. The attribute `last_update` shows how old the record is. A car park in Zürich that is closed for days keeps its status "closed"; only its number is withdrawn.
- **Zürich has no map markers.** Zürich's feed contains no coordinates, so there are sensors only.
- **The map markers are not on my dashboard.** They are hidden from the auto-generated default dashboard; a Map card with `geo_location_sources` shows them (see [Addressing the map markers](https://github.com/prusuino/ha_swiss_parking#addressing-the-map-markers)).
- **A card or template that names a marker shows nothing on another instance.** Markers created before 1.3.0 have an entity id derived from the localized name; address them by their `source` attribute instead (see [Addressing the map markers](https://github.com/prusuino/ha_swiss_parking#addressing-the-map-markers)).
- **There is no occupancy percentage.** Not every source reports the capacity of every car park; the percentage is only set where it does.
- **P+Rail shows a percentage and no free spaces.** The value is an estimate, as nothing is counted at these car parks, and an estimate from a file older than three hours is not shown (see [SBB P+Rail](https://github.com/prusuino/ha_swiss_parking#sbb-prail)).
- **A car park has disappeared.** It is no longer in its city's feed and was removed with its registry entry; it comes back when the feed lists it again.
- **Something else.** Attach the entry's **Download diagnostics** file to an [issue](https://github.com/prusuino/ha_swiss_parking/issues); look through it first, as entity ids and names stay readable.

## Quality scale

The integration declares **Platinum** on the [Home Assistant integration quality scale](https://developers.home-assistant.io/docs/core/integration-quality-scale/). Bronze: a config flow with tests, unique ids for every entity, brand images, installation and removal instructions, a connection check before an entry is created, no duplicate entries, runtime data on the config entry. Silver on top of it: the sensors and map markers go unavailable and say so in the log while a city's feed cannot be reached, entries unload cleanly, the setup and the P+Rail options are documented, parallel updates are declared, and the tests cover more than 95 % of the code (the test workflow fails below that). Gold on top of that: a device per entry, a diagnostics download, repair notices, car parks that leave a feed removed with their registry entries, device names, attribute values and error messages from the translation files in German, English, French and Italian, the sensor icons in `icons.json` (the lock of a closed car park and the map markers keep the icon that follows their status), and documentation of the data updates, use cases, examples, known limitations and troubleshooting. Every entity is a primary value, so none is disabled by default. Platinum on top of that: no Python dependencies and Home Assistant's own web session for every request, and the whole code is typed and checked by mypy in strict mode on every push. The tier is self-assessed, as it is for every custom integration; the per-rule status is in `custom_components/swiss_parking/quality_scale.yaml`.

## Notes and known limitations

- **Repairs.** When a city's feed has not answered, or returned no car parks, for three refreshes in a row, a notice appears under **Settings → Repairs**; it disappears on its own with the next successful refresh.
- The Bern feed identifies most garages only by code (P01…P10); the integration maps these to their real names and coordinates as published on the operator's own site.
- Capacity ("total") is not reported by every source for every garage; the occupancy percentage attribute is only set where it is.
- A malformed entry in a source feed is skipped and never breaks the whole update.
- If a city's feed is unreachable, its sensors and map markers go unavailable rather than showing stale numbers; they recover on the next successful update.
- Stale data is not shown as live either: the sources' own timestamps are checked. A car park whose record is older than 24 hours reports an unknown number of free spaces (status "unknown") instead of an old one; `last_update` keeps the source's timestamp so you can see how old it is. For Basel, Bern, Frauenfeld and St. Gallen, whose feeds are stamped on every publication, every car park is withdrawn this way as soon as the feed as a whole has not been updated for more than 60 minutes. Zürich and Winterthur only re-stamp a car park when its count changes, so a quiet hour without any change is normal there; the 60-minute feed rule is therefore not applied to those two cities, and the per-car-park limit is deliberately generous for the same reason. A closed car park there keeps the status "closed" however old its record is, as long as the feed itself still changes.
- The `last_update` attribute is ISO 8601 with a time-zone offset for every city (e.g. `2026-08-29T20:37:32+02:00`), whatever format the source uses, so `as_datetime` works on it in templates.
- A car park that disappears from its city's feed is removed together with its entity-registry entry, so it does not linger as an unavailable "restored" entity. When it reappears under the same unique id, Home Assistant restores its previous entity id and your customizations (name, icon, area, labels, visibility) from its record of deleted entities; older Home Assistant versions create it afresh.
- **Download diagnostics** (entry menu under **Settings → Devices & services**) gives the entry's configuration, what the integration last fetched and the current state of its entities, with coordinates, distances, credentials and the entry's title and unique id redacted. Entity ids and names stay readable and can contain a place or stop name, so look through the file before attaching it to a public issue.

## Data sources & license

See [NOTICE.md](https://github.com/prusuino/ha_swiss_parking/blob/main/NOTICE.md) for the per-city data sources and their attribution requirements. The integration sets the appropriate `attribution` attribute on every entity. For Bern, the operator requires a link to [www.parking-bern.ch](https://www.parking-bern.ch) — the integration carries it as an entity attribute; please keep it visible if you republish the data. The St. Gallen data is licensed [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/): it may not be used commercially.

## Disclaimer

This is an unofficial integration, not affiliated with, endorsed by, or supported by any of the cities, their parking-guidance system operators, or the garage operators. Displayed availability may lag behind reality; no guarantee is given for correctness or availability of the data.

## License

[MIT](https://github.com/prusuino/ha_swiss_parking/blob/main/LICENSE) — the license covers this integration's code only, not the data provided by the sources.

## Related integrations

More Home Assistant integrations from the same author:

- [Swiss Waters](https://github.com/prusuino/ha_swiss_waters) — live water temperature, water level, discharge and flood danger levels of Swiss rivers and lakes
- [Swiss Charging Stations](https://github.com/prusuino/ha_swiss_charging_stations) — real-time availability and prices of public EV charging stations in Switzerland
- [Austrian Charging Stations](https://github.com/prusuino/ha_austrian_charging_stations) — real-time availability of public EV charging stations in Austria
- [Swiss Transport](https://github.com/prusuino/ha_swiss_transport) — live public-transport departure boards and saved connections
- [Swiss Electricity Price](https://github.com/prusuino/ha_swiss_electricity_price) — electricity tariffs of any Swiss grid operator (ElCom)
- [Swiss Solar Reference Price](https://github.com/prusuino/ha_swiss_solar_reference_price) — the Swiss solar reference market price (SFOE)
- [Swiss Earthquakes](https://github.com/prusuino/ha_swiss_earthquakes) — recent Swiss earthquakes on the built-in map
- [Swiss Public Alerts](https://github.com/prusuino/ha_swiss_public_alerts) — official Swiss public alerts (Alertswiss) with home-location matching
- [Swiss Avalanche Bulletin](https://github.com/prusuino/ha_swiss_avalanche_bulletin) — the official SLF avalanche bulletin for your location
- [Innoxel Master 3](https://github.com/prusuino/ha_innoxel_master3) — local control of the Innoxel Master 3 home-automation system
- [Swiss Hail Protection](https://github.com/prusuino/ha_swiss_hail_protection) — Swiss hail warnings for your blinds: the official VKF hail-protection signal or the MeteoSwiss hail radar around your location
- [Swiss Lottery](https://github.com/prusuino/ha_swiss_lottery) — the latest Swiss Lotto, EuroMillions and EuroDreams draws from Swisslos, your tickets checked against every draw, with a dashboard card
- [Swiss Meteo](https://github.com/prusuino/ha_swiss_meteo) — MeteoSwiss open data: local forecast, live station values, official warnings, pollen, station history and dashboard cards
- [Swiss Solar Forecast](https://github.com/prusuino/ha_swiss_solar_forecast) — PV production forecast from the MeteoSwiss local forecast and the Sonnendach solar cadastre
- [Marstek Venus Surplus Control](https://github.com/prusuino/ha_venus_surplus_control) — runs a Marstek Venus battery from PV surplus, also next to an inverter battery
- [Swiss Shared Mobility](https://github.com/prusuino/ha_swiss_shared_mobility) — shared bikes, e-scooters and cars available near you in Switzerland
- [RD30 Digital Interface](https://github.com/prusuino/ha_rd30) — 30 contact inputs of an AK MODUL-BUS RD30 over a serial device server
- [Swiss Webcams](https://github.com/prusuino/ha_swiss_webcams) — the weather cameras of MeteoSwiss and any webcam of your own, with a card for panoramas

## Support

If this integration is useful to you, you can support its development:

<a href="https://www.buymeacoffee.com/prusuino"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me A Coffee" height="41"></a>
