"""Tests for the stored RecycleApp location IDs."""
from unittest.mock import Mock, patch

import pytest

from custom_components.afvalbeheer.collectors.individual import recycle_app
from custom_components.afvalbeheer.collectors.individual.recycle_app import RecycleApp

STREET_IDS = {"Kerkstraat": "id-kerkstraat", "Stationsstraat": "id-stationsstraat"}


@pytest.fixture
def api():
    """Answer like the RecycleApp API and record the requested endpoints."""
    requested = []

    def get(url, params, **kwargs):
        endpoint = url.rsplit("/", 1)[-1]
        requested.append((endpoint, params.get("streetId")))
        items = {
            "zipcodes": [{"id": "zip"}],
            "streets": [{"id": STREET_IDS.get(params.get("q")), "name": params.get("q")}],
            "collections": [{"timestamp": "2099-01-02T00:00:00Z", "fraction": {"name": {"nl": "GFT"}}}],
        }[endpoint]
        return Mock(status_code=200, json=Mock(return_value={"items": items}))

    with patch.object(recycle_app.requests, "get", side_effect=get):
        yield requested


def _collector(hass, street_name):
    return RecycleApp(hass, "recycleapp", "9000", "1", "", {}, street_name)


async def test_changed_street_is_looked_up_again(hass, api):
    assert await _collector(hass, "Kerkstraat").update() is True
    api.clear()

    assert await _collector(hass, "Stationsstraat").update() is True

    assert api[-1] == ("collections", "id-stationsstraat")


async def test_unchanged_street_reuses_stored_ids(hass, api):
    assert await _collector(hass, "Kerkstraat").update() is True
    api.clear()

    assert await _collector(hass, "Kerkstraat").update() is True

    assert api == [("collections", "id-kerkstraat")]


async def test_ids_stored_without_a_street_are_looked_up_once(hass, api):
    """IDs saved by older versions may belong to a previous street."""
    await _collector(hass, "Kerkstraat").async_save_auth_data(
        {"postcode_id": "zip", "street_id": "id-kerkstraat"})

    assert await _collector(hass, "Stationsstraat").update() is True
    assert api[-1] == ("collections", "id-stationsstraat")
    api.clear()

    assert await _collector(hass, "Stationsstraat").update() is True
    assert api == [("collections", "id-stationsstraat")]
