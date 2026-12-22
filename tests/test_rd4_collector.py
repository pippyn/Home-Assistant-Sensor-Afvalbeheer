"""Tests for RD4 responses without a calendar."""
from datetime import datetime
from unittest.mock import Mock, patch

import pytest

from custom_components.afvalbeheer.collectors.individual import rd4
from custom_components.afvalbeheer.collectors.individual.rd4 import RD4Collector
from custom_components.afvalbeheer.models import WasteCollection

UNKNOWN_ADDRESS = {
    "success": False, "code": 0, "data": [],
    "message": "We kunnen geen adres vinden voor de ingevulde gegevens.",
}
NO_CALENDAR = {
    "success": False, "code": 0, "data": [],
    "message": "Er is geen kalender gevonden voor dit jaartal.",
}


def _calendar(*dates):
    return {"success": True, "data": {"items": [[{"type": "gft", "date": date} for date in dates]]}}


@pytest.fixture
def collector(hass):
    """Create a collector that already holds a valid calendar."""
    collector = RD4Collector(hass, "rd4", "1234AB", "1", "", {})
    collector.collections.add(WasteCollection.create(datetime(2099, 1, 1), "GFT", "gft"))
    return collector


async def _update(collector, *payloads):
    responses = [Mock(json=Mock(return_value=payload)) for payload in payloads]
    with patch.object(rd4.requests, "get", side_effect=responses):
        success = await collector.update()
    return success, [item.date for item in collector.collections]


@pytest.mark.parametrize("payload", [UNKNOWN_ADDRESS, NO_CALENDAR])
async def test_no_calendar_for_either_year_keeps_previous_calendar(collector, payload):
    assert await _update(collector, payload, payload) == (False, [datetime(2099, 1, 1)])


async def test_unpublished_next_year_is_not_a_failure(collector):
    """Next year's calendar is missing for most of the year."""
    assert await _update(collector, _calendar("2098-02-03"), NO_CALENDAR) == (True, [datetime(2098, 2, 3)])


async def test_confirmed_empty_calendar_is_success(collector):
    assert await _update(collector, _calendar(), NO_CALENDAR) == (True, [])
