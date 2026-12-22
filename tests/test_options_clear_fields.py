"""Tests for emptying optional text fields in the options form.

The Home Assistant frontend leaves empty fields out of the submitted data.
"""
from unittest.mock import patch

import pytest
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.afvalbeheer.const import DEFAULT_CONFIG, DOMAIN

ADDRESS = {"postcode": "1234AB", "streetnumber": "1"}
OPTIONAL = {
    "AfvalAlert": {"suffix": "a"},
    "Omrin": {"suffix": "a", "email": "user@example.com", "password": "secret"},
    "ACV": {"suffix": "a", "addressid": "123", "customerid": "456"},
}


async def _submit(hass, collector, values):
    """Go through the options form with the given optional values."""
    entry = MockConfigEntry(domain=DOMAIN, version=3, minor_version=2, data={
        **DEFAULT_CONFIG, **ADDRESS, "id": "test", "wastecollector": collector,
        "resources": ["GFT"], **OPTIONAL[collector],
    })
    entry.add_to_hass(hass)
    steps = {
        "init": {"wastecollector": collector},
        "address": {**ADDRESS, **{k: v for k, v in values.items() if k == "suffix"}},
        "omrin_credentials": {k: v for k, v in values.items() if k in ("email", "password")},
        "mapping": {"use_custom_mapping": False},
        "resources": {"resources": ["GFT"], **{k: v for k, v in values.items() if k in ("addressid", "customerid")}},
    }
    shown = {}
    with (
        patch("custom_components.afvalbeheer._async_register_frontend"),
        patch(
            "custom_components.afvalbeheer.config_flow._async_get_available_resources",
            return_value={"error": None, "resources": ["GFT"]},
        ),
    ):
        result = await hass.config_entries.options.async_init(entry.entry_id)
        while result["type"] is FlowResultType.FORM:
            for key in result["data_schema"].schema:
                shown[str(key)] = (key.description or {}).get("suggested_value") or (
                    key.default() if callable(key.default) else None)
            result = await hass.config_entries.options.async_configure(
                result["flow_id"], steps[result["step_id"]])
    assert result["type"] is FlowResultType.CREATE_ENTRY
    config = {**entry.data, **entry.options}
    return {key: config.get(key) for key in OPTIONAL[collector]}, shown


@pytest.mark.parametrize("collector", OPTIONAL)
async def test_emptied_fields_are_cleared(hass, collector):
    saved, _ = await _submit(hass, collector, {})
    assert saved == dict.fromkeys(OPTIONAL[collector], "")


@pytest.mark.parametrize("collector", OPTIONAL)
async def test_current_values_are_shown_and_kept(hass, collector):
    saved, shown = await _submit(hass, collector, OPTIONAL[collector])
    assert saved == OPTIONAL[collector]
    assert {key: shown[key] for key in OPTIONAL[collector]} == OPTIONAL[collector]
