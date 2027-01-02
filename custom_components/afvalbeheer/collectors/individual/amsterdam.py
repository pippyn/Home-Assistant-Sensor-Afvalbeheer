"""
Amsterdam collector for waste data from Amsterdam API.
"""
import logging
import re
from datetime import datetime, timedelta
import requests

from ..base import WasteCollector
from ...models import WasteCollection, WasteCollectionRepository
from ...const import (
    WASTE_TYPE_BULKLITTER, WASTE_TYPE_GREEN, WASTE_TYPE_GREY, 
    WASTE_TYPE_PAPER, WASTE_TYPE_TEXTILE, WASTE_TYPE_GLASS, 
    WASTE_TYPE_PMD_GREY, DEFAULT_REQUEST_TIMEOUT
)

_LOGGER = logging.getLogger(__name__)


class AmsterdamCollector(WasteCollector):
    """
    Collector for Amsterdam waste data.
    """
    WASTE_TYPE_MAPPING = {
        'ga': WASTE_TYPE_BULKLITTER,
        'glas': WASTE_TYPE_GLASS,
        'gft': WASTE_TYPE_GREEN,
        'rest': WASTE_TYPE_GREY,
        'papier': WASTE_TYPE_PAPER,
        'textiel': WASTE_TYPE_TEXTILE,
        'plastic': WASTE_TYPE_PMD_GREY,
    }
    
    WEEKDAY_MAP = {
        'maandag': 1,
        'dinsdag': 2,
        'woensdag': 3,
        'donderdag': 4,
        'vrijdag': 5,
        'zaterdag': 6,
        'zondag': 7
    }

    def date_in_future(self, dates_list, current_date):
        """Filter dates that are today or in the future."""
        return [date for date in dates_list if date.date() >= current_date.date()]

    def generate_dates_for_year(self, day_delta, week_interval, current_date, even_weeks = False):
        """Generate a year of dates, weekly or only in even/odd ISO weeks.

        Every week is checked, because a 53-week year has two odd weeks in a row
        (week 53 and week 1), so even/odd weeks do not always alternate.
        """
        dates = []
        for week_offset in range(53):
            date = current_date + timedelta(days=day_delta, weeks=week_offset)
            if week_interval > 1 and (date.isocalendar()[1] % 2 == 0) != even_weeks:
                continue
            dates.append(date)
        return dates
    
    def check_response_for_suffix(self, params):
        """Check if API response is valid for given parameters."""
        filtered_params = {k: v for k, v in params.items() if v}
        query_string = '&'.join(f'{k}={v}' for k, v in filtered_params.items())
        get_url = f'{self.waste_collector_url}/?{query_string}'
        test_response = requests.get(get_url, timeout=DEFAULT_REQUEST_TIMEOUT)
        is_valid = len(test_response.text) > 220
        return is_valid, test_response

    def __init__(self, hass, waste_collector, postcode, street_number, suffix, custom_mapping):
        super().__init__(hass, waste_collector, postcode, street_number, suffix, custom_mapping)
        self.waste_collector_url = "https://api.data.amsterdam.nl/v1/afvalwijzer/afvalwijzer"

    def __get_data(self):
        """Fetch waste collection data from API."""
        # Define suffix parameter variations to try
        suffix_params = []
        if self.suffix:
            suffix_params = [
                {'huisletter': self.suffix.lower()},
                {'huisnummertoevoeging': self.suffix.lower()},
                {'huisletter': self.suffix.upper()},
                {'huisnummertoevoeging': self.suffix.upper()}
            ]
        
        # Base parameters
        base_params = {
            'postcode': self.postcode,
            'huisnummer': self.street_number
        }
        
        # Try each suffix combination
        for suffix_param in suffix_params:
            params = {**base_params, **suffix_param}
            test_result, test_response = self.check_response_for_suffix(params)
            if test_result:
                return test_response
        
        # No suffix or all suffix attempts failed - use base parameters
        filtered_params = {k: v for k, v in base_params.items() if v}
        query_string = '&'.join(f'{k}={v}' for k, v in filtered_params.items())
        get_url = f'{self.waste_collector_url}/?{query_string}'
        return requests.get(get_url, timeout=DEFAULT_REQUEST_TIMEOUT)

    def _parse_date(self, date_str, today):
        """Parse date string with multiple format attempts."""
        date_formats = ['%d-%m-%y', '%d-%m-%Y', '%d-%m']
        
        for fmt in date_formats:
            try:
                if fmt == '%d-%m':
                    # Include the target year during parsing, including leap-day validation.
                    parsed_date = datetime.strptime(f'{date_str}-{today.year}', '%d-%m-%Y')
                else:
                    parsed_date = datetime.strptime(date_str, fmt)
                return parsed_date
            except ValueError:
                continue
        
        _LOGGER.error('Unable to process date: %s', date_str)
        return None

    def _generate_first_weekday_dates_for_year(self, week_day, today, occurrence=1):
        """Generate dates for the first (or nth) matching weekday of each month."""
        dates = []
        for month_offset in range(0, 13):
            year = today.year + ((today.month - 1 + month_offset) // 12)
            month = ((today.month - 1 + month_offset) % 12) + 1
            first_of_month = datetime(year, month, 1)
            day_delta = (week_day - first_of_month.isocalendar()[2]) % 7
            date = first_of_month + timedelta(days=day_delta, weeks=occurrence - 1)
            if date.month == month:
                dates.append(date)
        # Keep today's pickup visible for the entire collection day.
        return [date for date in dates if date.date() >= today.date()]

    def _get_monthly_occurrence(self, frequency):
        """Return 2 for '2e van de maand' (second weekday of the month), or None."""
        match = re.search(r'([1-5])evandemaand', frequency.lower().replace(' ', ''))
        return int(match.group(1)) if match else None

    def _calculate_day_delta(self, week_day, today):
        """Return the number of days until the next occurrence of a weekday."""
        return (week_day - today.isoweekday()) % 7

    def _is_item_valid(self, item):
        """Validate waste collection item has required fields."""
        if not item['afvalwijzerAfvalkalenderFrequentie'] and not item['afvalwijzerWaar']:
            return False
        if not item['afvalwijzerAfvalkalenderFrequentie'] and 'stoep' not in item['afvalwijzerWaar']:
            return False
        if not item['afvalwijzerFractieCode'] or not item['afvalwijzerOphaaldagen']:
            return False
        return True

    def _process_collection_dates(self, item, today):
        """Process and calculate collection dates for an item."""
        collection_days = item['afvalwijzerOphaaldagen'].replace(' ', '').split(',')
        future_dates = []
        
        for day in collection_days:
            week_day = self.WEEKDAY_MAP.get(day)
            if not week_day:
                continue
                
            frequency = item['afvalwijzerAfvalkalenderFrequentie']
            
            if not frequency:
                # Weekly collection
                day_delta = self._calculate_day_delta(week_day, today)
                future_dates.extend(self.generate_dates_for_year(day_delta, 1, today, False))
            elif occurrence := self._get_monthly_occurrence(frequency):
                future_dates.extend(self._generate_first_weekday_dates_for_year(week_day, today, occurrence))
            elif parity := re.search(r'\b(on)?even\b', frequency.lower()):
                # Bi-weekly collection (odd/even weeks)
                day_delta = self._calculate_day_delta(week_day, today)
                is_even = not parity.group(1)
                future_dates.extend(self.generate_dates_for_year(day_delta, 2, today, is_even))
            else:
                # Specific dates provided, for 'om de 4 weken' in the remark
                remark = item.get('afvalwijzerAfvalkalenderOpmerking') or ''
                date_strings = re.findall(r'\d+-\d+(?:-\d+)?', frequency) or re.findall(r'\d+-\d+(?:-\d+)?', remark)
                if not date_strings:
                    _LOGGER.warning('No collection dates found for frequency: %s', frequency)
                dates = []
                for date_str in date_strings:
                    parsed_date = self._parse_date(date_str, today)
                    if parsed_date:
                        dates.append(parsed_date)
                future_dates.extend(self.date_in_future(dates, today))
        
        return future_dates

    async def _async_update(self) -> bool:
        """Update waste collection dates using Rest API."""
        _LOGGER.debug('Updating Waste collection dates using Rest API')

        try:
            r = await self.hass.async_add_executor_job(self.__get_data)
            response = r.json()

            items = response['_embedded']['afvalwijzer']
            if not isinstance(items, list):
                return False

            collections = WasteCollectionRepository()
            today = datetime.now()

            for item in items:
                if not self._is_item_valid(item):
                    continue

                waste_type = self.map_waste_type(item['afvalwijzerFractieCode'].lower())
                if not waste_type:
                    continue
                
                future_dates = self._process_collection_dates(item, today)
                    
                for date in future_dates:
                    collection = WasteCollection.create(
                        date=date.replace(hour=0, minute=0, second=0, microsecond=0),
                        waste_type=waste_type,
                        waste_type_slug=item['afvalwijzerFractieCode'].lower()
                    )
                    if collection not in collections:
                        collections.add(collection)

            self.collections = collections
            return True

        except requests.exceptions.RequestException as exc:
            _LOGGER.error('Error occurred while fetching data: %r', exc)
            return False
