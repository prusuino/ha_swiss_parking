# Changelog

## 1.10.2 — 2027-01-01

- **Fixed: one odd record could take a whole city.** A garage entry of Basel, Frauenfeld or St. Gallen in an unexpected form made every garage of that city unavailable. Such an entry is now passed over.
- **Fixed: a chosen P+Rail station could vanish when saving the options.** The list only offered stations that had an estimate at that moment, so a chosen station without one was dropped on saving. Chosen stations now always stay in the list.

## 1.10.1 — 2026-12-27

- **Quality scale: Platinum.** The open rules of Silver, Gold and Platinum are met: tests cover more than 95 % of the code, and the whole code is typed and checked by mypy in strict mode on every push. Entities, names, ids, attributes and settings are as before.
- **Error messages in your language.** When a city's feed cannot be reached or is empty, the entry under *Devices & services* now says so in German, English, French or Italian.
- **Sensor icons come from the integration's icon file.** They look the same as before (car park, full, closed). Only a template that reads the `icon` attribute of a sensor notices: it is now set only for a closed car park, or where you chose an icon yourself.

## 1.10.0 — 2026-12-27

- **New: ask your voice assistant for a parking space.** "Which car park in Basel still has room?", "How full is the P+Rail in Olten?" If your assistant uses a language model with access to Assist, it can now look up the car parks of all six cities and every P+Rail station with an estimate, also those you have not set up. Nothing to set up; it needs Home Assistant 2026.10 or newer. What you have set up is only told where you have exposed one of its sensors.

## 1.9.2 — 2026-12-22

- **Fixed: a car park in Zurich that stayed closed for more than a day changed from "closed" to "unknown".** It now stays "closed".

## 1.9.1 — 2026-12-15

- **README rewritten.** Short highlights at the top, the features as chapters of their own before the installation, then automations and troubleshooting. All links are full links, so they also work where the README is shown outside GitHub.
- Nothing changes in how the integration works.

## 1.9.0 — 2026-11-25

- **New city: St. Gallen.** 14 car parks with free spaces, capacity, status and map markers, from the city's open data portal, which publishes the parking-guidance data again (PLS Parkleitsystem St.Gallen AG, CC BY-NC 4.0: no commercial use). Add the integration again and pick St. Gallen. An area the system does not count (currently Spelteriniplatz) has no number.
- **SBB P+Rail.** Choose it in the list of cities and pick from more than 430 railway stations: one sensor per station with the estimated occupancy of its car park in percent, the load level, the capacity and the typical next 24 hours, plus a map marker. The SBB estimates the occupancy, it does not count free spaces. Refreshed every 30 minutes; the stations can be changed under *Configure*.
- Nothing changes for the other cities.

## 1.8.1 — 2026-11-24

- **Diagnostics without distances.** The diagnostics download no longer contains distances: the state of the map markers (their distance from the home zone), distance sensors and every distance field are redacted, like the coordinates already were. The points they lead to are public, so a handful of distances was enough to work out where they were measured from. If you posted a diagnostics file publicly, consider removing it.
- **In the default catalog.** The integration is now listed in the Marketplace default catalog (formerly the HACS default store): search for it in the Marketplace, no custom repository needed. The README's installation section says so.

## 1.8.0 — 2026-11-24

- **Names the Home Assistant way.** Sensors and map markers are named after their car park below the city's device, so the full name reads *Parkhäuser Bern Bahnhof* (before: *Bahnhof* for the sensor and *Parkhaus – Bahnhof* for the marker). The map markers now belong to the city's device too. The device name comes from the translation files. Entity ids stay the same; names you changed yourself are kept.
- **Status attribute is a fixed value.** The `status` attribute of the sensors is now `open`, `closed` or `unknown` in every language and is shown translated in the UI. ⚠️ Templates or automations that compared it with a translated word (for example `Offen`) need the new value. The map label is unchanged.

## 1.7.0 — 2026-11-24

- **Requires Home Assistant 2024.11 or newer.** The integration already used features of 2024.5 (the declared minimum said 2024.1, where setup would have failed); it now also hands its config entry to the update coordinator, which needs 2024.11.
- **No leftover entities after a restart.** A car park that left its city's feed while Home Assistant was not running no longer stays behind as an unavailable entity; its sensor and map marker are removed at the next start, like they already were while running.
- **Frauenfeld:** the query now reads enough records that no area drops out between two refreshes.
- **Map markers** follow changed coordinates, and the distance follows a moved home location.
- **Clearer errors.** Only network and feed errors count as "feed unreachable"; anything else is logged as an error, and the setup dialog shows "Unexpected error" instead of "cannot connect".
- The quality-scale file now states honestly which rules are not met yet. No change to entities or configuration.

## 1.6.2 — 2026-11-19

- The Home Assistant Marketplace lists the integration under *Local services* and *Vehicles & transport → Cars & EVs*. The repository is marked as made for Switzerland. Nothing changes in how the integration works.

## 1.6.1 — 2026-11-10

- **New icon and logo.** The integration has a new icon and a new logo, now with a variant for the dark theme. They appear under Settings → Devices & services and in the Marketplace. The README gained a header image.

## 1.6.0 — 2026-11-09

- **Version on the service card.** The integration's version now appears on its service card under Settings → Devices & services, where the entities are listed.
- **Repair notices.** A city feed that is unreachable or empty for three refreshes in a row raises a notice under Settings → Repairs; it withdraws itself. No change to entities or configuration.

## 1.5.0 — 2026-11-09

- **Quality scale Bronze.** The integration keeps its coordinator in the config entry's runtime data, the README gained removal instructions and a quality-scale section, and the manifest declares the **bronze** tier. A test suite (timestamp formats of every city, stale-data withdrawal, the Zürich adapter, config flow with probe, unreachable or empty feed and one entry per city) runs on every push. No change to entities or configuration.

## 1.4.1 — 2026-11-06

- **Fixed: the diagnostics download could contain private values.** The entry's unique id went out unredacted: depending on the integration it holds the coordinates of the entry or, for a VKF entry of Swiss Hail Protection, the device serial. The text of the last error could also repeat a request URL. The unique id, the entry title and the entry's name and location fields are now redacted, and only the type of the last error is reported. If you have shared a diagnostics file from the previous version, consider it exposed.

## 1.4.0 — 2026-11-06

- **New: diagnostics download.** The entry menu under **Settings → Devices & services** offers *Download diagnostics*: the entry's configuration, what was last fetched and the current state of its entities, with coordinates, credentials and other personal values redacted and long lists cut. Attach it to an issue report.

## 1.3.1 — 2026-10-26

- Releases now carry the integration as a zip file (`swiss_parking.zip`), and HACS downloads that file instead of the individual files from the repository (`zip_release` in `hacs.json`). No functional change; the download count shown by HACS starts with this release.
- Nothing to do after updating.

## 1.3.0 — 2026-08-29

- **Fixed: a car park that disappears from its city's feed no longer lingers as an unavailable "restored" entity.** Until now only the live entity was removed and its entity-registry entry stayed behind, so after the next restart the car park came back as a permanently unavailable sensor (and map marker) — one more for every car park a feed drops. The registry entry is now removed together with the entity. When the car park returns under its unchanged unique id, Home Assistant restores its previous entity id and your customizations (name, icon, area, labels, visibility) from its record of deleted entities; older Home Assistant versions create it afresh.
- **New: stale data is no longer shown as live.** The sources' own timestamps are now checked: a car park whose record is older than 24 hours reports an unknown number of free spaces (status "unknown") instead of an old one, and for Basel, Bern and Frauenfeld — whose feeds are stamped on every publication — every car park does so as soon as the feed as a whole has not been updated for more than 60 minutes; `last_update` keeps the source's timestamp so you can see how old it is. Zürich and Winterthur only re-stamp a car park when its count changes, so the 60-minute feed rule is not applied to them (a quiet hour without any change would otherwise look like a dead feed). Until now a city that stopped publishing (Frauenfeld's history dataset, Bern's feed-level timestamp) kept its last numbers as "live" indefinitely. Sensors and markers still go unavailable while a feed is unreachable, as before.
- **Changed: the `last_update` attribute is ISO 8601 for every city** (e.g. `2026-08-29T20:37:32+02:00`). Zürich used the RSS date format (`Sat, 29 Aug 2026 18:24:21 GMT`), Bern `29.08.2026 20:37:32`, Winterthur a space-separated form — templates now parse all of them the same way with `as_datetime`. A template that matched one of the old formats needs adjusting.
- **Changed: new map markers get a fixed, language-independent entity id** — `geo_location.parking_<city>_<garage>`, the same pattern as the sensors — instead of one derived from the localized name (`geo_location.parkhaus_…`, `geo_location.car_park_…`). This applies to markers created from now on only: Home Assistant applies a suggested entity id when an entity is first registered, so every marker that already exists keeps the entity id it has. The `source` attribute remains the way to address markers on any instance (see the README).
- **Fixed: English texts in the "Add integration" dialog.** The English translation file was missing, so an instance in English (or any language other than German, French, Italian) showed raw keys such as `cannot_connect` instead of the messages.
- **Nothing to do on your side** unless a template of yours parsed `last_update`. No sensor or marker is renamed, removed or re-created by this update; unique ids are unchanged.
- README: the map-card example now starts with the plain form that works on every supported Home Assistant version; the labelled form (`label_mode: attribute`) is marked as needing Home Assistant 2025.4 or newer. New notes on stale data, the `last_update` format and the removal of vanished car parks. SECURITY.md now describes what the integration actually does: unauthenticated HTTPS requests to the five city feeds, no user data sent, home coordinates used locally only.
- Brand logo: `logo.png` is now the 1x rendition (600×160) and `logo@2x.png` the 2x one; both used to be the same 1200×320 file.

## 1.2.0 — 2026-08-29

- **Fixed: map markers go unavailable while a city's feed is unreachable**, as the sensors already did. Until now a marker kept showing its last known label ("158 free") indefinitely, however stale the number behind it was. It comes back by itself with the next successful update.
- **Fixed: map markers you made visible by hand are no longer hidden again on every restart.** The old code re-applied its "hidden" flag to any marker that had none — which is exactly what unhiding one leaves behind, so the choice never survived a restart. New markers are still hidden by default so they do not flood Home Assistant's auto-generated overview map; existing ones are left alone.
- **Nothing to do on your side.** No entity is renamed, removed or re-created, and every sensor and map marker keeps the entity id it has. The markers' unique ids already include the config entry, so two city entries never compete for the same marker — no migration was needed.
- Documented: a map marker's entity id follows its localized name (`geo_location.parkhaus_…` on a German instance, `geo_location.car_park_…` on an English one), so it differs between installations. The README now shows how to address markers independently of the language — the map card's `geo_location_sources` and the `source` attribute in templates.
- README: the installation instructions now describe the HACS default listing, with a My Home Assistant button that opens the integration directly in HACS.

## 1.1.0 — 2026-07-18

- New: **Frauenfeld** (Stadt Frauenfeld / Kanton Thurgau open data portal).

## 1.0.0 — 2026-07-18

- Initial release: live free-space sensors and map markers for the car parks of Zürich, Basel, Winterthur and Bern.
