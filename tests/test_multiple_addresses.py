"""Tests for several entries that use the same waste collector."""
import asyncio
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pytest
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.afvalbeheer.collectors.individual import afval_alert
from custom_components.afvalbeheer.const import DEFAULT_CONFIG, DOMAIN

SENSORS_PER_ENTRY = 4  # gft, today, tomorrow and first upcoming


@pytest.fixture(autouse=True)
def api():
    response = Mock()
    response.json.return_value = {"items": [
        {"date": (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d"), "type": "gft"},
    ]}
    with (
        patch("custom_components.afvalbeheer._async_register_frontend"),
        patch.object(afval_alert.requests, "get", return_value=response),
    ):
        yield


def _entry(hass, postcode):
    entry = MockConfigEntry(domain=DOMAIN, version=3, minor_version=2, data={
        **DEFAULT_CONFIG, "id": postcode, "wastecollector": "AfvalAlert",
        "postcode": postcode, "streetnumber": "1", "resources": ["GFT"],
    })
    entry.add_to_hass(hass)
    return entry


async def _setup(hass, *entries):
    """Set up entries at the same time, without loading any other entry."""
    hass.config.components.add(DOMAIN)
    await asyncio.gather(*(hass.config_entries.async_setup(entry.entry_id) for entry in entries))
    await hass.async_block_till_done()


def _sensors(hass, entry):
    """Return the unique ID per loaded sensor of an entry."""
    return {
        entity.entity_id: entity.unique_id
        for entity in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if entity.domain == "sensor" and hass.states.get(entity.entity_id).state != "unavailable"
    }


async def test_second_address_gets_its_own_sensors(hass):
    first, second = _entry(hass, "1111AA"), _entry(hass, "2222BB")
    await _setup(hass, first)
    before = _sensors(hass, first)
    assert before["sensor.afvalbeheer_afvalalert_gft"] == "afvalalert_gft"

    await _setup(hass, second)

    assert _sensors(hass, first) == before
    assert len(_sensors(hass, second)) == SENSORS_PER_ENTRY


async def test_entries_set_up_at_the_same_time_do_not_share_sensors(hass):
    first, second = _entry(hass, "1111AA"), _entry(hass, "2222BB")

    await _setup(hass, first, second)

    assert len(_sensors(hass, first)) == len(_sensors(hass, second)) == SENSORS_PER_ENTRY


async def test_sensors_stay_with_their_entry_in_any_start_order(hass):
    first, second = _entry(hass, "1111AA"), _entry(hass, "2222BB")
    await _setup(hass, first)
    await _setup(hass, second)
    before = _sensors(hass, first), _sensors(hass, second)

    for entry in (first, second):
        await hass.config_entries.async_unload(entry.entry_id)
    await _setup(hass, second)
    await _setup(hass, first)

    assert (_sensors(hass, first), _sensors(hass, second)) == before


async def test_second_address_keeps_its_sensors_after_the_first_is_removed(hass):
    first, second = _entry(hass, "1111AA"), _entry(hass, "2222BB")
    await _setup(hass, first)
    await _setup(hass, second)
    before = _sensors(hass, second)

    await hass.config_entries.async_remove(first.entry_id)
    await hass.config_entries.async_reload(second.entry_id)
    await hass.async_block_till_done()

    assert len(before) == SENSORS_PER_ENTRY
    assert _sensors(hass, second) == before


async def test_existing_sensors_stay_with_the_entry_that_owns_them(hass):
    """After updating, the registry decides which address keeps the existing IDs."""
    first, second = _entry(hass, "1111AA"), _entry(hass, "2222BB")
    existing = er.async_get(hass).async_get_or_create(
        "sensor", DOMAIN, "afvalalert_gft", config_entry=second, suggested_object_id="my_gft")

    await _setup(hass, first)
    await _setup(hass, second)

    assert _sensors(hass, second)[existing.entity_id] == "afvalalert_gft"
    assert len(_sensors(hass, first)) == len(_sensors(hass, second)) == SENSORS_PER_ENTRY
