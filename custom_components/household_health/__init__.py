"""Household Health & Fasting integration setup and domain services."""

from __future__ import annotations

import logging
from typing import Any
import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv
from homeassistant.util import slugify

from .const import (
    DOMAIN,
    PLATFORMS,
    SERVICE_BREAK_FAST,
    SERVICE_LOG_INTAKE,
    SERVICE_RESET_CYCLE,
    SERVICE_START_FAST,
    SERVICE_TOGGLE_FAST,
)
from .coordinator import PersonHealthCoordinator

_LOGGER = logging.getLogger(__name__)


def _find_coordinator(hass: HomeAssistant, person_key: str) -> PersonHealthCoordinator | None:
    """Find a person's coordinator by slug, display name, person.entity, or entry_id."""
    coordinators: dict[str, PersonHealthCoordinator] = hass.data.get(DOMAIN, {})
    target = slugify(person_key.replace("person.", ""))
    for entry_id, coord in coordinators.items():
        if (
            entry_id == person_key
            or coord.person_slug == target
            or slugify(coord.config.get("person_entity", "").replace("person.", "")) == target
        ):
            return coord
    return None


def _register_domain_services(hass: HomeAssistant) -> None:
    """Register domain-level actions once so dashboard chips can log macro presets cleanly."""
    if hass.services.has_service(DOMAIN, SERVICE_LOG_INTAKE):
        return

    async def _handle_log_intake(call: ServiceCall) -> None:
        coord = _find_coordinator(hass, str(call.data["person"]))
        if not coord:
            _LOGGER.warning("Household Health person not found: %s", call.data["person"])
            return
        await coord.async_log_intake(
            calories=float(call.data.get("calories", 0.0)),
            protein_g=float(call.data.get("protein_g", 0.0)),
            carbs_g=float(call.data.get("carbs_g", 0.0)),
            fiber_g=float(call.data.get("fiber_g", 0.0)),
            water_oz=float(call.data.get("water_oz", 0.0)),
            caffeine_servings=int(call.data.get("caffeine_servings", 0)),
            electrolyte_servings=int(call.data.get("electrolyte_servings", 0)),
            protein_snacks=int(call.data.get("protein_snacks", 0)),
        )

    async def _handle_start_fast(call: ServiceCall) -> None:
        coord = _find_coordinator(hass, str(call.data["person"]))
        if coord:
            await coord.async_start_fast(float(call.data.get("backdate_minutes", 0.0)))

    async def _handle_break_fast(call: ServiceCall) -> None:
        coord = _find_coordinator(hass, str(call.data["person"]))
        if coord:
            await coord.async_break_fast(float(call.data.get("backdate_minutes", 0.0)))

    async def _handle_toggle_fast(call: ServiceCall) -> None:
        coord = _find_coordinator(hass, str(call.data["person"]))
        if coord:
            await coord.async_toggle_fast()

    async def _handle_reset_cycle(call: ServiceCall) -> None:
        coord = _find_coordinator(hass, str(call.data["person"]))
        if coord:
            await coord.async_reset_cycle()

    hass.services.async_register(
        DOMAIN,
        SERVICE_LOG_INTAKE,
        _handle_log_intake,
        schema=vol.Schema(
            {
                vol.Required("person"): cv.string,
                vol.Optional("calories", default=0): vol.Coerce(float),
                vol.Optional("protein_g", default=0): vol.Coerce(float),
                vol.Optional("carbs_g", default=0): vol.Coerce(float),
                vol.Optional("fiber_g", default=0): vol.Coerce(float),
                vol.Optional("water_oz", default=0): vol.Coerce(float),
                vol.Optional("caffeine_servings", default=0): vol.Coerce(int),
                vol.Optional("electrolyte_servings", default=0): vol.Coerce(int),
                vol.Optional("protein_snacks", default=0): vol.Coerce(int),
            }
        ),
    )
    fast_schema = vol.Schema(
        {
            vol.Required("person"): cv.string,
            vol.Optional("backdate_minutes", default=0): vol.Coerce(float),
        }
    )
    hass.services.async_register(DOMAIN, SERVICE_START_FAST, _handle_start_fast, schema=fast_schema)
    hass.services.async_register(DOMAIN, SERVICE_BREAK_FAST, _handle_break_fast, schema=fast_schema)
    hass.services.async_register(
        DOMAIN,
        SERVICE_TOGGLE_FAST,
        _handle_toggle_fast,
        schema=vol.Schema({vol.Required("person"): cv.string}),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_RESET_CYCLE,
        _handle_reset_cycle,
        schema=vol.Schema({vol.Required("person"): cv.string}),
    )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up a Person Device entry for Household Health & Fasting."""
    hass.data.setdefault(DOMAIN, {})
    _register_domain_services(hass)

    coordinator = PersonHealthCoordinator(hass, entry)
    await coordinator.async_setup()
    await coordinator.async_config_entry_first_refresh()

    hass.data[DOMAIN][entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload entry when OptionsFlow updates sex profile, shift calendar, or BMR parameters."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a Person Device entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coord: PersonHealthCoordinator | None = hass.data[DOMAIN].pop(entry.entry_id, None)
        if coord:
            await coord.async_shutdown_listeners()
    return unload_ok
