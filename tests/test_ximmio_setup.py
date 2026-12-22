"""Tests for the Ximmio address and customer ID in the setup and options forms."""
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pytest
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.afvalbeheer.collectors.shared import ximmio
from custom_components.afvalbeheer.const import DEFAULT_CONFIG, DOMAIN

ADDRESS_ID, CUSTOMER_ID = "698629", "456"


@pytest.fixture(autouse=True)
def api():
    """Answer like the Ximmio API: null for an unknown address, a calendar for a known ID."""
    def post(url, data, **kwargs):
        if url.endswith("FetchAdress"):
            known = data["houseNumber"] == "1" or data.get("commercialNumber") == CUSTOMER_ID
            found = [{"UniqueId": ADDRESS_ID, "Community": ""}] if known else None
        else:
            date = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%dT00:00:00")
            types = ["GREEN", "PAPER"] if data.get("isCommercial") else ["GREEN"]
            found = [
                {"_pickupTypeText": name, "pickupDates": [date]} for name in types
            ] if data["uniqueAddressID"] == ADDRESS_ID else None
        return Mock(json=Mock(return_value={"dataList": found}))

    with (
        patch("custom_components.afvalbeheer._async_register_frontend"),
        patch.object(ximmio.requests, "post", side_effect=post) as mock_post,
    ):
        yield mock_post


def _options(result):
    """Return the waste types and the current value per field of the resources form."""
    schema = result["data_schema"].schema
    values = {
        str(key): (key.description or {}).get("suggested_value") or (
            key.default() if callable(key.default) else None)
        for key in schema
    }
    return sorted(schema["resources"].config["options"]), values


async def _resources_form(hass, house_number):
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": "user"})
    for user_input in (
        {"wastecollector": "ACV"},
        {"postcode": "1234AB", "streetnumber": house_number},
        {"use_custom_mapping": False},
    ):
        result = await flow.async_configure(result["flow_id"], user_input)
    assert result["step_id"] == "resources"
    return result


@pytest.mark.parametrize("ids, resources", [
    ({"addressid": ADDRESS_ID}, ["GFT"]),
    ({"customerid": CUSTOMER_ID}, ["GFT", "Papier"]),
])
async def test_setup_of_an_address_that_is_only_found_with_an_id(hass, ids, resources):
    result = await _resources_form(hass, "99")
    assert result["errors"] == {"base": "no_resources"}
    configure = hass.config_entries.flow.async_configure

    result = await configure(result["flow_id"], {"resources": [], "name": "Office", **ids})

    # The waste types are known now, so they can be selected. Other input is kept.
    assert (result["type"], result["errors"]) == (FlowResultType.FORM, {})
    options, values = _options(result)
    assert options == resources
    assert {"name": "Office", **ids}.items() <= values.items()

    result = await configure(result["flow_id"], {"resources": resources, "name": "Office", **ids})
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert ids.items() <= result["data"].items()
    assert len(hass.data[DOMAIN][result["result"].entry_id]["waste_data"].collections) == len(resources)


async def test_setup_without_an_id_is_created_at_once(hass):
    result = await _resources_form(hass, "1")
    assert not result["errors"]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"resources": ["GFT"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_wrong_id_keeps_showing_the_error(hass):
    result = await _resources_form(hass, "99")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"resources": [], "addressid": "wrong"})
    assert result["errors"] == {"base": "no_resources"}
    assert _options(result)[1]["addressid"] == "wrong"


async def test_options_form_uses_the_configured_id(hass):
    entry = MockConfigEntry(domain=DOMAIN, version=3, minor_version=2, data={
        **DEFAULT_CONFIG, "id": "test", "wastecollector": "ACV", "postcode": "1234AB",
        "streetnumber": "99", "resources": ["GFT"], "addressid": ADDRESS_ID,
    })
    entry.add_to_hass(hass)
    options = hass.config_entries.options
    result = await options.async_init(entry.entry_id)
    for user_input in (
        {"wastecollector": "ACV"},
        {"postcode": "1234AB", "streetnumber": "99"},
        {"use_custom_mapping": False},
    ):
        result = await options.async_configure(result["flow_id"], user_input)
    assert not result["errors"]

    result = await options.async_configure(result["flow_id"], {"resources": ["GFT"], "addressid": ADDRESS_ID})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["addressid"] == ADDRESS_ID
