"""The source helpers: timestamp parsing in the formats the cities use, the
stale-data withdrawal and the Zürich RSS adapter against a faked download."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.swiss_parking.const import STATUS_CLOSED, STATUS_OPEN, STATUS_UNKNOWN
from custom_components.swiss_parking.sources import (
    FEED_STAMPED_CITIES,
    FETCH_ERRORS,
    _int_or_none,
    fetch_basel,
    fetch_frauenfeld,
    fetch_stgallen,
    fetch_zurich,
    mark_stale,
    parse_timestamp,
)

NOW = datetime(2026, 11, 9, 10, 0, tzinfo=timezone.utc)


def test_timestamps_of_every_city_format():
    assert parse_timestamp("2026-11-09T09:30:00+01:00") == datetime(2026, 11, 9, 9, 30, tzinfo=timezone(timedelta(hours=1)))
    assert parse_timestamp("2026-11-09T08:30:00+00") == datetime(2026, 11, 9, 8, 30, tzinfo=timezone.utc)  # Winterthur
    bern = parse_timestamp("09.11.2026 10:30:00")  # Swiss local time
    assert bern.tzinfo is not None and bern.hour == 10
    assert bern.utcoffset() == timedelta(hours=1)
    rss = parse_timestamp("Mon, 09 Nov 2026 09:30:00 +0100")  # Zürich
    assert rss == datetime(2026, 11, 9, 9, 30, tzinfo=timezone(timedelta(hours=1)))
    assert parse_timestamp("") is None and parse_timestamp(None) is None
    assert parse_timestamp("gestern") is None
    assert _int_or_none(" 164 ") == 164 and _int_or_none("n/a") is None


def _garage(gid, free, stamp):
    return {"id": gid, "name": gid, "free": free, "total": 200, "status": STATUS_OPEN, "last_update": stamp}


def test_stale_feed_withdraws_every_garage():
    old = (NOW - timedelta(hours=2)).isoformat()
    garages = {"a": _garage("a", 10, old), "b": _garage("b", 20, old)}
    result = mark_stale(garages, NOW)
    assert all(g["free"] is None and g["status"] == STATUS_UNKNOWN for g in result.values())
    assert result["a"]["total"] == 200 and result["a"]["last_update"] == old  # the rest is kept


def test_quiet_feed_without_feed_cutoff_keeps_recent_garages():
    fresh = (NOW - timedelta(minutes=90)).isoformat()
    ancient = (NOW - timedelta(hours=30)).isoformat()
    garages = {"a": _garage("a", 10, fresh), "b": _garage("b", 20, ancient), "c": _garage("c", 5, None)}
    result = mark_stale(garages, NOW, feed_cutoff=False)
    assert result["a"]["free"] == 10 and result["a"]["status"] == STATUS_OPEN
    assert result["b"]["free"] is None and result["b"]["status"] == STATUS_UNKNOWN
    assert result["c"]["free"] == 5  # no stamp at all: left alone


def test_a_garage_closed_for_days_stays_closed_where_only_changes_are_stamped():
    days_ago = (NOW - timedelta(days=9)).isoformat()

    def feed(other):
        return {"a": {**_garage("a", 0, days_ago), "status": STATUS_CLOSED}, "b": _garage("b", 20, other.isoformat())}

    result = mark_stale(feed(NOW - timedelta(hours=3)), NOW, feed_cutoff=False)
    assert (result["a"]["status"], result["a"]["free"]) == (STATUS_CLOSED, None)
    # Nothing in the feed has moved for more than a day: it is dead, and says nothing any more.
    assert mark_stale(feed(NOW - timedelta(hours=30)), NOW, feed_cutoff=False)["a"]["status"] == STATUS_UNKNOWN
    # Where every publication is stamped, an old stamp is an old record.
    assert mark_stale(feed(NOW), NOW)["a"]["status"] == STATUS_UNKNOWN


def test_no_stamp_anywhere_leaves_the_feed_alone():
    garages = {"a": _garage("a", 10, None)}
    assert mark_stale(garages, NOW) == garages


RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>PLS</title>
<item><title>Parkhaus Accu / Otto-Schütz-Weg</title><description>open /  164</description>
<link>https://www.pls-zh.ch/parkhaus/accu?pid=accu</link><pubDate>Mon, 09 Nov 2026 09:30:00 +0100</pubDate></item>
<item><title>Parkhaus Urania / Uraniastrasse 3</title><description>closed /  0</description>
<link>https://www.pls-zh.ch/parkhaus/urania</link><pubDate>Mon, 09 Nov 2026 09:30:00 +0100</pubDate></item>
<item><title>Parkhaus Nowhere / </title><description>unknown / ?</description></item>
<item><title></title><description>open / 5</description></item>
</channel></rss>"""


@pytest.mark.asyncio
async def test_zurich_adapter():
    with patch("custom_components.swiss_parking.sources._fetch_text", AsyncMock(return_value=RSS)):
        garages = await fetch_zurich(None)
    assert set(garages) == {"accu", "urania", "nowhere"}  # the item without a title is skipped
    accu = garages["accu"]
    assert accu["name"] == "Accu" and accu["address"] == "Otto-Schütz-Weg"
    assert accu["free"] == 164 and accu["status"] == STATUS_OPEN
    assert accu["last_update"] == "2026-11-09T09:30:00+01:00"
    assert garages["urania"]["status"] == STATUS_CLOSED and garages["urania"]["free"] == 0
    assert garages["urania"]["id"] == "urania"  # no pid in the link: the slug of the name
    assert garages["nowhere"]["status"] == STATUS_UNKNOWN and garages["nowhere"]["free"] is None
    assert garages["nowhere"]["address"] is None and garages["nowhere"]["last_update"] is None


STGALLEN = {"results": [
    {"ph_id": "33", "ph_name": "Parkhaus Einstein", "ph_status": "offen", "anzahl_parkplatze": 187, "frei": 127,
     "koordinaten": {"lon": 9.37422, "lat": 47.42177}, "letzte_aktualisierung": "2026-11-25T21:40:00+00:00"},
    {"ph_id": "52", "ph_name": "Parkplatz Spelteriniplatz", "ph_status": "geschlossen", "anzahl_parkplatze": None,
     "frei": None, "koordinaten": None, "letzte_aktualisierung": None},
    {"ph_id": "central", "ph_name": "Parkhaus Central", "ph_status": None, "anzahl_parkplatze": 491, "frei": 0},
    {"ph_id": "99", "ph_name": ""},
]}


@pytest.mark.asyncio
async def test_stgallen_adapter():
    with patch("custom_components.swiss_parking.sources._fetch_json", AsyncMock(return_value=STGALLEN)):
        garages = await fetch_stgallen(None)
    assert set(garages) == {"33", "52", "central"}  # the record without a name is skipped
    einstein = garages["33"]
    assert (einstein["free"], einstein["total"], einstein["status"]) == (127, 187, STATUS_OPEN)
    assert (einstein["latitude"], einstein["longitude"]) == (47.42177, 9.37422)
    assert einstein["last_update"] == "2026-11-25T21:40:00+00:00"
    uncounted = garages["52"]
    assert uncounted["free"] is None and uncounted["total"] is None and uncounted["latitude"] is None
    assert uncounted["status"] == STATUS_CLOSED and uncounted["last_update"] is None
    assert garages["central"]["status"] == STATUS_UNKNOWN and garages["central"]["free"] == 0
    assert "stgallen" in FEED_STAMPED_CITIES


# --- one odd record never fails the whole refresh --------------------------

ODD_RECORDS = [
    None,
    "a string where a record belongs",
    ["a", "list"],
    {"name": 5, "ph_name": 5, "ph_id": 7},
    {"id": "odd1", "id2": "odd1", "name": "Odd status", "ph_name": "Odd status", "ph_id": "odd1",
     "status": 1, "ph_status": ["offen"]},
    {"id": "odd2", "id2": "odd2", "name": "Odd place", "ph_name": "Odd place", "ph_id": "odd2",
     "geo_point_2d": "47.5,7.6", "koordinaten": [47.5, 7.6]},
]
GOOD_RECORDS = {
    fetch_basel: {"id2": "good", "name": "Good", "status": "offen", "free": 12, "total": 100,
                  "geo_point_2d": {"lat": 47.5, "lon": 7.6}, "published": "2026-11-09T09:30:00+01:00"},
    fetch_frauenfeld: {"name": "Good", "available_spots": 12, "total_spots": 100,
                       "koordinaten": {"lat": 47.5, "lon": 8.9}, "timestamp": "2026-11-09T09:30:00+01:00"},
    fetch_stgallen: {"ph_id": "good", "ph_name": "Good", "ph_status": "offen", "anzahl_parkplatze": 100, "frei": 12,
                     "koordinaten": {"lat": 47.4, "lon": 9.4}, "letzte_aktualisierung": "2026-11-09T09:30:00+01:00"},
}


@pytest.mark.asyncio
@pytest.mark.parametrize("fetcher", list(GOOD_RECORDS), ids=lambda fetcher: fetcher.__name__)
@pytest.mark.parametrize("odd", ODD_RECORDS, ids=["null", "string", "list", "number as name", "odd status", "odd coordinates"])
async def test_an_odd_record_is_skipped_and_the_others_stay(fetcher, odd):
    feed = {"results": [odd, GOOD_RECORDS[fetcher]]}
    with patch("custom_components.swiss_parking.sources._fetch_json", AsyncMock(return_value=feed)):
        garages = await fetcher(None)
    assert "good" in garages
    good = garages["good"]
    assert (good["name"], good["free"], good["total"], good["status"]) == ("Good", 12, 100, STATUS_OPEN)
    # Whatever else came through is a complete garage with a readable name.
    for garage in garages.values():
        assert isinstance(garage["name"], str) and garage["name"]
        assert garage["latitude"] is None or isinstance(garage["latitude"], float)


@pytest.mark.asyncio
@pytest.mark.parametrize("fetcher", list(GOOD_RECORDS), ids=lambda fetcher: fetcher.__name__)
@pytest.mark.parametrize("feed", [["not", "an", "object"], {"results": "none"}, {"results": None}, "text", None])
async def test_a_feed_of_another_shape_is_a_fetch_error(fetcher, feed):
    with patch("custom_components.swiss_parking.sources._fetch_json", AsyncMock(return_value=feed)):
        try:
            garages = await fetcher(None)
        except FETCH_ERRORS:
            return
    assert garages == {}  # no records at all: the coordinator reports an empty feed
