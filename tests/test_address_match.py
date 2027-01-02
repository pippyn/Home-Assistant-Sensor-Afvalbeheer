"""Reject uncertain address matches, including legacy cached streets (#782)."""
from unittest.mock import AsyncMock, Mock, patch

import pytest
import requests

from custom_components.afvalbeheer.collectors.base import find_by_name
from custom_components.afvalbeheer.collectors.individual.recycle_app import RecycleApp
from custom_components.afvalbeheer.collectors.individual.limburg_net import LimburgNetCollector


@pytest.mark.parametrize('wanted, names, expected, whole_words', [
    (' meir ', ['Leopold Vermeirenstraat', 'Meir', 'Meirbrug'], 'Meir', False),
    ('Meirb', ['Meirbrug', 'Meirbaan'], None, False),
    ('Meir', ['Meir', 'MEIR'], None, False),
    ('Kerkstr', ['Hoofdkerkstraat'], None, False),
    ('Bergstr', ['Bergstraat'], 'Bergstraat', False),
    ('Ham', ['Hamont-Achel'], None, True),
    ('Tessenderlo', ['Tessenderlo-Ham'], 'Tessenderlo-Ham', True),
    ('', ['Meir'], None, False),
])
def test_unique_name_matching(wanted, names, expected, whole_words):
    assert find_by_name(names, wanted, lambda item: [item], whole_words) == expected


@pytest.mark.parametrize('failure', ['ambiguous', 'http', 'network'])
async def test_unverified_cached_street_never_requests_calendar(hass, failure):
    collector = RecycleApp(hass, 'recycleapp', '2000', '1', '', {}, 'Meirb')
    collector.async_load_auth_data = AsyncMock(return_value={
        'postcode_id': 'zip', 'street_id': 'unsafe', 'street_name': 'Meirb',
    })
    collector.async_save_auth_data = AsyncMock()
    calls = []

    def get(url, **kwargs):
        calls.append(url)
        assert not url.endswith('collections')
        if failure == 'network':
            raise requests.exceptions.ConnectionError('unavailable')
        if url.endswith('zipcodes'):
            return Mock(status_code=200, json=Mock(return_value={'items': [{'id': 'zip'}]}))
        return Mock(status_code=500 if failure == 'http' else 200, json=Mock(return_value={
            'items': [{'id': 'one', 'name': 'Meirbrug'}, {'id': 'two', 'name': 'Meirbaan'}],
        }))

    with patch('requests.get', side_effect=get):
        assert await collector.update() is False
        assert await collector.update() is False
    assert collector.street_id == 'unsafe'
    assert collector._check_stored_street is True
    collector.async_save_auth_data.assert_not_awaited()


async def test_legacy_cached_street_is_corrected_and_saved(hass):
    collector = RecycleApp(hass, 'recycleapp', '2000', '1', '', {}, 'meir')
    collector.async_load_auth_data = AsyncMock(return_value={
        'postcode_id': 'zip', 'street_id': 'unsafe', 'street_name': 'meir',
    })
    collector.async_save_auth_data = AsyncMock()

    def get(url, **kwargs):
        if url.endswith('zipcodes'):
            data = {'items': [{'id': 'zip'}]}
        elif url.endswith('streets'):
            data = {'items': [{'id': 'wrong', 'name': 'Meirbrug'}, {'id': 'right', 'names': {'nl': 'Meir'}}]}
        else:
            assert kwargs['params']['streetId'] == 'right'
            data = {'items': [{'timestamp': '2099-01-02T00:00:00Z', 'fraction': {'name': {'nl': 'PMD'}}}]}
        return Mock(status_code=200, json=Mock(return_value=data))

    with patch('requests.get', side_effect=get):
        assert await collector.update() is True
    assert collector.async_save_auth_data.await_args.args[0]['street_checked'] is True


@pytest.mark.parametrize('city, cities, streets, success', [
    ('Ham', ['Hamont-Achel'], ['Kerkstraat'], False),
    ('hasselt', ['Hasselt'], ['Kerkhofstraat', 'Kerkplein'], False),
    ('hasselt', ['Hasselt'], ['Kerkstraat'], True),
])
async def test_limburg_only_requests_calendar_for_verified_address(hass, city, cities, streets, success):
    collector = LimburgNetCollector(hass, 'limburg.net', '3500', '1', '', {}, 'Kerk', city)
    calendars = []

    def get(url, **kwargs):
        if url.endswith('gemeenten/search'):
            data = [{'nisCode': name, 'naam': name} for name in cities]
        elif url.endswith('straten/search'):
            data = [{'nummer': name, 'naam': name} for name in streets]
        else:
            calendars.append(url)
            data = {'events': []}
        return Mock(status_code=200, json=Mock(return_value=data))

    with patch('requests.get', side_effect=get):
        assert await collector.update() is success
    assert bool(calendars) is success
