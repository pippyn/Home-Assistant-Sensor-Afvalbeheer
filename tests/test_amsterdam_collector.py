"""Tests for Amsterdam's calculated collection dates."""
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.afvalbeheer.collectors.individual import amsterdam
from custom_components.afvalbeheer.collectors.individual.amsterdam import AmsterdamCollector
from custom_components.afvalbeheer.const import DEFAULT_CONFIG, DOMAIN


@pytest.fixture
def collector(hass):
    """Create a collector without fetching address or collection data."""
    return AmsterdamCollector(hass, "amsterdam", "1234AB", "1", "", {})


@pytest.mark.filterwarnings('error::DeprecationWarning')
@pytest.mark.parametrize('value, year, expected', [
    ('23-1', 2027, datetime(2027, 1, 23)),
    ('29-2', 2028, datetime(2028, 2, 29)),
    ('29-2', 2027, None),
    ('31-4', 2027, None),
    ('23-1-27', 2027, datetime(2027, 1, 23)),
    ('23-1-2028', 2027, datetime(2028, 1, 23)),
])
def test_date_parsing_includes_year_without_warnings(collector, value, year, expected):
    assert collector._parse_date(value, datetime(year, 1, 1)) == expected


@pytest.mark.parametrize("hour", [0, 9, 23])
def test_monthly_collection_includes_today(collector, hour):
    """Keep today's first-Tuesday pickup, even after midnight."""
    item = {
        "afvalwijzerOphaaldagen": "dinsdag",
        "afvalwijzerAfvalkalenderFrequentie": "1evandemaand",
    }

    dates = collector._process_collection_dates(item, datetime(2026, 11, 3, hour))

    assert dates[0] == datetime(2026, 11, 3)
    assert dates[1] == datetime(2026, 12, 1)


def test_monthly_collection_excludes_yesterday(collector):
    """Drop the monthly pickup once its collection day has passed."""
    dates = collector._generate_first_weekday_dates_for_year(2, datetime(2026, 11, 4))

    assert dates[0] == datetime(2026, 12, 1)
    assert len(dates) == 12


@pytest.mark.parametrize("weekday", range(1, 8))
def test_monthly_collection_weekdays_and_year_rollover(collector, weekday):
    """Generate the first matching weekday across the December/January boundary."""
    dates = collector._generate_first_weekday_dates_for_year(weekday, datetime(2026, 12, 1))

    assert len(dates) == 13
    assert (dates[0].year, dates[0].month) == (2026, 12)
    assert (dates[1].year, dates[1].month) == (2027, 1)
    assert (dates[-1].year, dates[-1].month) == (2027, 12)
    assert all(date.isoweekday() == weekday and 1 <= date.day <= 7 for date in dates)


WEEKDAYS = ["maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag", "zondag"]


def _biweekly_dates(collector, frequency, weekday, today):
    item = {
        "afvalwijzerOphaaldagen": WEEKDAYS[weekday - 1],
        "afvalwijzerAfvalkalenderFrequentie": f"{frequency} weken",
    }
    return [date.date() for date in collector._process_collection_dates(item, today)]


@pytest.mark.parametrize("weekday", range(1, 8))
@pytest.mark.parametrize("frequency", ["even", "oneven"])
def test_biweekly_collection_matches_iso_weeks_every_day(collector, frequency, weekday):
    """Never skip or invent a pickup, including around the 53-week years 2026 and 2032."""
    parity = 0 if frequency == "even" else 1
    for start in (datetime(2026, 1, 1, 9), datetime(2032, 1, 1, 9)):
        for offset in range(500):
            today = start + timedelta(days=offset)
            days = [today.date() + timedelta(days=day) for day in range(300)]
            expected = [
                day for day in days
                if day.isoweekday() == weekday and day.isocalendar()[1] % 2 == parity
            ]

            dates = _biweekly_dates(collector, frequency, weekday, today)

            assert [date for date in dates if date <= days[-1]] == expected, today


@pytest.mark.parametrize("frequency, weekday, today, expected", [
    # Week 52 is followed by the odd weeks 53 and 1, so the next even week is week 2.
    ("even", 1, datetime(2026, 12, 22), datetime(2027, 1, 11)),
    # Monday of week 53 has passed; week 1 is also odd, so it is only a week away.
    ("oneven", 1, datetime(2026, 12, 29), datetime(2027, 1, 4)),
])
def test_biweekly_collection_after_missed_day_in_53_week_year(collector, frequency, weekday, today, expected):
    assert _biweekly_dates(collector, frequency, weekday, today)[0] == expected.date()


async def test_entry_loads_at_the_end_of_a_53_week_year(hass):
    """A date calculation must not stop the whole config entry from loading."""
    response = Mock()
    response.json.return_value = {"_embedded": {"afvalwijzer": [{
        "afvalwijzerFractieCode": "Rest",
        "afvalwijzerOphaaldagen": "maandag",
        "afvalwijzerAfvalkalenderFrequentie": "even weken",
        "afvalwijzerWaar": "stoep",
    }]}}
    entry = MockConfigEntry(domain=DOMAIN, version=3, minor_version=2, data={
        **DEFAULT_CONFIG, "id": "test", "wastecollector": "Amsterdam",
        "postcode": "1234AB", "streetnumber": "1", "resources": ["Restafval"],
    })
    entry.add_to_hass(hass)

    with (
        patch("custom_components.afvalbeheer._async_register_frontend"),
        patch.object(amsterdam.requests, "get", return_value=response),
        patch.object(amsterdam, "datetime", wraps=datetime) as mock_datetime,
    ):
        mock_datetime.now.return_value = datetime(2026, 12, 22, 9)
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    collections = hass.data[DOMAIN][entry.entry_id]["waste_data"].collections
    assert next(iter(collections)).date == datetime(2027, 1, 11)


# Texts below are copied from the Amsterdam API.
FOUR_WEEKLY_REMARK = (
    "Vrijdag, 23-1 / 20-2 / 20-3 / 17-4 / 15-5 / 12-6 / 10-7 / 7-8 / 4-9 / 2-10 / 30-10 / 27-11 / 25-12"
)
DATE_LIST = "23-1 / 20-2 / 20-3 / 17-4 / 15-5 / 12-6 / 10-7 / 7-8 / 4-9 / 2-10 / 30-10 / 27-11 "


def _dates(collector, days, frequency, today, remark=None):
    item = {
        "afvalwijzerOphaaldagen": days,
        "afvalwijzerAfvalkalenderFrequentie": frequency,
        "afvalwijzerAfvalkalenderOpmerking": remark,
    }
    return [date.date().isoformat() for date in collector._process_collection_dates(item, today)]


@pytest.mark.parametrize("frequency, expected", [
    ("even weken", ["2026-12-24", "2027-01-14", "2027-01-28"]),
    ("op de even weken.", ["2026-12-24", "2027-01-14", "2027-01-28"]),
    ("oneven weken", ["2026-12-31", "2027-01-07", "2027-01-21"]),
    ("oneven week", ["2026-12-31", "2027-01-07", "2027-01-21"]),
    ("1e van de maand", ["2027-01-07", "2027-02-04", "2027-03-04"]),
    ("2e van de maand", ["2027-01-14", "2027-02-11", "2027-03-11"]),
    ("3e van de maand", ["2027-01-21", "2027-02-18", "2027-03-18"]),
])
def test_frequency_wordings(collector, frequency, expected):
    assert _dates(collector, "donderdag", frequency, datetime(2026, 12, 22, 9))[:3] == expected


def test_monthly_collection_skips_months_without_a_fifth_weekday(collector):
    dates = _dates(collector, "donderdag", "5e van de maand", datetime(2026, 12, 22, 9))
    assert dates[:3] == ["2026-12-31", "2027-04-29", "2027-07-29"]


def test_four_weekly_collection_uses_the_dates_in_the_remark(collector):
    today = datetime(2026, 11, 1, 9)
    assert _dates(collector, "vrijdag", "om de 4 weken", today, FOUR_WEEKLY_REMARK) == ["2026-11-27", "2026-12-25"]


def test_four_weekly_collection_without_dates_is_not_guessed(collector):
    assert _dates(collector, "vrijdag", "om de 4 weken", datetime(2026, 11, 1, 9)) == []


@pytest.mark.parametrize("hour", [0, 9, 23])
def test_listed_date_stays_visible_on_the_day_itself(collector, hour):
    assert _dates(collector, "vrijdag", DATE_LIST, datetime(2026, 10, 30, hour)) == ["2026-10-30", "2026-11-27"]


def test_listed_date_is_dropped_the_next_day(collector):
    assert _dates(collector, "vrijdag", DATE_LIST, datetime(2026, 10, 31, 0)) == ["2026-11-27"]


def test_listed_dates_do_not_log_errors(collector, caplog):
    _dates(collector, "vrijdag", DATE_LIST, datetime(2026, 10, 30, 9))
    assert not [record for record in caplog.records if record.levelname in ("ERROR", "WARNING")]
