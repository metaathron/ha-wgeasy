"""Tests of replacing credentials that stopped working."""

from __future__ import annotations

import json
from unittest.mock import patch

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import CONF_PASSWORD, CONF_TOKEN, CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.wg_easy.api import WGEasyApiError, WGEasyAuthError
from custom_components.wg_easy.config_flow import WGEasyConfigFlow
from custom_components.wg_easy.const import (
    API_VERSION_V14,
    API_VERSION_V15,
    CONF_API_VERSION,
    CONF_RESOLVED_API_VERSION,
    CONF_V15_ADMIN_PASSWORD,
    CONF_VERIFY_SSL,
    DOMAIN,
)

FETCH = "custom_components.wg_easy.api.{}.async_fetch_raw"


def _entry(version: str, field: str) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        version=WGEasyConfigFlow.VERSION,
        data={
            CONF_URL: "http://wg.local",
            CONF_API_VERSION: version,
            CONF_RESOLVED_API_VERSION: version,
            CONF_VERIFY_SSL: True,
            CONF_TOKEN: None,
            CONF_PASSWORD: None,
            CONF_V15_ADMIN_PASSWORD: "admin",
            field: "old",
        },
    )


@pytest.mark.parametrize(
    ("version", "field", "client"),
    [
        (API_VERSION_V14, CONF_PASSWORD, "WGEasyV14Client"),
        (API_VERSION_V15, CONF_TOKEN, "WGEasyV15Client"),
    ],
)
async def test_reauth(
    hass: HomeAssistant, version: str, field: str, client: str
) -> None:
    """Refused credentials are asked for again, other settings stay."""
    entry = _entry(version, field)
    entry.add_to_hass(hass)
    with patch(FETCH.format(client), side_effect=WGEasyAuthError("no")):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.SETUP_ERROR
        (flow,) = hass.config_entries.flow.async_progress()
        assert flow["context"]["source"] == SOURCE_REAUTH

        result = await hass.config_entries.flow.async_configure(
            flow["flow_id"], {field: "wrong"}
        )
        assert result["errors"] == {"base": "invalid_auth"}

    old = dict(entry.data)
    with patch(FETCH.format(client), return_value=json.dumps({"clients": []}).encode()):
        result = await hass.config_entries.flow.async_configure(
            flow["flow_id"], {field: "new"}
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data == {**old, field: "new"}
    assert entry.state is ConfigEntryState.LOADED


async def test_unreachable_at_startup_retries_setup(hass: HomeAssistant) -> None:
    """An outage is not mistaken for refused credentials."""
    entry = _entry(API_VERSION_V15, CONF_TOKEN)
    entry.add_to_hass(hass)
    with patch(FETCH.format("WGEasyV15Client"), side_effect=WGEasyApiError("down")):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert not hass.config_entries.flow.async_progress()
