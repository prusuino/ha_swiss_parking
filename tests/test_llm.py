"""The tool for a voice assistant with a language model: every supported city
and every P+Rail station, what is set up named only where it is exposed, and
the errors the model gets to read. Everything goes through Home Assistant's
Assist API, where a conversation agent finds the tools. The feeds are faked."""
from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import llm
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.swiss_parking.const import CITY_BERN, CITY_PRAIL, CONF_CITY, CONF_STATIONS, DOMAIN

BASE = "custom_components.swiss_parking."
TOOL = "swiss_parking__find_parking"


def _garage(name: str, free: int | None, status: str = "open", **more) -> dict:
    return {"id": name.lower(), "name": name, "free": free, "total": 100, "status": status, "latitude": 47.0, "longitude": 7.5,
            "address": None, "link": None, "last_update": None, **more}


def _by_id(*garages: dict) -> dict:
    return {garage["id"]: garage for garage in garages}


BERN = _by_id(_garage("Bahnhof", 5), _garage("Metro", 80), _garage("Rathaus", 40, "closed"), _garage("Casino", None, "unknown"))
BASEL = _by_id(_garage("Steinen", 12, address="Steinenschanze 5"), _garage("City", 0))
FORECAST = [{"time": f"2026-12-28T0{hour}:00+01:00", "occupancy_percent": hour * 10} for hour in range(1, 6)]
STATIONS = _by_id(
    _garage("Olten", None, occupancy=62, level="medium", forecast=FORECAST),
    _garage("Olten Hammer", None, occupancy=None, level="unknown", forecast=[]),
    _garage("Cully", None, occupancy=20, level="low", forecast=[], address="Place 1, 1096 Cully"),
)


async def _set_up(hass: HomeAssistant, city: str, data: dict, **options) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=city, title=city, data={CONF_CITY: city}, options=options)
    entry.add_to_hass(hass)
    fetch = "async_fetch_prail" if city == CITY_PRAIL else "async_fetch_city"
    with patch(f"{BASE}coordinator.{fetch}", return_value=data):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


@pytest.fixture
async def bern(hass: HomeAssistant, enable_custom_integrations) -> MockConfigEntry:
    for component in ("homeassistant", "llm"):
        assert await async_setup_component(hass, component, {})
    return await _set_up(hass, CITY_BERN, BERN)


def _expose(hass: HomeAssistant, entry: MockConfigEntry, exposed: bool) -> None:
    for entity in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        async_expose_entity(hass, "conversation", entity.entity_id, exposed)


async def _instance(hass: HomeAssistant, assistant: str | None = "conversation") -> llm.APIInstance:
    context = llm.LLMContext(platform="test", context=Context(), language="de", assistant=assistant, device_id=None)
    return await llm.async_get_api(hass, llm.LLM_API_ASSIST, context)


async def _call(hass: HomeAssistant, **args) -> llm.ToolResult:
    instance = await _instance(hass)
    chosen = next(item for item in instance.tools if item.name == TOOL)
    return await chosen.async_call(hass, llm.ToolInput(TOOL, args), instance.llm_context)


async def test_the_tool_is_offered_while_something_is_set_up(hass: HomeAssistant, bern) -> None:
    tools = [tool for tool in (await _instance(hass)).tools if tool.name.startswith(DOMAIN)]
    assert [tool.name for tool in tools] == [TOOL] and tools[0].annotations.read_only
    await hass.config_entries.async_unload(bern.entry_id)
    assert not [tool for tool in (await _instance(hass)).tools if tool.name.startswith(DOMAIN)]


async def test_what_is_set_up_is_named_only_where_it_is_exposed(hass: HomeAssistant, bern) -> None:
    stations = await _set_up(hass, CITY_PRAIL, _by_id(STATIONS["cully"]), **{CONF_STATIONS: ["cully"]})
    for entry in (bern, stations):
        _expose(hass, entry, False)
    prompt = (await _instance(hass)).api_prompt
    assert "swiss_parking tool" in prompt and "own cities" not in prompt and "Cully" not in prompt
    result = await _call(hass)
    assert result.error and "Ask for a city" in result.data["error"]

    for entry in (bern, stations):
        _expose(hass, entry, True)
    prompt = (await _instance(hass)).api_prompt
    assert "The user's own cities: Bern." in prompt and "The user's own P+Rail stations: Cully." in prompt
    assert "own cities" not in (await _instance(hass, assistant=None)).api_prompt
    assert (await _call(hass)).data["city"] == "Bern"


async def test_the_most_free_spaces_first_and_a_closed_one_last(hass: HomeAssistant, bern) -> None:
    result = await _call(hass, city="Berne")
    assert not result.error
    assert result.data["car_parks_with_free_spaces"] == 2
    assert [found["name"] for found in result.data["car_parks"]] == ["Metro", "Bahnhof", "Rathaus", "Casino"]
    assert result.data["car_parks"][0] == {"name": "Metro", "free": 80, "spaces": 100, "status": "open"}
    assert result.data["car_parks"][2]["status"] == "closed"
    assert "parking-bern.ch" in result.data["source"]
    assert len((await _call(hass, city="Bern", limit=1)).data["car_parks"]) == 1


async def test_a_city_that_is_not_set_up_is_read_and_kept_for_a_moment(hass: HomeAssistant, bern, freezer) -> None:
    with patch(f"{BASE}llm.async_fetch_city", return_value=BASEL) as fetch:
        result = await _call(hass, city="Bâle", car_park="steinenschanze")
        assert [found["name"] for found in result.data["car_parks"]] == ["Steinen"]
        assert (await _call(hass, city="Basel")).data["car_parks_with_free_spaces"] == 1
        assert fetch.call_count == 1
        result = await _call(hass, city="Basel", car_park="Nowhere")
        assert result.error and "Nowhere" in result.data["error"]
        freezer.tick(121)
        await _call(hass, city="Basel")
        assert fetch.call_count == 2
    freezer.tick(121)
    with patch(f"{BASE}llm.async_fetch_city", side_effect=ValueError("garbled")), pytest.raises(HomeAssistantError) as error:
        await _call(hass, city="Basel")
    assert str(error.value) == "The car parks of Basel cannot be read right now"  # what the model reads
    assert error.value.translation_key == "car_parks_unreadable"


async def test_a_town_without_a_guidance_system(hass: HomeAssistant, bern) -> None:
    result = await _call(hass, city="Luzern")
    assert result.error and "'Luzern'" in result.data["error"] and "St. Gallen" in result.data["error"]


async def test_p_rail_at_any_station(hass: HomeAssistant, bern) -> None:
    with patch(f"{BASE}llm.async_fetch_prail", return_value=STATIONS) as fetch:
        result = await _call(hass, station="olten", hours=2)
        assert result.data["stations"] == [
            {"name": "Olten", "estimated_occupancy_percent": 62, "level": "medium", "spaces": 100, "typical_occupancy": FORECAST[:2]}
        ]
        assert "Estimated" in result.data["note"]
        assert [found["name"] for found in (await _call(hass, station="olt")).data["stations"]] == ["Olten", "Olten Hammer"]
        assert [found["name"] for found in (await _call(hass, station="1096")).data["stations"]] == ["Cully"]
        result = await _call(hass, station="Atlantis")
        assert result.error and "Atlantis" in result.data["error"]
        assert fetch.call_count == 1
