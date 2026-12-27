"""The city adapters and the downloads against real answers: the files in
tests/fixtures/ are unmodified excerpts (whole records in their order) of what
the feeds sent on 27 December 2026."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.swiss_parking import prail, sources
from custom_components.swiss_parking.const import (
    CITY_BASEL,
    CITY_BERN,
    CITY_FRAUENFELD,
    CITY_WINTERTHUR,
    CITY_ZURICH,
)

FIXTURES = Path(__file__).parent / "fixtures"
AT = "2026-12-27T17:04:00+00:00"


def _feed(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


async def test_basel(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer) -> None:
    freezer.move_to(AT)
    aioclient_mock.get(sources.BASEL_URL, text=_feed("basel.json"))
    garages = await sources.async_fetch_city(hass, CITY_BASEL)
    assert list(garages) == ["baselparkhaus", "city", "europe", "rebgasse"]
    city = garages["city"]
    assert (city["name"], city["free"], city["total"], city["status"]) == ("City", 960, 1114, "open")
    assert (city["latitude"], city["longitude"]) == (47.561101, 7.5824076)
    assert city["address"] == "Schanzenstrasse 48" and city["last_update"] == "2026-12-27T17:03:00+00:00"
    # A record of the feed that has not been touched for a month: nothing to report.
    old = garages["baselparkhaus"]
    assert (old["name"], old["free"], old["status"], old["latitude"]) == ("Parkhaus", None, "unknown", None)


async def test_winterthur(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer) -> None:
    freezer.move_to(AT)
    aioclient_mock.get(sources.WINTERTHUR_URL, text=_feed("winterthur.xml"))
    garages = await sources.async_fetch_city(hass, CITY_WINTERTHUR)
    assert [garage["name"] for garage in garages.values()] == ["Archhöfe", "Bahnhof"]
    first = garages["6fcb1b6e-3289-47ca-afc8-bde918b2cce8"]
    assert (first["free"], first["total"], first["status"]) == (131, 191, "open")
    assert first["latitude"] == pytest.approx(47.49811) and first["longitude"] == pytest.approx(8.724753)
    assert first["last_update"] == "2026-12-27T17:01:01+00:00"


async def test_winterthur_incomplete_records(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer) -> None:
    """A record without a position or count stays without them; one without a name is skipped."""
    freezer.move_to(AT)
    text = _feed("winterthur.xml")
    for old, new in (("<ms:Latitude>47.498109921092514</ms:Latitude>", ""), ("<ms:FreiePlaetze>131</ms:FreiePlaetze>", ""),
                     ("<ms:Name>Bahnhof</ms:Name>", "")):
        assert old in text
        text = text.replace(old, new)
    aioclient_mock.get(sources.WINTERTHUR_URL, text=text)
    (only,) = (await sources.async_fetch_city(hass, CITY_WINTERTHUR)).values()
    assert (only["name"], only["latitude"], only["longitude"]) == ("Archhöfe", None, None)
    assert (only["free"], only["status"]) == (None, "unknown")


async def test_bern(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer) -> None:
    freezer.move_to(AT)
    aioclient_mock.get(sources.BERN_URL, text=_feed("bern.xml"))  # starts with a byte order mark
    garages = await sources.async_fetch_city(hass, CITY_BERN)
    assert len(garages) == 12
    station = garages["p01"]
    assert (station["name"], station["free"], station["total"], station["status"]) == ("Bahnhof Parking", 281, 596, "open")
    assert station["latitude"] == 46.949712 and station["last_update"] == "2026-12-27T18:02:21+01:00"
    assert garages["p09"]["total"] is None  # -1 in the feed
    unmapped = garages["kurzparking_bahnhof"]
    assert (unmapped["name"], unmapped["latitude"], unmapped["free"]) == ("Kurzparking Bahnhof", None, 14)


async def test_bern_an_hour_later_is_no_longer_live(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer) -> None:
    freezer.move_to("2026-12-27T18:03:00+00:00")
    text = _feed("bern.xml").replace('name="P03"', 'name=""')
    aioclient_mock.get(sources.BERN_URL, text=text)
    garages = await sources.async_fetch_city(hass, CITY_BERN)
    assert "p03" not in garages and len(garages) == 11
    assert all(garage["free"] is None and garage["status"] == "unknown" for garage in garages.values())


async def test_frauenfeld_takes_the_newest_record_of_an_area(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer
) -> None:
    freezer.move_to(AT)
    data = json.loads(_feed("frauenfeld.json"))
    aioclient_mock.get(sources.FRAUENFELD_URL, text=_feed("frauenfeld.json"))
    garages = await sources.async_fetch_city(hass, CITY_FRAUENFELD)
    assert len(data["results"]) == 9 and len(garages) == 6
    square = garages["marktplatz_10_std"]
    assert (square["name"], square["free"], square["total"], square["status"]) == ("Marktplatz 10-Std", 97, 114, "open")
    assert all(garage["last_update"] == "2026-12-27T17:01:50+00:00" for garage in garages.values())


async def test_records_without_a_name_are_skipped(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(sources.FRAUENFELD_URL, json={"results": [{"name": None, "available_spots": 3}]})
    aioclient_mock.get(sources.BASEL_URL, json={"results": [{"free": 3}]})
    assert await sources.async_fetch_city(hass, CITY_FRAUENFELD) == {}
    assert await sources.async_fetch_city(hass, CITY_BASEL) == {}


async def test_a_server_error_is_a_feed_error(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(sources.ZURICH_URL, status=503)
    with pytest.raises(sources.FETCH_ERRORS):
        await sources.async_fetch_city(hass, CITY_ZURICH)


STATION = {"features": [{"id": "a", "properties": {
    "displayName": "Olten", "parkingFacilityCategory": "CAR", "currentEstimatedOccupancy": 0.5,
    "currentEstimatedOccupancyLevel": "MEDIUM", "predictedForecastedOccupancy": [{"dayOfWeek": "HOLIDAY"}]}}]}


@pytest.mark.parametrize(
    ("header", "occupancy", "updated"),
    [
        ("Sun, 27 Dec 2026 17:00:00 GMT", 50, "2026-12-27T17:00:00+00:00"),
        ("Sun, 27 Dec 2026 12:00:00 GMT", None, "2026-12-27T12:00:00+00:00"),  # five hours old
        ("yesterday", 50, None),
        (None, 50, None),
    ],
)
async def test_p_rail_download(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer, header, occupancy, updated
) -> None:
    freezer.move_to(AT)
    aioclient_mock.get(prail.PRAIL_URL, json=STATION, headers={"Last-Modified": header} if header else {})
    station = (await prail.async_fetch_prail(hass, {"a"}))["a"]
    assert (station["occupancy"], station["last_update"]) == (occupancy, updated)
    assert (station["latitude"], station["longitude"], station["address"]) == (None, None, None)
    assert station["forecast"] == []  # a day that is none of the week's
