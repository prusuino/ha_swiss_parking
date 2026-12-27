"""What a user sees over time: car parks that come and go, an outage and its
messages, the icons, unloading, the diagnostics download and the dialogs for
the P+Rail stations when something is wrong. The feeds are faked."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.translation import async_get_exception_message, async_get_translations
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.swiss_parking import const
from custom_components.swiss_parking.const import CITY_BERN, CITY_PRAIL, CONF_CITY, CONF_STATIONS, DOMAIN
from custom_components.swiss_parking.diagnostics import REDACTED, _compact, async_get_config_entry_diagnostics

BASE = "custom_components.swiss_parking."
FETCH = BASE + "coordinator.async_fetch_city"
ICONS = json.loads((Path(const.__file__).parent / "icons.json").read_text(encoding="utf-8"))["entity"]["sensor"]


def _garage(gid: str, free: int | None = 10, status: str = "open", lat: float | None = 46.95, **more) -> dict:
    return {"id": gid, "name": gid.upper(), "free": free, "total": 100, "status": status, "latitude": lat, "longitude": 7.44,
            "address": "Street 1", "link": None, "last_update": None, **more}


async def _set_up(hass: HomeAssistant, *garages: dict) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=CITY_BERN, title="Bern", data={CONF_CITY: CITY_BERN})
    entry.add_to_hass(hass)
    with patch(FETCH, return_value={garage["id"]: garage for garage in garages}):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


async def _refresh(hass: HomeAssistant, entry: MockConfigEntry, *garages: dict, **patched) -> None:
    with patch(FETCH, **(patched or {"return_value": {garage["id"]: garage for garage in garages}})):
        await entry.runtime_data.async_refresh()
        await hass.async_block_till_done()


async def test_car_parks_come_and_go_while_running(hass: HomeAssistant, enable_custom_integrations) -> None:
    entry = await _set_up(hass, _garage("a"), _garage("b"))
    registry = er.async_get(hass)
    assert registry.async_get("sensor.parking_bern_b") and registry.async_get("geo_location.parking_bern_b")

    await _refresh(hass, entry, _garage("a"), _garage("c", lat=None))
    for entity_id in ("sensor.parking_bern_b", "geo_location.parking_bern_b"):
        assert hass.states.get(entity_id) is None and registry.async_get(entity_id) is None
    assert hass.states.get("sensor.parking_bern_c").state == "10"
    assert hass.states.get("geo_location.parking_bern_c") is None  # no position, no marker

    await _refresh(hass, entry, _garage("a"), _garage("b", 7))
    assert hass.states.get("sensor.parking_bern_b").state == "7"
    assert hass.states.get("geo_location.parking_bern_b").attributes["free"] == 7


async def test_icons_follow_the_status(hass: HomeAssistant, enable_custom_integrations) -> None:
    """A sensor's icon is in icons.json, by its state; only the lock of a
    closed car park is set in code. A marker's state is a distance."""
    entry = await _set_up(
        hass, _garage("open"), _garage("full", 0), _garage("closed", 0, "closed"), _garage("unknown", None, "unknown")
    )
    assert ICONS["free_spaces"] == {"default": "mdi:parking", "state": {"0": "mdi:garage-variant"}}
    assert hass.states.get("sensor.parking_bern_full").state == "0"
    registry = er.async_get(hass)
    for name, sensor_icon, marker_icon, label in (
        ("open", None, "mdi:parking", "10 free"),
        ("full", None, "mdi:garage-variant", "0 free"),
        ("closed", "mdi:garage-lock", "mdi:garage-lock", "Closed"),
        ("unknown", None, "mdi:parking", "?"),
    ):
        assert hass.states.get(f"sensor.parking_bern_{name}").attributes.get("icon") == sensor_icon
        marker = hass.states.get(f"geo_location.parking_bern_{name}")
        assert (marker.attributes["icon"], marker.attributes["status"]) == (marker_icon, label)
    for row in er.async_entries_for_config_entry(registry, entry.entry_id):
        assert row.disabled_by is None
        if row.domain == "sensor":
            assert row.translation_key in ICONS


async def test_outage_makes_everything_unavailable_and_says_why(
    hass: HomeAssistant, enable_custom_integrations, caplog
) -> None:
    entry = await _set_up(hass, _garage("a"))
    for _ in range(3):
        await _refresh(hass, entry, side_effect=OSError("down"))
    for entity_id in ("sensor.parking_bern_a", "geo_location.parking_bern_a"):
        assert hass.states.get(entity_id).state == "unavailable"
    errors = [record.getMessage() for record in caplog.records if record.levelname == "ERROR"]
    assert errors == ["Error fetching swiss_parking data: Parking feed for bern unreachable: down"]  # once, not every time
    error = entry.runtime_data.last_exception
    assert (error.translation_domain, error.translation_key) == (DOMAIN, "feed_unreachable")
    assert error.translation_placeholders == {"city": "Bern", "error": "down"}
    issue_id = f"unreachable_{entry.entry_id}"
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None

    await _refresh(hass, entry)  # nothing in the feed
    assert entry.runtime_data.last_exception.translation_key == "feed_empty"

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None


async def test_setup_waits_for_the_feed_and_names_the_reason(hass: HomeAssistant, enable_custom_integrations) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=CITY_BERN, title="Bern", data={CONF_CITY: CITY_BERN})
    entry.add_to_hass(hass)
    with patch(FETCH, side_effect=TimeoutError("slow")):
        await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert entry.error_reason_translation_key == "feed_unreachable"
    assert entry.error_reason_translation_placeholders == {"city": "Bern", "error": "slow"}
    message = async_get_exception_message(DOMAIN, "feed_unreachable", entry.error_reason_translation_placeholders)
    assert message == "The parking feed of Bern could not be reached: slow"


@pytest.mark.parametrize("language", ["de", "en", "fr", "it"])
async def test_every_error_has_a_text_in_every_language(hass: HomeAssistant, enable_custom_integrations, language) -> None:
    texts = await async_get_translations(hass, language, "exceptions", {DOMAIN})
    for key in ("feed_unreachable", "feed_empty", "car_parks_unreadable"):
        assert "{city}" in texts[f"component.{DOMAIN}.exceptions.{key}.message"]


async def test_diagnostics_download(hass: HomeAssistant, enable_custom_integrations) -> None:
    entry = await _set_up(hass, _garage("a"))
    await _refresh(hass, entry, side_effect=OSError("https://example.org/secret"))
    result = await async_get_config_entry_diagnostics(hass, entry)
    json.dumps(result)
    assert "example.org" not in str(result) and "46.95" not in str(result) and "Street 1" not in str(result)
    assert result["entry"]["title"] == REDACTED and result["entry"]["unique_id"] == REDACTED
    assert result["entry"]["data"] == {CONF_CITY: CITY_BERN}
    coordinator = result["coordinators"]["coordinator"]
    assert (coordinator["last_update_success"], coordinator["last_exception"]) == (False, "UpdateFailed")
    assert coordinator["update_interval_seconds"] == 120
    assert coordinator["data"]["a"]["free"] == 10 and coordinator["data"]["a"]["latitude"] == REDACTED
    assert {entity["entity_id"] for entity in result["entities"]} == {"sensor.parking_bern_a", "geo_location.parking_bern_a"}


async def test_diagnostics_of_an_entry_that_never_loaded(hass: HomeAssistant, enable_custom_integrations) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_CITY: CITY_BERN})
    entry.add_to_hass(hass)
    result = await async_get_config_entry_diagnostics(hass, entry)
    assert result["coordinators"] == {} and result["entities"] == [] and result["entry"]["unique_id"] is None


def test_diagnostics_stay_small() -> None:
    assert _compact({str(number): number for number in range(30)})["…"] == "5 more keys (30 total)"
    assert _compact(list(range(30)))[-1] == "… 5 more (30 total)" and len(_compact(list(range(30)))) == 26
    assert _compact("x" * 400) == "x" * 300 + "…"
    nested: list = []
    for _ in range(12):
        nested = [nested]
    assert "…" in str(_compact(nested))


@pytest.mark.parametrize(
    ("probe", "reason"),
    [({"side_effect": OSError("down")}, "cannot_connect"), ({"return_value": {}}, "no_garages"),
     ({"side_effect": RuntimeError("bug")}, "unknown")],
)
async def test_station_options_without_a_file(hass: HomeAssistant, enable_custom_integrations, probe, reason) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=CITY_PRAIL, data={CONF_CITY: CITY_PRAIL}, options={CONF_STATIONS: ["a"]})
    entry.add_to_hass(hass)
    with patch(BASE + "config_flow.async_fetch_prail", **probe):
        result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.ABORT and result["reason"] == reason
    assert entry.options == {CONF_STATIONS: ["a"]}


async def test_station_options_need_a_station(hass: HomeAssistant, enable_custom_integrations) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=CITY_PRAIL, data={CONF_CITY: CITY_PRAIL}, options={CONF_STATIONS: ["a"]})
    entry.add_to_hass(hass)
    with patch(BASE + "config_flow.async_fetch_prail", return_value={"a": _garage("a"), "b": _garage("b")}) as probe:
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(result["flow_id"], {CONF_STATIONS: []})
        assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": "no_stations"}
        result = await hass.config_entries.options.async_configure(result["flow_id"], {CONF_STATIONS: ["b"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY and entry.options == {CONF_STATIONS: ["b"]}
    probe.assert_awaited_once()  # the file is large: read once per dialog


async def test_a_second_p_rail_entry_is_refused(hass: HomeAssistant, enable_custom_integrations) -> None:
    MockConfigEntry(domain=DOMAIN, unique_id=CITY_PRAIL, data={CONF_CITY: CITY_PRAIL}).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_CITY: CITY_PRAIL})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
