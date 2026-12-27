"""Sensors: one free-spaces sensor per garage of the configured city, or one
estimated-occupancy sensor per chosen P+Rail station.

Garages can appear/disappear in the source feeds, so the entity list is
diffed on every coordinator update (same pattern as the connector sensors
of the charging-stations integration). A garage that leaves the feed is
removed together with its entity-registry row (see cleanup.py), so it does
not linger as a "restored" unavailable entity after the next restart."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from .cleanup import async_remove_entity, async_remove_orphans
from .const import CITIES, DOMAIN, STATUS_CLOSED, STATUS_UNKNOWN
from .coordinator import SwissParkingConfigEntry, SwissParkingCoordinator
from .device import device_info

_LOGGER = logging.getLogger(__name__)

# Read-only entities fed by the entry's coordinator: nothing to limit.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: SwissParkingConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    known: dict[str, GarageFreeSpacesSensor] = {}
    sensor_class = PrailOccupancySensor if coordinator.is_prail else GarageFreeSpacesSensor
    city_slug = slugify(CITIES[coordinator.city]["name"])

    @callback
    def _sync_entities() -> None:
        garages = coordinator.data or {}

        new_entities = []
        for garage_id, garage in garages.items():
            if garage_id not in known:
                known[garage_id] = sensor_class(hass, coordinator, entry, garage_id, city_slug)
                new_entities.append(known[garage_id])
        if new_entities:
            async_add_entities(new_entities)

        for garage_id in [g for g in known if g not in garages]:
            entry.async_create_task(hass, async_remove_entity(hass, known.pop(garage_id)))

    entry.async_on_unload(coordinator.async_add_listener(_sync_entities))
    _sync_entities()
    async_remove_orphans(hass, entry, "sensor", known)


class GarageFreeSpacesSensor(CoordinatorEntity[SwissParkingCoordinator], SensorEntity):
    """Free spaces of one garage; everything else as attributes. Named
    after the car park (as the feed spells it) under the city's device, so
    the full name reads "Parkhäuser Bern Bahnhof"; the translation key
    translates the status attribute."""

    _attr_has_entity_name = True
    _attr_translation_key = "free_spaces"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        hass: HomeAssistant,
        coordinator: SwissParkingCoordinator,
        entry: SwissParkingConfigEntry,
        garage_id: str,
        city_slug: str,
    ) -> None:
        super().__init__(coordinator)
        self._garage_id = garage_id
        garage = (coordinator.data or {}).get(garage_id, {})
        self._attr_name = garage.get("name") or garage_id
        self._attr_unique_id = f"{entry.entry_id}_{garage_id}"
        self._attr_device_info = device_info(hass, entry)
        self._attr_attribution = CITIES[coordinator.city]["attribution"]
        # Suggested id, applied when the sensor is first registered; the city
        # slug is the per-entry discriminator (one config entry per city).
        self.entity_id = f"sensor.parking_{city_slug}_{slugify(self._attr_name)}"

    def _garage(self) -> dict[str, Any]:
        return (self.coordinator.data or {}).get(self._garage_id) or {}

    @property
    def native_value(self) -> int | None:
        return self._garage().get("free")

    @property
    def icon(self) -> str | None:
        """Only "closed" is set here: it is an attribute, and icons.json
        picks an icon by the state (the free spaces) alone."""
        return "mdi:garage-lock" if self._garage().get("status") == STATUS_CLOSED else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        garage = self._garage()
        total = garage.get("total")
        free = garage.get("free")
        occupancy = None
        if total and free is not None and total > 0:
            occupancy = round((total - free) * 100 / total)
        return {
            "status": garage.get("status") or STATUS_UNKNOWN,
            "total": total,
            "occupancy_percent": occupancy,
            "address": garage.get("address"),
            "link": garage.get("link"),
            "latitude": garage.get("latitude"),
            "longitude": garage.get("longitude"),
            "last_update": garage.get("last_update"),
        }


class PrailOccupancySensor(GarageFreeSpacesSensor):
    """Estimated occupancy of one P+Rail car park in percent. The SBB counts
    nothing there, so this is no number of free spaces."""

    _attr_translation_key = "estimated_occupancy"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_suggested_display_precision = 0
    _unrecorded_attributes = frozenset({"forecast"})

    @property
    def native_value(self) -> int | None:
        return self._garage().get("occupancy")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        garage = self._garage()
        return {
            "level": garage.get("level") or STATUS_UNKNOWN,
            "total": garage.get("total"),
            "forecast": garage.get("forecast") or [],
            "address": garage.get("address"),
            "link": garage.get("link"),
            "latitude": garage.get("latitude"),
            "longitude": garage.get("longitude"),
            "last_update": garage.get("last_update"),
        }
