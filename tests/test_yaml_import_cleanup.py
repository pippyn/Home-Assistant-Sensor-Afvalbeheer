"""Tests for replacing old YAML sensors during the YAML import."""
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

from custom_components.afvalbeheer.collectors.individual import afval_alert
from custom_components.afvalbeheer.const import DOMAIN


async def test_import_replaces_old_yaml_sensor_on_first_start(hass):
    """Removing the old sensor must not stop the config entry from being created."""
    registry = er.async_get(hass)
    old = registry.async_get_or_create("sensor", DOMAIN, "old_gft", suggested_object_id="gft")
    unrelated = registry.async_get_or_create("sensor", "other", "gft", suggested_object_id="other_gft")
    response = Mock()
    response.json.return_value = {"items": [
        {"date": (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d"), "type": "gft"},
    ]}

    with (
        patch("custom_components.afvalbeheer._async_register_frontend"),
        patch.object(afval_alert.requests, "get", return_value=response),
    ):
        assert await async_setup_component(hass, DOMAIN, {DOMAIN: {
            "wastecollector": "AfvalAlert", "resources": ["gft"],
            "postcode": "1234AB", "streetnumber": 1,
        }})
        await hass.async_block_till_done()

    entries = hass.config_entries.async_entries(DOMAIN)
    assert [entry.state for entry in entries] == [ConfigEntryState.LOADED]
    assert registry.async_get_entity_id("sensor", DOMAIN, old.unique_id) is None
    assert registry.async_get(unrelated.entity_id) is not None
    assert any(
        entity.domain == "sensor" and entity.config_entry_id == entries[0].entry_id
        for entity in registry.entities.values()
    )
