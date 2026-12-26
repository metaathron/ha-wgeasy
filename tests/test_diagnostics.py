"""Tests of the diagnostics."""

from __future__ import annotations

import json
from unittest.mock import patch

from homeassistant.core import HomeAssistant

from custom_components.wg_easy.const import API_VERSION_V15
from custom_components.wg_easy.diagnostics import async_get_config_entry_diagnostics

from .test_entities import PAYLOAD
from .test_reauth import FETCH, _entry

PRIVATE = (
    "old",
    'admin"',
    "wg.local",
    "AAAAAAAAAA",
    "phone",
    "10.8.0.2",
    "fdcc",
    "192.0.2.1",
)


async def test_diagnostics(hass: HomeAssistant) -> None:
    """Diagnostics are attached to public issues, so nothing private may leak."""
    entry = _entry(API_VERSION_V15, "token")
    entry.add_to_hass(hass)
    with patch(
        FETCH.format("WGEasyV15Client"), return_value=json.dumps(PAYLOAD).encode()
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    text = json.dumps(diagnostics)
    for private in PRIVATE:
        assert private not in text
    (client,) = diagnostics["data"]["clients"]
    assert client["transferRx"] == 10
    assert client["latestHandshakeAt"] == "2026-01-01T00:00:00Z"
    assert diagnostics["entry"]["data"]["api_version"] == API_VERSION_V15
