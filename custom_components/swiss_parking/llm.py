"""Parking questions for a voice assistant that uses a language model.

Home Assistant (2026.10 and newer) asks this platform for its tools when a
conversation agent with access to Assist handles a request. The model can
then answer "which car park in Basel still has room?" for every city whose
parking guidance system is supported, and "is there room at the P+Rail in
Olten?" for every station with an estimate. The tool only reads.

What is set up is named to the model only where a sensor of it is exposed to
the assistant: it tells where someone parks, and the model may run in a cloud.
"""
from __future__ import annotations

import unicodedata
from datetime import datetime, timedelta
from typing import Any, override

import probatio

from homeassistant.components.homeassistant import async_should_expose
from homeassistant.components.llm import LLMTools
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.llm import (
    LLM_API_ASSIST,
    LLMContext,
    Tool,
    ToolAnnotations,
    ToolInput,
    ToolResult,
)
from homeassistant.util import dt as dt_util

from .const import (
    CITIES,
    CITY_PRAIL,
    CONF_CITY,
    DOMAIN,
    PRAIL_UPDATE_INTERVAL_MINUTES,
    STATUS_UNKNOWN,
    UPDATE_INTERVAL_MINUTES,
)
from .coordinator import SwissParkingConfigEntry
from .prail import async_fetch_prail
from .sources import FETCH_ERRORS, async_fetch_city

DEFAULT_LIMIT = 6
MAX_LIMIT = 30
_CACHE = f"{DOMAIN}_asked"

# The cities as people name them in the four languages of the country.
_CITY_NAMES = {
    "zurich": "zurich", "zuerich": "zurich", "zurigo": "zurich",
    "basel": "basel", "basle": "basel", "bale": "basel", "basilea": "basel",
    "winterthur": "winterthur", "winterthour": "winterthur",
    "bern": "bern", "berne": "bern", "berna": "bern",
    "frauenfeld": "frauenfeld",
    "st gallen": "stgallen", "st. gallen": "stgallen", "sankt gallen": "stgallen", "saint gall": "stgallen",
    "saint-gall": "stgallen", "san gallo": "stgallen", "stgallen": "stgallen",
}
_CITY_LIST = ", ".join(str(info["name"]) for key, info in CITIES.items() if key != CITY_PRAIL)

PROMPT = (
    f"For questions about free parking spaces in {_CITY_LIST} and at railway stations in Switzerland (P+Rail) "
    "use the swiss_parking tool. City car parks report free spaces; the P+Rail occupancy is an estimate in percent, "
    "so never tell a number of free spaces there. Other towns are not covered: say so."
)


def _plain(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.strip().casefold())
    return "".join(char for char in folded if not unicodedata.combining(char))


@callback
def _entries(hass: HomeAssistant) -> dict[str, SwissParkingConfigEntry]:
    return {entry.data[CONF_CITY]: entry for entry in hass.config_entries.async_loaded_entries(DOMAIN)}


@callback
def _exposed(hass: HomeAssistant, assistant: str | None) -> list[SwissParkingConfigEntry]:
    """What is set up and has a sensor the assistant may see."""
    if assistant is None:
        return []
    registry = er.async_get(hass)
    return [
        entry
        for entry in _entries(hass).values()
        if any(
            entity.domain == "sensor" and async_should_expose(hass, assistant, entity.entity_id)
            for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
        )
    ]


async def _read(hass: HomeAssistant, city: str) -> dict[str, dict[str, Any]]:
    """The car parks of a city, or every P+Rail station. A city that is set
    up is read anyway; another one is read now and kept as long as the
    integration would wait until its next read."""
    entry = _entries(hass).get(city)
    if city != CITY_PRAIL and entry is not None and entry.runtime_data.last_update_success:
        garages: dict[str, dict[str, Any]] = entry.runtime_data.data
        return garages
    cache: dict[str, tuple[datetime, dict[str, dict[str, Any]]]] = hass.data.setdefault(_CACHE, {})
    minutes = PRAIL_UPDATE_INTERVAL_MINUTES if city == CITY_PRAIL else UPDATE_INTERVAL_MINUTES
    kept = cache.get(city)
    if kept is not None and dt_util.utcnow() - kept[0] < timedelta(minutes=minutes):
        return kept[1]
    try:
        garages = await (async_fetch_prail(hass) if city == CITY_PRAIL else async_fetch_city(hass, city))
    except FETCH_ERRORS as err:
        raise HomeAssistantError(
            f"The car parks of {CITIES[city]['name']} cannot be read right now",
            translation_domain=DOMAIN,
            translation_key="car_parks_unreadable",
            translation_placeholders={"city": CITIES[city]["name"]},
        ) from err
    cache[city] = (dt_util.utcnow(), garages)
    return garages


def _filled(**values: Any) -> dict[str, Any]:
    return {key: value for key, value in values.items() if value is not None and value != ""}


def _car_park(garage: dict[str, Any]) -> dict[str, Any]:
    return _filled(
        name=garage["name"],
        free=garage.get("free"),
        spaces=garage.get("total"),
        status=garage.get("status"),
        address=garage.get("address"),
        updated=garage.get("last_update"),
    )


def _station(garage: dict[str, Any], hours: int | None) -> dict[str, Any]:
    level = garage.get("level")
    record = _filled(
        name=garage["name"],
        estimated_occupancy_percent=garage.get("occupancy"),
        level=None if level == STATUS_UNKNOWN else level,
        spaces=garage.get("total"),
        address=garage.get("address"),
    )
    if hours:
        record["typical_occupancy"] = (garage.get("forecast") or [])[:hours]
    return record


class FindParkingTool(Tool):
    """Free spaces in a city, or how full a P+Rail car park is."""

    name = f"{DOMAIN}__find_parking"
    title = "Find a parking space"
    description = (
        f"Get the free spaces of the car parks in {_CITY_LIST} right now, the one with the most free spaces first, "
        "or the estimated occupancy of a P+Rail car park at a railway station anywhere in Switzerland."
    )
    annotations = ToolAnnotations(read_only=True, destructive=False, idempotent=True, open_world=True)
    integration = DOMAIN
    parameters = probatio.Schema(
        {
            probatio.Optional("city", description="One of the cities. Leave out for the user's own, or with station."): str,
            probatio.Optional("station", description="Railway station, for its P+Rail car park"): str,
            probatio.Optional("car_park", description="Only car parks with this in their name or address"): str,
            probatio.Optional("hours", description="With station: also the typical occupancy of this many coming hours"): probatio.All(
                probatio.Coerce(int), probatio.Range(min=1, max=24)
            ),
            probatio.Optional("limit", default=DEFAULT_LIMIT): probatio.All(probatio.Coerce(int), probatio.Range(min=1, max=MAX_LIMIT)),
        }
    )

    @override
    async def async_call(self, hass: HomeAssistant, tool_input: ToolInput, llm_context: LLMContext) -> ToolResult:
        """Look the car parks up."""
        args = self.parameters(tool_input.tool_args)
        if station := _plain(args.get("station") or ""):
            return await self._stations(hass, station, args)
        city: str | None
        if asked := _plain(args.get("city") or ""):
            city = _CITY_NAMES.get(asked)
            if city is None:
                return ToolResult(
                    data={"error": f"No parking guidance system of {args['city']!r} is supported, only {_CITY_LIST}. "
                                   "For the car park of its railway station ask with station."},
                    error=True,
                )
        else:
            own = [entry.data[CONF_CITY] for entry in _exposed(hass, llm_context.assistant)]
            city = next((key for key in own if key != CITY_PRAIL), None)
            if city is None:
                return ToolResult(data={"error": f"Ask for a city: {_CITY_LIST}"}, error=True)

        garages = list((await _read(hass, city)).values())
        if wanted := _plain(args.get("car_park") or ""):
            garages = [garage for garage in garages if wanted in _plain(f"{garage['name']} {garage.get('address') or ''}")]
            if not garages:
                return ToolResult(data={"error": f"No car park {args['car_park']!r} in {CITIES[city]['name']}"}, error=True)
        # A closed car park keeps its number of free spaces in some feeds.
        usable = [garage for garage in garages if garage.get("free") is not None and garage.get("status") != "closed"]
        usable.sort(key=lambda garage: -garage["free"])
        rest = [garage for garage in garages if garage not in usable]
        return ToolResult(
            data={
                "city": CITIES[city]["name"],
                "car_parks_with_free_spaces": sum(garage["free"] > 0 for garage in usable),
                "car_parks": [_car_park(garage) for garage in (usable + rest)[: args["limit"]]],
                "source": CITIES[city]["attribution"],
            }
        )

    async def _stations(self, hass: HomeAssistant, station: str, args: dict[str, Any]) -> ToolResult:
        """The P+Rail car parks of a station, by the beginning of its name."""
        everywhere = list((await _read(hass, CITY_PRAIL)).values())
        named = [garage for garage in everywhere if _plain(garage["name"]) == station]
        found = named or [garage for garage in everywhere if _plain(garage["name"]).startswith(station)]
        found = found or [garage for garage in everywhere if station in _plain(f"{garage['name']} {garage.get('address') or ''}")]
        if not found:
            return ToolResult(data={"error": f"No P+Rail car park with an estimate at {args['station']!r}"}, error=True)
        return ToolResult(
            data={
                "stations": [_station(garage, args.get("hours")) for garage in found[: args["limit"]]],
                "note": "Estimated by the SBB, nothing is counted.",
                "source": CITIES[CITY_PRAIL]["attribution"],
            }
        )


@callback
def async_get_tools(hass: HomeAssistant, llm_context: LLMContext, api_id: str) -> LLMTools | None:
    """The parking tool, for Assist."""
    if api_id != LLM_API_ASSIST or not _entries(hass):
        return None
    prompt = PROMPT
    own = _exposed(hass, llm_context.assistant)
    if cities := [CITIES[entry.data[CONF_CITY]]["name"] for entry in own if entry.data[CONF_CITY] != CITY_PRAIL]:
        prompt += f" The user's own cities: {', '.join(cities)}."
    for entry in own:
        if entry.data[CONF_CITY] == CITY_PRAIL and entry.runtime_data.data:
            stations = "; ".join(garage["name"] for garage in entry.runtime_data.data.values())
            prompt += f" The user's own P+Rail stations: {stations}."
    return LLMTools(tools=[FindParkingTool()], prompt=prompt)
