"""Afvalwijzer empty responses must not discard the last usable calendar (#784)."""
from datetime import datetime
from unittest.mock import Mock, patch

import pytest
import requests

from custom_components.afvalbeheer.collectors.individual.afvalwijzer import AfvalwijzerCollector
from custom_components.afvalbeheer.const import WASTE_TYPE_GREEN
from custom_components.afvalbeheer.models import WasteCollection


@pytest.mark.parametrize('payload', [
    {}, {'ophaaldagen': {'data': []}},
    {'ophaaldagen': {'data': []}, 'ophaaldagenNext': {'data': []}},
    {'ophaaldagen': None}, {'ophaaldagen': {'data': {}}},
    {'ophaaldagen': {'data': [{'date': '', 'type': 'gft'}]}},
])
async def test_empty_or_invalid_response_preserves_calendar(hass, payload):
    collector = AfvalwijzerCollector(hass, 'mijnafvalwijzer', '1234AB', '1', '', {})
    existing = WasteCollection.create(datetime(2099, 1, 1), WASTE_TYPE_GREEN, 'gft')
    collector.collections.add(existing)
    repository = collector.collections
    response = Mock(status_code=200, content=b'{}', json=Mock(return_value=payload))
    with patch('requests.get', return_value=response):
        assert await collector.update() is False
    assert collector.collections is repository
    assert list(collector.collections) == [existing]
    assert collector.last_update_success is False


async def test_next_year_response_and_recovery(hass, caplog):
    collector = AfvalwijzerCollector(hass, 'mijnafvalwijzer', '1234AB', '1', '', {})
    response = Mock(status_code=200, content=b'{}', json=Mock(return_value={
        'ophaaldagen': {'data': []},
        'ophaaldagenNext': {'data': [{'date': '2099-01-02', 'type': 'gft'}]},
    }))
    with patch('requests.get', return_value=response), caplog.at_level('DEBUG'):
        assert await collector.update() is True
        repository = collector.collections
        timestamp = collector.last_successful_update
        response.json.return_value = {'ophaaldagen': {'data': []}}
        assert await collector.update() is False
        assert collector.collections is repository
        assert collector.last_successful_update == timestamp
        response.json.return_value = {'ophaaldagen': {'data': [{'date': '2099-01-03', 'type': 'gft'}]}}
        assert await collector.update() is True
    assert next(iter(collector.collections)).date == datetime(2099, 1, 3)
    assert 'ophaaldagenNext: 1 entries' in caplog.text
    assert '1234AB' not in caplog.text


async def test_http_failure_is_not_parsed(hass):
    collector = AfvalwijzerCollector(hass, 'mijnafvalwijzer', '1234AB', '1', '', {})
    response = Mock(status_code=503, content=b'unavailable')
    response.raise_for_status.side_effect = requests.exceptions.HTTPError('unavailable')
    with patch('requests.get', return_value=response):
        assert await collector.update() is False
    response.json.assert_not_called()
