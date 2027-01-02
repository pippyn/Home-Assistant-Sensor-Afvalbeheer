"""Tests for the Omrin weight sensors."""
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.afvalbeheer.collectors.individual.omrin import OmrinCollector
from custom_components.afvalbeheer.const import (
    CONF_ENTRY_ID,
    CONF_NAME,
    CONF_POSTCODE,
    CONF_RESOURCES,
    CONF_STREET_NUMBER,
    CONF_WASTE_COLLECTOR,
    DEFAULT_CONFIG,
    DOMAIN,
)
from custom_components.afvalbeheer.sensor import OmrinWeightSensor

YEAR = datetime.now().year

CONFIG = {
    CONF_WASTE_COLLECTOR: "omrin",
    CONF_NAME: "",
    CONF_POSTCODE: "1234AB",
    CONF_STREET_NUMBER: "1",
    CONF_RESOURCES: ["Restafval"],
    CONF_ENTRY_ID: "entry",
}


def _sensor(hass, days, waste_type="Restafval"):
    """Return an updated sensor for (date, status, weight) days from the API."""
    years = {}
    for date, status, weight in days:
        years.setdefault(int(date[:4]), []).append({"date": date, "status": status, "weight": weight})
    collector = OmrinCollector(hass, "omrin", "1234AB", "1", "", {}, "user@example.com", "secret")
    collector._OmrinCollector__parse_diftar_data({"fractions": [{"type": "RESTAFVAL", "years": [
        {"yearNumber": year, "months": [{"weeks": [{"days": year_days}]}]} for year, year_days in years.items()
    ]}]})
    sensor = OmrinWeightSensor(SimpleNamespace(collector=collector), waste_type, dict(CONFIG))
    sensor.hass = hass
    sensor.entity_id = "sensor.weight"
    sensor.update()
    return sensor


async def test_weight_of_this_year_and_of_each_emptying(hass):
    sensor = _sensor(hass, [
        (f"{YEAR - 1}-12-20", "COMPLETED", 10.0),
        (f"{YEAR}-01-05", "COMPLETED", 40.5),
        (f"{YEAR}-01-19", "COMPLETED", 30.0),
        (f"{YEAR}-02-02", "MISSED", 99.0),
    ])

    assert float(sensor.state) == 70.5
    assert sensor.last_reset == dt_util.start_of_local_day(datetime(YEAR, 1, 1))
    attributes = sensor.extra_state_attributes
    assert attributes["last_emptied"] == f"{YEAR}-01-19"
    assert attributes["last_weight"] == 30.0
    assert attributes["weights_this_year"] == [
        {"date": f"{YEAR}-01-19", "weight": 30.0},
        {"date": f"{YEAR}-01-05", "weight": 40.5},
    ]
    assert attributes[f"gewicht_{YEAR - 1}"] == 10.0
    assert attributes[f"gewicht_{YEAR}"] == 70.5


async def test_new_year_starts_at_zero(hass):
    sensor = _sensor(hass, [(f"{YEAR - 1}-12-20", "COMPLETED", 10.0)])

    assert float(sensor.state) == 0
    assert sensor.extra_state_attributes["last_weight"] == 10.0


@pytest.mark.parametrize("weight", [None, 0])
async def test_a_bin_that_is_not_weighed_is_unknown_not_zero(hass, weight):
    sensor = _sensor(hass, [(f"{YEAR}-01-05", "COMPLETED", weight)])

    assert sensor.state is None
    assert sensor.extra_state_attributes["last_weight"] is None


async def test_a_bin_missing_from_the_data_is_unknown(hass):
    sensor = _sensor(hass, [(f"{YEAR}-01-05", "COMPLETED", 40.5)], waste_type="Papier")

    assert sensor.state is None
    assert sensor.extra_state_attributes["weights_this_year"] == []


async def test_partial_year_is_unknown_not_a_partial_total(hass):
    sensor = _sensor(hass, [
        (f"{YEAR}-01-05", "COMPLETED", 40.5),
        (f"{YEAR}-01-19", "COMPLETED", None),
    ])
    assert sensor.state is None
    assert f"gewicht_{YEAR}" not in sensor.extra_state_attributes
    assert sensor.extra_state_attributes['last_weight'] is None


async def test_historical_weight_does_not_make_unweighed_current_year_zero(hass):
    sensor = _sensor(hass, [
        (f"{YEAR - 1}-12-20", "COMPLETED", 10.0),
        (f"{YEAR}-01-05", "COMPLETED", None),
    ])
    assert sensor.state is None
    assert sensor.extra_state_attributes[f'gewicht_{YEAR - 1}'] == 10.0


async def test_cached_previous_year_total_is_not_published_after_rollover(hass):
    sensor = _sensor(hass, [(f"{YEAR}-01-05", "COMPLETED", 40.5)])
    with patch('custom_components.afvalbeheer.sensor.dt_util.now', return_value=dt_util.as_local(
        datetime(YEAR + 1, 1, 1, 12, tzinfo=dt_util.UTC)
    )):
        sensor.update()
    assert sensor.state is None


async def test_the_sensor_is_added_with_what_statistics_need(hass):
    diftar = {"fractions": [{"type": "RESTAFVAL", "years": [{"yearNumber": YEAR, "months": [{"weeks": [
        {"days": [{"date": f"{YEAR}-01-05", "status": "COMPLETED", "weight": 40.5}]},
    ]}]}]}]}
    entry = MockConfigEntry(domain=DOMAIN, version=3, minor_version=2, data={
        **DEFAULT_CONFIG, "id": "test", "wastecollector": "Omrin", "postcode": "1234AB",
        "streetnumber": "1", "resources": ["Restafval"], "email": "user@example.com", "password": "secret",
    })
    entry.add_to_hass(hass)
    with (
        patch("custom_components.afvalbeheer._async_register_frontend"),
        patch.object(OmrinCollector, "_OmrinCollector__login"),
        patch.object(OmrinCollector, "_OmrinCollector__fetch_calendar", return_value=[
            {"date": f"{YEAR + 1}-01-05T00:00:00", "type": "RESTAFVAL"},
        ]),
        patch.object(OmrinCollector, "_OmrinCollector__fetch_diftar", return_value=diftar),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    states = [s for s in hass.states.async_all("sensor") if s.entity_id.endswith("restafval_gewicht_dit_jaar")]
    assert len(states) == 1
    assert float(states[0].state) == 40.5
    assert states[0].attributes["unit_of_measurement"] == "kg"
    assert states[0].attributes["device_class"] == "weight"
    assert states[0].attributes["state_class"] == "total"
    assert states[0].attributes["last_reset"].startswith(f"{YEAR}-01-01T00:00:00")
