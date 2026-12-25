"""Tests for the names and IDs of entities."""

from __future__ import annotations

import json
from unittest.mock import patch

from homeassistant.const import CONF_TOKEN, CONF_URL
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.wg_easy.config_flow import WGEasyConfigFlow
from custom_components.wg_easy.const import (
    API_VERSION_V15,
    CONF_API_VERSION,
    CONF_RESOLVED_API_VERSION,
    CONF_VERIFY_SSL,
    DOMAIN,
)

PAYLOAD = {
    "clients": [
        {
            "publicKey": "AAAAAAAAAA",
            "name": "phone",
            "enabled": True,
            "ipv4Address": "10.8.0.2",
            "ipv6Address": "fdcc::2",
            "endpoint": "192.0.2.1:51820",
            "transferRx": 10,
            "transferTx": 20,
            "latestHandshakeAt": "2026-01-01T00:00:00Z",
        }
    ]
}


@pytest.mark.parametrize(
    ("language", "names"),
    [
        ("en", ("last handshake", "ipv4 address", "enabled", "connected")),
        ("cs", ("poslední handshake", "adresa IPv4", "povoleno", "připojené")),
    ],
)
async def test_names_are_translated_but_ids_are_not(
    hass: HomeAssistant, language: str, names: tuple[str, ...]
) -> None:
    """Names follow the language, entity IDs are the same everywhere."""
    hass.config.language = language
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=WGEasyConfigFlow.VERSION,
        data={
            CONF_URL: "http://wg.local",
            CONF_TOKEN: "token",
            CONF_API_VERSION: API_VERSION_V15,
            CONF_RESOLVED_API_VERSION: API_VERSION_V15,
            CONF_VERIFY_SSL: True,
        },
    )
    entry.add_to_hass(hass)
    with patch(
        "custom_components.wg_easy.coordinator.WGEasyV15Client.async_fetch_raw",
        return_value=json.dumps(PAYLOAD).encode(),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    entity_ids = (
        "sensor.wg_phone_last_handshake",
        "sensor.wg_phone_ipv4address",
        "binary_sensor.wg_phone_enabled",
        "sensor.wg_server_connected",
    )
    devices = ("phone", "phone", "phone", "WireGuard server")
    assert [hass.states.get(entity_id).name for entity_id in entity_ids] == [
        f"{device} {name}" for device, name in zip(devices, names, strict=True)
    ]
