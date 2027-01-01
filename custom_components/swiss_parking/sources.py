"""Per-city data source adapters.

Each adapter fetches one city's live parking-guidance feed and returns a
normalized dict keyed by a stable per-garage id:

    {
        "id": str,            # stable id, used in unique_ids
        "name": str,          # display name of the garage
        "free": int | None,   # currently free spaces
        "total": int | None,  # capacity, None if the source doesn't report it
        "status": str,        # STATUS_OPEN / STATUS_CLOSED / STATUS_UNKNOWN
        "latitude": float | None,
        "longitude": float | None,
        "address": str | None,
        "link": str | None,
        "last_update": str | None,  # source timestamp, ISO 8601 with offset (raw text if unparseable)
    }

There is no national aggregator for parking data (unlike ich-tanke-strom.ch
for EV chargers) — every city publishes its own feed in its own format, so
each gets a small dedicated parser. All feeds are public and unauthenticated.

Timestamps are normalised by _timestamp(), and async_fetch_city() finally
withdraws numbers whose source timestamp is too old to be live (mark_stale).
"""
from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import datetime, timedelta, timezone, tzinfo
from email.utils import parsedate_to_datetime
from typing import Any

import aiohttp
from aiohttp import ClientTimeout
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify

from .const import (
    CITY_BASEL,
    CITY_BERN,
    CITY_FRAUENFELD,
    CITY_STGALLEN,
    CITY_WINTERTHUR,
    CITY_ZURICH,
    FETCH_TIMEOUT_SECONDS,
    STALE_FEED_MINUTES,
    STALE_GARAGE_HOURS,
    STATUS_CLOSED,
    STATUS_OPEN,
    STATUS_UNKNOWN,
)

_LOGGER = logging.getLogger(__name__)

ZURICH_URL = "https://www.pls-zh.ch/plsFeed/rss"
BASEL_URL = "https://data.bs.ch/api/explore/v2.1/catalog/datasets/100088/records?limit=100"
WINTERTHUR_URL = (
    "https://stadtplan.winterthur.ch/wms/Parkleitsystem"
    "?Service=WFS&Version=1.1.0&Request=GetFeature&TypeName=ms:ParkleitsystemLayer"
)
BERN_URL = "https://www.parking-bern.ch/parkdata.xml"
# What a feed can raise when it is down, slow or answers with something
# unexpected. Anything else is a bug and must not be hidden as "unreachable".
FETCH_ERRORS = (aiohttp.ClientError, OSError, ET.ParseError, ValueError, KeyError, TypeError)
# What a single record of a JSON feed can raise when it is not what the feed
# usually carries (null, a field of another type). Such a record is skipped;
# the other garages of the feed stay.
RECORD_ERRORS = (AttributeError, KeyError, TypeError, ValueError)

FRAUENFELD_URL = (
    "https://data.tg.ch/api/explore/v2.1/catalog/datasets/frauenfeld-1/records"
    "?limit=100&order_by=-timestamp"
)

STGALLEN_URL = (
    "https://daten.stadt.sg.ch/api/explore/v2.1/catalog/datasets/"
    "freie-parkplatze-in-der-stadt-stgallen-pls/records?limit=100"
)

# The Bern feed identifies most garages only by code (P01...P10). Names and
# coordinates taken from the operator's own site (www.parking-bern.ch),
# extracted 2026-07-18. Unknown names pass through as-is.
BERN_GARAGES = {
    "P01": ("Bahnhof Parking", 46.949712, 7.4385273),
    "P02": ("Metro Parking", 46.949566, 7.4442887),
    "P03": ("Rathaus Parking", 46.949149, 7.4520349),
    "P04": ("Parking City West", 46.946988, 7.4348151),
    "P05": ("Mobiliar Parking", 46.945215, 7.437787),
    "P06": ("Casinoparking", 46.946885, 7.4478077),
    "P08": ("expo Parking", 46.957102, 7.4677419),
    "P09": ("Parkplatz BERNEXPO", 46.96077, 7.4670392),
    "P10": ("Kursaal Parking", 46.952943, 7.448015),
    "P+R": ("Park + Ride Neufeld", 46.963428, 7.4321007),
}


async def _fetch_text(hass: HomeAssistant, url: str) -> str:
    session = async_get_clientsession(hass)
    async with session.get(url, timeout=ClientTimeout(total=FETCH_TIMEOUT_SECONDS)) as resp:
        resp.raise_for_status()
        return await resp.text()


async def _fetch_json(hass: HomeAssistant, url: str) -> dict[str, Any]:
    session = async_get_clientsession(hass)
    async with session.get(url, timeout=ClientTimeout(total=FETCH_TIMEOUT_SECONDS)) as resp:
        resp.raise_for_status()
        data: dict[str, Any] = await resp.json(content_type=None)
        return data


def _records(data: Any, source: str) -> list[Any]:
    """The records of an open data portal answer; ValueError if it is none."""
    records = data.get("results") if isinstance(data, dict) else None
    if not isinstance(records, list):
        raise ValueError(f"{source}: the answer carries no list of records")
    return records


def _parse_records(
    data: Any, source: str, parse: Callable[[dict[str, Any]], dict[str, Any] | None]
) -> dict[str, dict[str, Any]]:
    """Normalize the records one by one; an odd one is skipped, never fatal.

    The first record of a garage wins (Frauenfeld lists the newest first)."""
    garages: dict[str, dict[str, Any]] = {}
    skipped = 0
    for record in _records(data, source):
        try:
            garage = parse(record)
        except RECORD_ERRORS:
            skipped += 1
            continue
        if garage is not None:
            garages.setdefault(garage["id"], garage)
    if skipped:
        _LOGGER.debug("%s: %d record(s) of an unexpected shape skipped", source, skipped)
    return garages


def _text(value: Any) -> str:
    """A text field, stripped; "" for null and for anything that is no text."""
    return value.strip() if isinstance(value, str) else ""


def _scalar(value: Any) -> str | int | float | None:
    """An id field unchanged if it is a text or a number, else None."""
    return value if isinstance(value, (str, int, float)) else None


def _coordinates(value: Any) -> tuple[float | None, float | None]:
    """(latitude, longitude) of a {"lat": ..., "lon": ...} field, else (None, None)."""
    if not isinstance(value, dict):
        return None, None
    lat, lon = value.get("lat"), value.get("lon")
    if isinstance(lat, bool) or not isinstance(lat, (int, float)):
        return None, None
    if isinstance(lon, bool) or not isinstance(lon, (int, float)):
        return None, None
    return float(lat), float(lon)


def _int_or_none(value: Any) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


# Timestamps that carry no offset (Bern's "dd.mm.yyyy HH:MM:SS") are Swiss
# local time, whatever time zone the Home Assistant instance runs in.
SOURCE_TIME_ZONE = "Europe/Zurich"


def _source_tzinfo() -> tzinfo:
    # Home Assistant's cached helper; async_fetch_city() loads the zone in the
    # executor first, so no tz file is read in the event loop.
    return dt_util.get_time_zone(SOURCE_TIME_ZONE) or timezone.utc


def parse_timestamp(value: Any) -> datetime | None:
    """Parse a source timestamp into an aware datetime; None if it is empty
    or in a format no source is known to use. Accepted: ISO 8601 (Basel,
    Frauenfeld, Winterthur's "+00" offset), RFC 822 (Zürich's RSS pubDate)
    and "dd.mm.yyyy HH:MM:SS" (Bern, taken as Swiss local time)."""
    text = str(value).strip() if value is not None else ""
    if not text:
        return None
    parsed: datetime | None = None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        pass
    if parsed is None:
        try:
            parsed = datetime.strptime(text, "%d.%m.%Y %H:%M:%S")
        except ValueError:
            pass
    if parsed is None:
        try:
            parsed = parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_source_tzinfo())
    return parsed


def _timestamp(value: Any) -> str | None:
    """last_update as stored on a garage: ISO 8601 with offset, so templates
    can parse every city the same way; the raw text if it cannot be parsed."""
    parsed = parse_timestamp(value)
    if parsed is not None:
        return parsed.isoformat(timespec="seconds")
    text = str(value).strip() if value is not None else ""
    return text or None


def mark_stale(garages: dict[str, dict[str, Any]], now: datetime, feed_cutoff: bool = True) -> dict[str, dict[str, Any]]:
    """Withdraw numbers whose source timestamp is too old to count as live.

    Two cutoffs. With feed_cutoff, a feed whose newest record is older than
    STALE_FEED_MINUTES is dead — Frauenfeld's history dataset would otherwise
    keep serving days-old records, Bern's feed-level "updated" would just sit
    still — and every garage of it is withdrawn. That test is only sound for
    feeds stamped on every publication (FEED_STAMPED_CITIES): Winterthur and
    Zürich re-stamp a garage only when its count changes, so a quiet hour
    with no change on any garage — a small city at night — would flag the
    whole feed dead although its numbers are right. Independently, a single
    garage whose own record is older than STALE_GARAGE_HOURS is withdrawn;
    that cutoff is generous on purpose so that a quiet garage may keep an
    older stamp for hours. A withdrawn garage keeps name, capacity,
    coordinates and last_update but reports free=None and status unknown.

    One exception where a garage is only re-stamped when something changes: a
    garage closed for days keeps its old stamp and is still closed, so it
    keeps that status as long as the feed itself is alive, i.e. any garage of
    it has a stamp within STALE_GARAGE_HOURS."""
    stamps = {gid: parse_timestamp(garage.get("last_update")) for gid, garage in garages.items()}
    known = [stamp for stamp in stamps.values() if stamp is not None]
    if not known:
        return garages
    feed_dead = feed_cutoff and now - max(known) > timedelta(minutes=STALE_FEED_MINUTES)
    garage_limit = timedelta(hours=STALE_GARAGE_HOURS)
    keep_closed = not feed_cutoff and now - max(known) <= garage_limit
    for gid, garage in garages.items():
        stamp = stamps[gid]
        if feed_dead or (stamp is not None and now - stamp > garage_limit):
            garage["free"] = None
            if not (keep_closed and garage["status"] == STATUS_CLOSED):
                garage["status"] = STATUS_UNKNOWN
    return garages


async def fetch_zurich(hass: HomeAssistant) -> dict[str, dict[str, Any]]:
    """PLS Stadt Zürich RSS feed (CC-0). Per item: title "Parkhaus Accu /
    Otto-Schütz-Weg", description "open /  164". No capacity, no coords."""
    text = await _fetch_text(hass, ZURICH_URL)
    root = ET.fromstring(text)

    garages: dict[str, dict[str, Any]] = {}
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        description = (item.findtext("description") or "").strip()
        link = (item.findtext("link") or "").strip() or None
        pub_date = (item.findtext("pubDate") or "").strip() or None

        name, _, address = (part.strip() for part in title.partition("/"))
        if name.lower().startswith("parkhaus "):
            name = name[len("parkhaus ") :]
        if not name:
            continue

        status_raw, _, free_raw = (part.strip() for part in description.partition("/"))
        status = {"open": STATUS_OPEN, "closed": STATUS_CLOSED}.get(status_raw.lower(), STATUS_UNKNOWN)

        match = re.search(r"pid=([A-Za-z0-9_-]+)", link or "")
        garage_id = match.group(1) if match else slugify(name)

        garages[garage_id] = {
            "id": garage_id,
            "name": name,
            "free": _int_or_none(free_raw),
            "total": None,
            "status": status,
            "latitude": None,
            "longitude": None,
            "address": address or None,
            "link": link,
            "last_update": _timestamp(pub_date),
        }
    return garages


async def fetch_basel(hass: HomeAssistant) -> dict[str, dict[str, Any]]:
    """Parkleitsystem Basel via the cantonal open data portal (data.bs.ch,
    dataset 100088). JSON with capacity, coordinates, address, and status."""
    return _parse_records(await _fetch_json(hass, BASEL_URL), "Basel", _basel_garage)


def _basel_garage(entry: dict[str, Any]) -> dict[str, Any] | None:
    name = _text(entry.get("name"))
    # The id as the feed gives it: it is part of the unique ids.
    garage_id = _scalar(entry.get("id2")) or _scalar(entry.get("id")) or slugify(name)
    if not garage_id:
        return None
    name = name or _text(entry.get("title"))
    lat, lon = _coordinates(entry.get("geo_point_2d"))
    status = {"offen": STATUS_OPEN, "geschlossen": STATUS_CLOSED}.get(
        _text(entry.get("status")).lower(), STATUS_UNKNOWN
    )
    return {
        "id": garage_id,
        "name": name or str(garage_id),
        "free": _int_or_none(entry.get("free")),
        "total": _int_or_none(entry.get("total")),
        "status": status,
        "latitude": lat,
        "longitude": lon,
        "address": _text(entry.get("address")) or None,
        "link": _text(entry.get("link")) or None,
        "last_update": _timestamp(entry.get("published")),
    }


async def fetch_winterthur(hass: HomeAssistant) -> dict[str, dict[str, Any]]:
    """Parkleitsystem Winterthur via the city's WFS (GML). Fields:
    ms:Name, ms:FreiePlaetze, ms:Kapazitaet, ms:Longitude, ms:Latitude,
    ms:LetzteAktualisierung, ms:UID. No open/closed flag in the feed."""
    text = await _fetch_text(hass, WINTERTHUR_URL)
    root = ET.fromstring(text)
    ns = {"ms": "http://mapserver.gis.umn.edu/mapserver"}

    garages: dict[str, dict[str, Any]] = {}
    for feature in root.iter("{http://mapserver.gis.umn.edu/mapserver}ParkleitsystemLayer"):
        name = (feature.findtext("ms:Name", namespaces=ns) or "").strip()
        if not name:
            continue
        garage_id = (feature.findtext("ms:UID", namespaces=ns) or "").strip() or slugify(name)
        free = _int_or_none(feature.findtext("ms:FreiePlaetze", namespaces=ns))
        total = _int_or_none(feature.findtext("ms:Kapazitaet", namespaces=ns))
        lat: float | None
        lon: float | None
        try:
            lat = float(feature.findtext("ms:Latitude", namespaces=ns) or "")
            lon = float(feature.findtext("ms:Longitude", namespaces=ns) or "")
        except (TypeError, ValueError):
            lat = lon = None
        garages[garage_id] = {
            "id": garage_id,
            "name": name,
            "free": free,
            "total": total,
            "status": STATUS_OPEN if free is not None else STATUS_UNKNOWN,
            "latitude": lat,
            "longitude": lon,
            "address": None,
            "link": None,
            "last_update": _timestamp(feature.findtext("ms:LetzteAktualisierung", namespaces=ns)),
        }
    return garages


async def fetch_bern(hass: HomeAssistant) -> dict[str, dict[str, Any]]:
    """Berner Parkhäuser XML (www.parking-bern.ch/parkdata.xml). Attributes:
    name (mostly P-codes), state ("1" = open), spacecount (-1 = unknown),
    spacefree. Names/coordinates for the codes come from BERN_GARAGES."""
    text = await _fetch_text(hass, BERN_URL)
    text = text.lstrip("\ufeff")
    root = ET.fromstring(text)
    updated = _timestamp(root.get("updated"))

    garages: dict[str, dict[str, Any]] = {}
    for parking in root.iter("parking"):
        raw_name = (parking.get("name") or "").strip()
        if not raw_name:
            continue
        mapped = BERN_GARAGES.get(raw_name)
        name = mapped[0] if mapped else raw_name
        lat = mapped[1] if mapped else None
        lon = mapped[2] if mapped else None

        total = _int_or_none(parking.get("spacecount"))
        if total is not None and total < 0:
            total = None

        garage_id = slugify(raw_name)
        garages[garage_id] = {
            "id": garage_id,
            "name": name,
            "free": _int_or_none(parking.get("spacefree")),
            "total": total,
            "status": STATUS_OPEN if parking.get("state") == "1" else STATUS_CLOSED,
            "latitude": lat,
            "longitude": lon,
            "address": None,
            "link": "https://www.parking-bern.ch",
            "last_update": updated,
        }
    return garages


async def fetch_frauenfeld(hass: HomeAssistant) -> dict[str, dict[str, Any]]:
    """Stadt Frauenfeld via the cantonal open data portal (data.tg.ch,
    dataset frauenfeld-1). The dataset keeps history, so the query is sorted
    newest-first and only each area's most recent record is used. Open
    surface lots rather than garages — no open/closed state."""
    return _parse_records(await _fetch_json(hass, FRAUENFELD_URL), "Frauenfeld", _frauenfeld_garage)


def _frauenfeld_garage(entry: dict[str, Any]) -> dict[str, Any] | None:
    name = _text(entry.get("name"))
    if not name:
        return None
    lat, lon = _coordinates(entry.get("koordinaten"))
    return {
        "id": slugify(name),
        "name": name,
        "free": _int_or_none(entry.get("available_spots")),
        "total": _int_or_none(entry.get("total_spots")),
        "status": STATUS_OPEN,
        "latitude": lat,
        "longitude": lon,
        "address": None,
        "link": "https://data.tg.ch/explore/dataset/frauenfeld-1/",
        "last_update": _timestamp(entry.get("timestamp")),
    }


async def fetch_stgallen(hass: HomeAssistant) -> dict[str, dict[str, Any]]:
    """PLS Parkleitsystem St.Gallen AG via the city's open data portal
    (daten.stadt.sg.ch, CC BY-NC 4.0). One record per car park with status,
    capacity and coordinates. Uncounted areas have neither capacity nor count."""
    return _parse_records(await _fetch_json(hass, STGALLEN_URL), "St. Gallen", _stgallen_garage)


def _stgallen_garage(entry: dict[str, Any]) -> dict[str, Any] | None:
    name = _text(entry.get("ph_name"))
    garage_id = str(_scalar(entry.get("ph_id")) or "").strip() or slugify(name)
    if not name or not garage_id:
        return None
    lat, lon = _coordinates(entry.get("koordinaten"))
    status = {"offen": STATUS_OPEN, "geschlossen": STATUS_CLOSED}.get(
        _text(entry.get("ph_status")).lower(), STATUS_UNKNOWN
    )
    return {
        "id": garage_id,
        "name": name,
        "free": _int_or_none(entry.get("frei")),
        "total": _int_or_none(entry.get("anzahl_parkplatze")),
        "status": status,
        "latitude": lat,
        "longitude": lon,
        "address": None,
        "link": "https://daten.stadt.sg.ch/explore/dataset/freie-parkplatze-in-der-stadt-stgallen-pls/",
        "last_update": _timestamp(entry.get("letzte_aktualisierung")),
    }


CITY_FETCHERS = {
    CITY_ZURICH: fetch_zurich,
    CITY_BASEL: fetch_basel,
    CITY_WINTERTHUR: fetch_winterthur,
    CITY_BERN: fetch_bern,
    CITY_FRAUENFELD: fetch_frauenfeld,
    CITY_STGALLEN: fetch_stgallen,
}

# Feeds whose stamps move with every publication, so a newest stamp older
# than STALE_FEED_MINUTES really means the feed is dead: Basel stamps all its
# records with one "published" time, Bern carries a feed-level "updated",
# Frauenfeld's history dataset adds a row per publication, St. Gallen stamps
# its records with every export. Zürich and Winterthur re-stamp a garage only when its count changes — a correct feed
# there carries stamps hours or days old — so they get the per-garage cutoff
# alone (see mark_stale).
FEED_STAMPED_CITIES = frozenset({CITY_BASEL, CITY_BERN, CITY_FRAUENFELD, CITY_STGALLEN})


async def async_fetch_city(hass: HomeAssistant, city: str) -> dict[str, dict[str, Any]]:
    """Fetch and normalize one city's garages. Raises on network errors;
    a single malformed record of a JSON feed is skipped, never fatal (see
    _parse_records; the XML feeds only carry text). Numbers whose
    source timestamp is too old are withdrawn (see mark_stale)."""
    await dt_util.async_get_time_zone(SOURCE_TIME_ZONE)  # cached after the first call
    garages = await CITY_FETCHERS[city](hass)
    return mark_stale(garages, dt_util.utcnow(), feed_cutoff=city in FEED_STAMPED_CITIES)
