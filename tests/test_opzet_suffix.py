"""Tests for finding the right Opzet address for a house number suffix."""
from unittest.mock import Mock

import pytest

from custom_components.afvalbeheer.collectors.shared.opzet import OpzetCollector


def _address(letter, addition):
    return {"bagId": f"{letter}|{addition}", "huisletter": letter, "huisnummerToevoeging": addition}


ADDRESSES = [_address(*parts) for parts in (
    ("", ""), ("A", "1"), ("A", "12"), ("A", ""), ("B", ""), ("", "2"), ("", "1-3"), ("", "bis"),
)]


async def _update(hass, suffix, addresses):
    collector = OpzetCollector(hass, "hvc", "1234AB", "1", suffix, {})
    requested = []

    def get(url, **kwargs):
        path = url.split("/rest/adressen/")[1]
        requested.append(path)
        if path == "1234AB-1":
            payload = addresses
        elif path.endswith("/afvalstromen"):
            # The API answers with an empty object for an unknown address.
            payload = {} if path.startswith("None/") else [
                {"id": 1, "menu_title": "gft", "ophaaldatum": "2099-01-02"}]
        else:
            payload = []
        return Mock(status_code=200, json=Mock(return_value=payload))

    collector._session = Mock(get=get)
    return await collector.update(), collector.bag_id, requested


@pytest.mark.parametrize("suffix, expected", [
    ("", "|"),
    ("A", "A|"),
    ("a", "A|"),
    ("B", "B|"),
    ("A12", "A|12"),
    ("a12", "A|12"),
    ("A-12", "A|12"),
    ("A 12", "A|12"),
    ("12", "A|12"),
    ("2", "|2"),
    ("1-3", "|1-3"),
    ("BIS", "|bis"),
])
async def test_suffix_selects_the_right_address(hass, suffix, expected):
    success, bag_id, _ = await _update(hass, suffix, ADDRESSES)
    assert (success, bag_id) == (True, expected)


async def test_letter_without_its_own_address_uses_the_first_with_that_letter(hass):
    addresses = [_address("", ""), _address("A", "1"), _address("A", "2")]
    assert (await _update(hass, "A", addresses))[:2] == (True, "A|1")


@pytest.mark.parametrize("suffix, addresses", [("Z", ADDRESSES), ("", [])])
async def test_unknown_address_is_reported_without_requesting_a_calendar(hass, caplog, suffix, addresses):
    assert await _update(hass, suffix, addresses) == (False, None, ["1234AB-1"])
    assert "Address not found" in caplog.text
