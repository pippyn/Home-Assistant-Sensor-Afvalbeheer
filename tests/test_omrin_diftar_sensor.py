"""Tests for the state of the Omrin diftar sensors."""
from datetime import datetime
from types import SimpleNamespace

from custom_components.afvalbeheer.const import (
    CONF_ENTRY_ID,
    CONF_NAME,
    CONF_POSTCODE,
    CONF_RESOURCES,
    CONF_STREET_NUMBER,
    CONF_WASTE_COLLECTOR,
)
from custom_components.afvalbeheer.sensor import OmrinDiftarSensor

CONFIG = {
    CONF_WASTE_COLLECTOR: "omrin",
    CONF_NAME: "",
    CONF_POSTCODE: "1234AB",
    CONF_STREET_NUMBER: "1",
    CONF_RESOURCES: ["Restafval", "GFT"],
    CONF_ENTRY_ID: "entry",
}


def _sensor(waste_type, diftar_data):
    collector = SimpleNamespace(
        diftar_data=diftar_data, has_credentials=True,
        last_update_success=True, last_successful_update=None,
    )
    return OmrinDiftarSensor(SimpleNamespace(collector=collector), waste_type, dict(CONFIG))


def _info(dates):
    return {
        "current_year_dates": dates,
        "current_year_count": len(dates),
        "last_emptied": dates[0] if dates else None,
        "total_weight": 0,
        "per_year_counts": {},
    }


def test_a_bin_with_emptyings_shows_the_count():
    sensor = _sensor("Restafval", {"Restafval": _info([datetime(2026, 3, 5)])})

    sensor.update()

    assert sensor.state == 1
    assert sensor.extra_state_attributes["last_emptied"] == "2026-03-05"


def test_a_bin_in_the_data_without_emptyings_shows_zero():
    sensor = _sensor("Restafval", {"Restafval": _info([])})

    sensor.update()

    assert sensor.state == 0


def test_a_bin_missing_from_the_data_is_unknown_not_zero():
    sensor = _sensor("GFT", {"Restafval": _info([datetime(2026, 3, 5)])})

    sensor.update()

    assert sensor.state is None
    assert sensor.extra_state_attributes["total_count_this_year"] is None
    assert sensor.extra_state_attributes["emptied_dates_this_year"] == []


def test_no_data_at_all_is_unknown():
    sensor = _sensor("Restafval", {})

    sensor.update()

    assert sensor.state is None
