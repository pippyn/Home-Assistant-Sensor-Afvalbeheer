"""Tests for the state sensors show right after a start or reload."""
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pytest
import requests
from homeassistant.core import State
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
    mock_restore_cache,
)

from custom_components.afvalbeheer.collectors.individual import afval_alert
from custom_components.afvalbeheer.const import DEFAULT_CONFIG, DOMAIN

PREFIX = "sensor.afvalbeheer_afvalalert_"
TOMORROW = f"{PREFIX}morgen"


@pytest.fixture
def api():
    """Pickup tomorrow for postcode 1111AA and in five days for any other."""
    def get(url, *args, **kwargs):
        days = 1 if "1111AA" in str((url, args, kwargs)) else 5
        # The sensors compare with the local time of the machine, not of Home Assistant.
        date = (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d")
        return Mock(json=Mock(return_value={"items": [{"date": date, "type": "gft"}]}))

    with (
        patch("custom_components.afvalbeheer._async_register_frontend"),
        patch.object(afval_alert.requests, "get", side_effect=get) as mock_get,
    ):
        yield mock_get


async def _setup(hass, postcode):
    entry = MockConfigEntry(domain=DOMAIN, version=3, minor_version=2, data={
        **DEFAULT_CONFIG, "id": "test", "wastecollector": "AfvalAlert",
        "postcode": postcode, "streetnumber": "1", "resources": ["GFT"],
    })
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_new_address_does_not_trigger_automations_with_the_old_pickup(hass, api):
    entry = await _setup(hass, "1111AA")
    assert hass.states.get(TOMORROW).state == "GFT"
    calls = async_mock_service(hass, "test", "notify")
    assert await async_setup_component(hass, "automation", {"automation": {
        "triggers": {"trigger": "state", "entity_id": TOMORROW, "to": "GFT"},
        "actions": {"action": "test.notify"},
    }})
    await hass.async_block_till_done()

    hass.config_entries.async_update_entry(entry, data={**entry.data, "postcode": "2222BB"})
    await hass.async_block_till_done()

    assert calls == []
    assert hass.states.get(TOMORROW).state == "Geen"


async def test_start_shows_the_new_calendar_instead_of_the_restored_state(hass, api):
    """The restored state is outdated when Home Assistant was off at midnight."""
    mock_restore_cache(hass, [
        State(f"{PREFIX}gft", "Morgen, 01-01-2020", {"Days_until": 1, "Sort_date": 20200101}),
        State(TOMORROW, "GFT"),
        State(f"{PREFIX}eerstvolgende", "Morgen, 01-01-2020: GFT"),
    ])

    await _setup(hass, "2222BB")

    assert hass.states.get(TOMORROW).state == "Geen"
    gft = hass.states.get(f"{PREFIX}gft")
    assert "2020" not in gft.state
    assert gft.attributes["Days_until"] == 5
    assert "2020" not in hass.states.get(f"{PREFIX}eerstvolgende").state


async def test_restored_state_is_kept_without_any_calendar(hass, api):
    api.side_effect = requests.exceptions.ConnectionError
    mock_restore_cache(hass, [State(f"{PREFIX}gft", "Morgen, 01-01-2020")])

    await _setup(hass, "2222BB")

    assert hass.states.get(f"{PREFIX}gft").state == "Morgen, 01-01-2020"
