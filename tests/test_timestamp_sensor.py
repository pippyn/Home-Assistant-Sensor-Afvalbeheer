"""Tests for the "Date as Timestamp" option in Home Assistant automations."""
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pytest
import requests
from homeassistant.core import State
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry, async_fire_time_changed, async_mock_service,
    mock_restore_cache,
)

from custom_components.afvalbeheer.collectors.individual import afval_alert
from custom_components.afvalbeheer.const import DEFAULT_CONFIG, DOMAIN

ENTITY_ID = "sensor.afvalbeheer_afvalalert_gft"


@pytest.fixture
def restored_state():
    return None


@pytest.fixture
async def pickup(hass, restored_state):
    """Set up a timestamp sensor and return the pickup date."""
    if restored_state is not None:
        mock_restore_cache(hass, [State(ENTITY_ID, restored_state)])
    await hass.config.async_set_time_zone("Europe/Amsterdam")
    date = (dt_util.now() + timedelta(days=2)).date()
    response = Mock(json=Mock(return_value={"items": [{"date": date.isoformat(), "type": "gft"}]}))
    entry = MockConfigEntry(domain=DOMAIN, version=3, minor_version=2, data={
        **DEFAULT_CONFIG, "id": "test", "wastecollector": "AfvalAlert", "postcode": "1234AB",
        "streetnumber": "1", "resources": ["GFT"], "dateobject": True,
    })
    entry.add_to_hass(hass)
    with (
        patch("custom_components.afvalbeheer._async_register_frontend"),
        # Without a calendar, the sensor keeps showing the restored state.
        patch.object(
            afval_alert.requests, "get", return_value=response,
            side_effect=None if restored_state is None else requests.exceptions.ConnectionError,
        ),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        # Moving the clock must not also run the daily refresh at the same moment.
        hass.data[DOMAIN][entry.entry_id]["waste_data"].async_stop()
        yield date


async def test_state_is_local_midnight_with_a_time_zone(hass, pickup):
    state = hass.states.get(ENTITY_ID)
    assert state.attributes["device_class"] == "timestamp"
    value = datetime.fromisoformat(state.state)
    assert value.tzinfo is not None
    assert value == dt_util.start_of_local_day(pickup)
    # Templates that only use the date part keep working.
    assert state.state[:10] == pickup.isoformat()


async def test_time_trigger_fires_before_the_pickup(hass, pickup, caplog):
    calls = async_mock_service(hass, "test", "notify")
    assert await async_setup_component(hass, "automation", {"automation": {
        "triggers": {"trigger": "time", "at": {"entity_id": ENTITY_ID, "offset": "-05:00:00"}},
        "actions": {"action": "test.notify"},
    }})
    await hass.async_block_till_done()
    evening_before = dt_util.start_of_local_day(pickup) - timedelta(hours=5)

    async_fire_time_changed(hass, evening_before - timedelta(minutes=1))
    await hass.async_block_till_done()
    assert calls == []

    async_fire_time_changed(hass, evening_before + timedelta(seconds=1))
    await hass.async_block_till_done()
    assert "can't compare offset-naive and offset-aware datetimes" not in caplog.text
    assert len(calls) == 1


@pytest.mark.parametrize("restored_state, expected", [
    ("2026-01-02 00:00:00", "2026-01-02T00:00:00+01:00"),
    ("2026-07-02T00:00:00+02:00", "2026-07-02T00:00:00+02:00"),
    ("Donderdag, 02-01-2026", "unknown"),
    ("unknown", "unknown"),
])
async def test_restored_state_is_a_valid_timestamp(hass, pickup, expected):
    """An older version stored no time zone, or text before the option was enabled."""
    assert hass.states.get(ENTITY_ID).state == expected
