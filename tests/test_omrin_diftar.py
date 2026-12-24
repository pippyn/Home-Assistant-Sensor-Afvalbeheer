"""Tests for reading the Omrin diftar response."""
from datetime import datetime

import pytest

from custom_components.afvalbeheer.collectors.individual.omrin import OmrinCollector

YEAR = datetime.now().year


def _response(date_format):
    days = [{"date": date_format(day), "status": "COMPLETED", "weight": None} for day in range(1, 9)]
    days += [{"date": date_format(day), "status": "MISSED", "weight": None} for day in range(10, 20)]
    days += [{"date": f"{YEAR + 1}-02-{day:02d}", "status": "SCHEDULED", "weight": None} for day in range(1, 10)]
    year = {"yearNumber": YEAR, "months": [{"monthNumber": 3, "weeks": [{"weekNumber": 10, "days": days}]}]}
    return {"totalCount": 8, "fractions": [{"type": "RESTAFVAL", "count": 8, "years": [year]}]}


@pytest.mark.parametrize("date_format", [
    lambda day: f"{YEAR}-03-{day:02d}",
    lambda day: f"{YEAR}-03-{day:02d}T00:00:00",
    lambda day: f"{YEAR}-03-{day:02d}T00:00:00Z",
    lambda day: f"{YEAR}-03-{day:02d}T00:00:00+01:00",
], ids=["date", "datetime", "utc", "offset"])
async def test_completed_days_are_counted_whatever_the_date_format(hass, date_format):
    collector = OmrinCollector(hass, "omrin", "1234AB", "1", "", {}, "user@example.com", "secret")

    collector._OmrinCollector__parse_diftar_data(_response(date_format))

    info = collector.diftar_data["Restafval"]
    assert info["current_year_count"] == 8
    assert info["last_emptied"] == datetime(YEAR, 3, 8)


async def test_unreadable_dates_are_logged_once_per_fraction(hass, caplog):
    collector = OmrinCollector(hass, "omrin", "1234AB", "1", "", {}, "user@example.com", "secret")

    collector._OmrinCollector__parse_diftar_data(_response(lambda day: f"day {day}"))

    assert collector.diftar_data["Restafval"]["current_year_count"] == 0
    assert caplog.text.count("Failed to parse 8 diftar dates") == 1
