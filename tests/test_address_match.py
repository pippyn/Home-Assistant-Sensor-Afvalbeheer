"""Collectors must not silently use the calendar of another street or city."""
from unittest.mock import AsyncMock, Mock, patch

import pytest
import requests

from custom_components.afvalbeheer.collectors.individual import limburg_net, recycle_app

# Search results as returned by the live APIs, in the same order.
ANTWERP = ["Leopold Vermeirenstraat", "Meir", "Meirbrug"]
CITIES = {"Ham": ["Hamont-Achel"], "Tessenderlo": ["Tessenderlo-Ham"], "hasselt": ["Hasselt"]}


def _response(payload, status_code=200):
    return Mock(status_code=status_code, json=Mock(return_value=payload))


async def _recycle_app(hass, street, found, stored=None, street_status=200):
    """Update and return the collector, the street IDs used and the saved data."""
    used = []

    def get(url, params, **kwargs):
        if url.endswith("zipcodes"):
            return _response({"items": [{"id": zipcode} for zipcode in found]})
        if url.endswith("streets"):
            return _response({"items": [
                {"id": f"id {name}", "name": name, "names": {"nl": name, "fr": f"Rue {name}"}}
                for name in found[params["zipcodes"]]
            ]}, street_status)
        used.append((params["zipcodeId"], params["streetId"]))
        return _response({"items": [{"timestamp": "2099-01-02T00:00:00Z", "fraction": {"name": {"nl": "PMD"}}}]})

    collector = recycle_app.RecycleApp(hass, "recycleapp", "2000", "1", "", {}, street)
    collector.async_load_auth_data = AsyncMock(return_value=stored)
    collector.async_save_auth_data = AsyncMock()
    with patch.object(recycle_app.requests, "get", side_effect=get):
        success = await collector.update()
    return success, used, collector.async_save_auth_data


@pytest.mark.parametrize("street, found, expected", [
    ("Meir", ANTWERP, "id Meir"),
    ("meir", ANTWERP, "id Meir"),
    (" MEIR ", ANTWERP, "id Meir"),
    ("rue meir", ANTWERP, "id Meir"),
    ("Dansaertstr", ["Antoine Dansaertstraat"], "id Antoine Dansaertstraat"),
])
async def test_recycle_app_uses_the_configured_street(hass, street, found, expected):
    success, used, _ = await _recycle_app(hass, street, {"zip": found})
    assert (success, used) == (True, [("zip", expected)])


@pytest.mark.parametrize("street, found", [
    ("Nieuwstraat", ["Sint-Jacobsnieuwstraat", "Sint-Pietersnieuwstraat"]),
    ("Kerkstr", ["Hoofdkerkstraat"]),
    ("Meirb", ["Meirbrug", "Meirbaan"]),
])
async def test_recycle_app_does_not_guess_a_street(hass, street, found):
    assert (await _recycle_app(hass, street, {"zip": found}))[:2] == (False, [])


async def test_recycle_app_prefers_the_exact_street_in_another_city(hass):
    _, used, _ = await _recycle_app(hass, "Meir", {"first": ["Meirbrug"], "second": ["Meir"]})
    assert used == [("second", "id Meir")]


async def test_recycle_app_corrects_a_stored_street_once(hass):
    stored = {"postcode_id": "zip", "street_id": "id Leopold Vermeirenstraat", "street_name": "meir"}
    _, used, save = await _recycle_app(hass, "meir", {"zip": ANTWERP}, stored)
    assert used == [("zip", "id Meir")]

    saved = save.await_args.args[0]
    # Nothing is looked up again: an unusable search result has no effect.
    _, used, save = await _recycle_app(hass, "meir", {"zip": []}, saved)
    assert used == [("zip", "id Meir")]
    save.assert_not_awaited()


@pytest.mark.parametrize("found, status", [(["Meirbrug", "Meirbaan"], 200), (ANTWERP, 500)])
async def test_recycle_app_keeps_a_stored_street_that_cannot_be_checked(hass, found, status):
    stored = {"postcode_id": "zip", "street_id": "stored", "street_name": "Meirb"}
    success, used, save = await _recycle_app(hass, "Meirb", {"zip": found}, stored, status)
    assert (success, used) == (True, [("zip", "stored")])
    save.assert_not_awaited()


async def _limburg(hass, city, street, streets):
    used = []

    def get(url, params, **kwargs):
        if url.endswith("gemeenten/search"):
            return _response([{"nisCode": name, "naam": name} for name in CITIES[city]])
        if url.endswith("straten/search"):
            return _response([{"nummer": f"id {name}", "naam": name} for name in streets])
        used.append((url.split("/")[-2], params["straatNummer"]))
        return _response({"events": []})

    collector = limburg_net.LimburgNetCollector(hass, "limburg.net", "3500", "1", "", {}, street, city)
    with patch.object(limburg_net.requests, "get", side_effect=get):
        success = await collector.update()
    return success, set(used)


@pytest.mark.parametrize("city, street, streets, expected", [
    ("hasselt", "kerkstraat", ["Kerkstraat"], ("Hasselt", "id Kerkstraat")),
    ("Tessenderlo", "Dorp", ["Dorperheide", "Dorp"], ("Tessenderlo-Ham", "id Dorp")),
    ("hasselt", "Bergstr", ["Bergstraat"], ("Hasselt", "id Bergstraat")),
])
async def test_limburg_uses_the_configured_address(hass, city, street, streets, expected):
    assert await _limburg(hass, city, street, streets) == (True, {expected})


@pytest.mark.parametrize("city, street, streets", [
    ("Ham", "Kerkstraat", ["Kerkstraat"]),
    ("hasselt", "Kerk", ["Kerkhofstraat", "Kerkplein", "Kerkstraat"]),
])
async def test_limburg_does_not_guess_an_address(hass, city, street, streets):
    assert await _limburg(hass, city, street, streets) == (False, set())


async def test_recycle_app_restores_the_stored_street_after_a_connection_error(hass):
    collector = recycle_app.RecycleApp(hass, "recycleapp", "2000", "1", "", {}, "meir")
    collector.async_load_auth_data = AsyncMock(
        return_value={"postcode_id": "zip", "street_id": "stored", "street_name": "meir"})
    with patch.object(recycle_app.requests, "get", side_effect=requests.exceptions.ConnectionError):
        assert await collector.update() is False
    assert (collector.postcode_id, collector.street_id) == ("zip", "stored")
