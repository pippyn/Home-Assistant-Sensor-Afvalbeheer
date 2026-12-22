"""Tests for which Omrin login the collector uses."""
from unittest.mock import Mock, patch

import pytest
from homeassistant.data_entry_flow import FlowResultType

from custom_components.afvalbeheer.collectors.individual.omrin import OmrinCollector
from custom_components.afvalbeheer.const import DOMAIN

ANONYMOUS, ACCOUNT = "anonymous-token", "account-token"
CREDENTIALS = {"email": "user@example.com", "password": "secret"}


@pytest.fixture
def api():
    """Answer like the Omrin API, which has no diftar data for an anonymous login."""
    requested = []

    def post(session, url, json=None, headers=None, **kwargs):
        if url.endswith("/api/auth/login"):
            token = ACCOUNT if json["Email"] else ANONYMOUS
            requested.append(("login", token))
            data = {"success": True, "data": {"accessToken": token, "refreshToken": "refresh"}}
        else:
            token = headers["Authorization"].removeprefix("Bearer ")
            if "fetchCalendar" in json["query"]:
                requested.append(("calendar", token))
                data = {"data": {"fetchCalendar": [{"date": "2099-01-02T00:00:00", "type": "GFT"}]}}
            else:
                requested.append(("diftar", token))
                data = {"data": {"diftarData": {"fractions": []} if token == ACCOUNT else None}}
        return Mock(status_code=200, json=Mock(return_value=data))

    with (
        patch("custom_components.afvalbeheer._async_register_frontend"),
        patch("requests.Session.post", autospec=True, side_effect=post),
    ):
        yield requested


def _collector(hass, **credentials):
    return OmrinCollector(hass, "omrin", "1234AB", "1", "", {}, **credentials)


async def test_credentials_entered_during_setup_are_used(hass, api):
    """The setup form looks up the waste types with an anonymous login first."""
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": "user"})
    for user_input in (
        {"wastecollector": "Omrin"},
        {"postcode": "1234AB", "streetnumber": "1"},
        CREDENTIALS,
        {"use_custom_mapping": False},
    ):
        result = await flow.async_configure(result["flow_id"], user_input)
    assert result["step_id"] == "resources"
    api.clear()

    result = await flow.async_configure(result["flow_id"], {"resources": ["GFT"]})
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    # Submitting the form repeats its anonymous lookup before the entry is set up.
    assert ("login", ACCOUNT) in api
    assert api[api.index(("login", ACCOUNT)):] == [
        ("login", ACCOUNT), ("calendar", ACCOUNT), ("diftar", ACCOUNT)]


async def test_credentials_added_later_are_used(hass, api):
    assert await _collector(hass).update() is True
    api.clear()

    assert await _collector(hass, **CREDENTIALS).update() is True

    assert api == [("login", ACCOUNT), ("calendar", ACCOUNT), ("diftar", ACCOUNT)]


@pytest.mark.parametrize("credentials", [{}, CREDENTIALS])
async def test_unchanged_login_reuses_the_stored_token(hass, api, credentials):
    assert await _collector(hass, **credentials).update() is True
    api.clear()

    assert await _collector(hass, **credentials).update() is True

    assert "login" not in [request for request, _ in api]


async def test_token_stored_by_an_older_version_is_replaced(hass, api):
    """Existing installations with credentials may have stored an anonymous token."""
    await _collector(hass).async_save_auth_data(
        {"device_id": "device", "token": ANONYMOUS, "refresh_token": "refresh", "token_expires_at": None})

    collector = _collector(hass, **CREDENTIALS)
    assert await collector.update() is True

    assert api[0] == ("login", ACCOUNT)
    assert collector.device_id == "device"


async def test_removed_credentials_are_no_longer_used(hass, api):
    assert await _collector(hass, **CREDENTIALS).update() is True
    api.clear()

    assert await _collector(hass).update() is True

    assert api == [("login", ANONYMOUS), ("calendar", ANONYMOUS)]
