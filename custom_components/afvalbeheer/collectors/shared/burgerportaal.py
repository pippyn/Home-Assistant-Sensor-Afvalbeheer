"""
Burgerportaal collector for waste data from Burgerportaal-based APIs.
Used by 10+ municipalities with common API structure.
"""
import logging
from datetime import datetime
import requests
import re

from ..base import WasteCollector
from ...models import WasteCollection, WasteCollectionRepository
from ...const import (
    WASTE_TYPE_GREEN, WASTE_TYPE_PAPER, WASTE_TYPE_PMD_GREY, WASTE_TYPE_GREY,
    WASTE_TYPE_PACKAGES, BURGERPORTAAL_COLLECTOR_IDS, BURGERPORTAAL_USER_AGENT, DEFAULT_REQUEST_TIMEOUT
)

_LOGGER = logging.getLogger(__name__)

_POSTCODE_RE = re.compile(r'^\s*(\d{4})\s*([A-Za-z]{2})\s*$')

def _normalize_postcode(s: str) -> str:
    """
    Normalize NL postcode to '1234AA' (no space, letters uppercased).
    """
    m = _POSTCODE_RE.fullmatch(s)
    if not m:
        cleaned = re.sub(r'[^0-9A-Za-z]+', '', s or '')
        m = re.fullmatch(r'(\d{4})([A-Za-z]{2})', cleaned)
    if not m:
        raise ValueError(f"Not a valid NL postcode: {s!r}")
    return m.group(1) + m.group(2).upper()


class BurgerportaalCollector(WasteCollector):
    """
    Collector for Burgerportaal waste data.
    """
    WASTE_TYPE_MAPPING = {
        'gft': WASTE_TYPE_GREEN,
        'gft+e': WASTE_TYPE_GREEN,
        'gfte': WASTE_TYPE_GREEN,
        'opk': WASTE_TYPE_PAPER,
        'pmdrest': WASTE_TYPE_PMD_GREY,
        'rest': WASTE_TYPE_GREY,
        'pmd': WASTE_TYPE_PACKAGES,
        'pbd': WASTE_TYPE_PACKAGES,
        'papier': WASTE_TYPE_PAPER
    }

    def __init__(self, hass, waste_collector, postcode, street_number, suffix, custom_mapping):
        super().__init__(hass, waste_collector, postcode, street_number, suffix, custom_mapping)
        self.postcode = _normalize_postcode(self.postcode)
        self.company_code = BURGERPORTAAL_COLLECTOR_IDS[self.waste_collector]
        self.apikey = 'AIzaSyA6NkRqJypTfP-cjWzrZNFJzPUbBaGjOdk'
        self.refresh_token = ''
        self.id_token = ''
        self.address_id = ''
        self._auth_loaded = False
        self._auth_changed = False

    def __fetch_refresh_token(self):
        _LOGGER.debug("Fetching refresh token from Burgerportaal")
        response = requests.post(
            "https://www.googleapis.com/identitytoolkit/v3/relyingparty/signupNewUser?key={}".format(self.apikey),
            headers={'User-Agent': BURGERPORTAAL_USER_AGENT}, timeout=DEFAULT_REQUEST_TIMEOUT)
        response.raise_for_status()
        response = response.json()
        if not response or not response.get('refreshToken') or not response.get('idToken'):
            _LOGGER.error('Unable to fetch refresh token!')
            return
        self.refresh_token = response['refreshToken']
        self.id_token = response['idToken']
        self._auth_changed = True

    def __fetch_id_token(self):
        _LOGGER.debug("Fetching ID token from Burgerportaal")
        headers = {
            'Content-Type': 'application/x-www-form-urlencoded',
            'User-Agent': BURGERPORTAAL_USER_AGENT,
        }

        data = {
            'grant_type' : 'refresh_token',
            'refresh_token' : self.refresh_token
        }

        response = requests.post(
            "https://securetoken.googleapis.com/v1/token?key={}".format(self.apikey),
            headers=headers, data=data, timeout=DEFAULT_REQUEST_TIMEOUT)
        if response.status_code == 400:
            _LOGGER.warning('Stored refresh token was rejected, obtaining new credentials')
            self.__fetch_refresh_token()
            return
        response.raise_for_status()
        response = response.json()
        if not response or 'id_token' not in response:
            _LOGGER.warning('Stored refresh token was rejected, obtaining new credentials')
            self.__fetch_refresh_token()
            return
        self.id_token = response['id_token']
        self._auth_changed = True

    def __fetch_address_id(self):
        _LOGGER.debug("Fetching address ID from Burgerportaal")
        headers = {
            'authorization': self.id_token,
            'User-Agent': BURGERPORTAAL_USER_AGENT,
        }

        response = requests.get(
            "https://europe-west3-burgerportaal-production.cloudfunctions.net/exposed/organisations/{}/address?zipcode={}&housenumber={}".format(
                self.company_code, self.postcode, self.street_number
            ),
            headers=headers, timeout=DEFAULT_REQUEST_TIMEOUT
        )
        response.raise_for_status()
        if response.status_code == 204 or not response.text:
            _LOGGER.error('Unable to fetch address!')
            return

        addresses = response.json()
        if not addresses:
            _LOGGER.error('Unable to fetch address!')
            return

        suffix = self.suffix.strip().upper()
        matches = [address for address in addresses if (address.get('addition') or '').strip().upper() == suffix]
        if len(matches) != 1:
            _LOGGER.error('Unable to uniquely match address with the configured house-number suffix')
            return
        self.address_id = matches[0]['addressId']
        self._auth_changed = True

    async def __load_auth_data(self):
        """Load persisted Burgerportaal auth and address data once."""
        if self._auth_loaded:
            return

        data = await self.async_load_auth_data()
        self._auth_loaded = True

        if not data:
            return

        self.refresh_token = data.get('refresh_token') or ''
        self.id_token = data.get('id_token') or ''
        # Older cached IDs may have been selected using the unsafe fallback.
        if data.get('address_suffix') == self.suffix.strip().upper():
            self.address_id = data.get('address_id') or ''

    async def __save_auth_data(self):
        """Persist Burgerportaal auth and address data when it changes."""
        if not self._auth_changed:
            return

        await self.async_save_auth_data({
            'refresh_token': self.refresh_token,
            'id_token': self.id_token,
            'address_id': self.address_id,
            'address_suffix': self.suffix.strip().upper(),
        })
        self._auth_changed = False

    def __get_data(self):
        _LOGGER.debug("Fetching data from Burgerportaal")
        headers = {
            'authorization': self.id_token,
            'User-Agent': BURGERPORTAAL_USER_AGENT,
        }

        response = requests.get("https://europe-west3-burgerportaal-production.cloudfunctions.net/exposed/organisations/{}/address/{}/calendar".format(
            self.company_code, self.address_id), headers=headers, timeout=DEFAULT_REQUEST_TIMEOUT)
        response.raise_for_status()
        if response.status_code == 204 or not response.text:
            return []
        return response.json()

    async def _async_update(self) -> bool:
        _LOGGER.debug("Updating Waste collection dates using Burgerportaal API")

        try:
            await self.__load_auth_data()

            if not self.refresh_token:
                await self.hass.async_add_executor_job(self.__fetch_refresh_token)
                await self.__save_auth_data()
            else:
                await self.hass.async_add_executor_job(self.__fetch_id_token)
                await self.__save_auth_data()

            if not self.id_token or not self.refresh_token:
                return False

            if not self.address_id:
                await self.hass.async_add_executor_job(self.__fetch_address_id)
                await self.__save_auth_data()

            if not self.address_id:
                return False

            response = await self.hass.async_add_executor_job(self.__get_data)

            if not isinstance(response, list):
                _LOGGER.error('No Waste data found!')
                return False

            collections = WasteCollectionRepository()
            
            for item in response:
                if not item['collectionDate']:
                    continue

                waste_type = self.map_waste_type(item['fraction'].lower())
                if not waste_type:
                    continue

                collection = WasteCollection.create(
                    date=datetime.strptime(item['collectionDate'].split("T")[0], '%Y-%m-%d'),
                    waste_type=waste_type,
                    waste_type_slug=item['fraction'].lower()
                )
                if collection not in collections:
                    collections.add(collection)

            self.collections = collections
            return True

        except requests.exceptions.RequestException as exc:
            _LOGGER.error('Error occurred while fetching data: %r', exc)
            return False
