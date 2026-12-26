"""Tests for payload normalization in the coordinator."""

from __future__ import annotations

import json

from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import UpdateFailed
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.wg_easy.api import WGEasyApiError, WGEasyAuthError
from custom_components.wg_easy.const import API_VERSION_V14, API_VERSION_V15, DOMAIN
from custom_components.wg_easy.coordinator import WGEasyCoordinator


def _coordinator(hass, version=API_VERSION_V15) -> WGEasyCoordinator:
    return WGEasyCoordinator(
        hass,
        config_entry_id="entry",
        url="http://wg.local",
        api_version=version,
        token="t",
        password="p",
    )


async def test_normalize_v15_dict(hass):
    coord = _coordinator(hass)
    data = coord._normalize_payload(
        {
            "wireguard_configured_peers": 2,
            "clients": [
                {
                    "publicKey": "AAAAAAAAAA",
                    "name": "phone",
                    "enabled": True,
                    "ipv4Address": "10.8.0.2",
                    "ipv6Address": "fdcc::2",
                    "transferRx": 10,
                    "transferTx": 20,
                    "latestHandshakeAt": "2026-01-01T00:00:00Z",
                },
                {"publicKey": "BBBBBBBBBB"},
            ],
        }
    )
    assert data["wireguard_configured_peers"] == 2
    first, second = data["clients"]
    assert first["ipv4Address"] == "10.8.0.2"
    assert first["ipv6Address"] == "fdcc::2"
    assert first["enabled"] is True
    assert second["name"] == "BBBBBBBB"
    assert second["enabled"] is False
    assert data["wireguard_enabled_peers"] == 1
    assert data["wireguard_connected_peers"] == 1


async def test_normalize_v14_list(hass):
    coord = _coordinator(hass, API_VERSION_V14)
    data = coord._normalize_payload(
        [{"id": "abc123456", "name": "laptop", "address": "10.8.0.3", "enabled": True}]
    )
    client = data["clients"][0]
    assert client["publicKey"] == "abc123456"
    assert client["ipv4Address"] == "10.8.0.3"
    assert client["ipv6Address"] is None
    assert data["wireguard_configured_peers"] == 1


async def test_normalize_allowed_ips_fallback_and_garbage(hass):
    coord = _coordinator(hass)
    data = coord._normalize_payload(
        {"clients": [{"publicKey": "K", "allowedIps": ["10.0.0.9/32"]}]}
    )
    assert data["clients"][0]["ipv4Address"] == "10.0.0.9/32"
    assert coord._normalize_payload("nonsense")["clients"] == []
    assert coord._normalize_payload([{"name": "no key"}])["clients"] == []


async def test_transfer_rate_is_never_negative(hass):
    coord = _coordinator(hass)
    coord._normalize_payload(
        {"clients": [{"publicKey": "K", "transferRx": 1000, "transferTx": 1000}]}
    )
    data = coord._normalize_payload(
        {"clients": [{"publicKey": "K", "transferRx": 10, "transferTx": 2000}]}
    )
    assert data["clients"][0]["transferRxRate"] == 0.0
    assert data["clients"][0]["transferTxRate"] >= 0.0


class _FakeClient:
    def __init__(self, result):
        self.result = result
        self.calls = 0

    async def async_fetch_raw(self):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


async def test_update_data_success_and_cache(hass):
    coord = _coordinator(hass)
    body = json.dumps({"clients": [{"publicKey": "K"}]}).encode()
    coord._client = _FakeClient(body)
    first = await coord._async_update_data()
    second = await coord._async_update_data()
    assert first["clients"][0]["publicKey"] == "K"
    assert second is first  # identical payload -> cached object


@pytest.mark.parametrize(
    ("result", "error"),
    [
        (WGEasyAuthError("x"), ConfigEntryAuthFailed),
        (WGEasyApiError("y"), UpdateFailed),
        (b"not json", UpdateFailed),
    ],
)
async def test_update_data_failures(hass, result, error):
    coord = _coordinator(hass)
    coord._client = _FakeClient(result)
    with pytest.raises(error):
        await coord._async_update_data()


class _ToggleClient:
    def __init__(self, error=None):
        self.calls = []
        self.error = error
        self.has_admin = True

    async def async_set_client_enabled(self, ident, enabled):
        if self.error:
            raise self.error
        self.calls.append((ident, enabled))


async def _noop():
    return None


async def test_toggle_v14_uses_peer_id(hass):
    coord = _coordinator(hass, API_VERSION_V14)
    coord.peer_map = {"PUBKEY": {"id": "uuid-1", "publicKey": "PUBKEY"}}
    coord._client = _ToggleClient()
    coord.async_request_refresh = _noop
    assert coord.supports_toggle
    await coord.async_set_client_enabled("PUBKEY", False)
    assert coord._client.calls == [("uuid-1", False)]


async def test_toggle_v15_uses_public_key_and_error_is_translated(hass):
    from homeassistant.exceptions import HomeAssistantError

    coord = _coordinator(hass)
    coord._client = _ToggleClient()
    coord.async_request_refresh = _noop
    await coord.async_set_client_enabled("PUBKEY", True)
    assert coord._client.calls == [("PUBKEY", True)]

    coord._client = _ToggleClient(WGEasyApiError("boom"))
    with pytest.raises(HomeAssistantError):
        await coord.async_set_client_enabled("PUBKEY", True)


async def test_supports_toggle_v15_requires_admin(hass):
    assert _coordinator(hass).supports_toggle is False


async def test_device_of_removed_peer_is_deleted(hass):
    entry = MockConfigEntry(domain=DOMAIN, entry_id="entry")
    entry.add_to_hass(hass)
    registry = dr.async_get(hass)
    for key in ("AAAAAAAAAA", "BBBBBBBBBB"):
        registry.async_get_or_create(
            config_entry_id="entry", identifiers={(DOMAIN, key)}
        )

    coord = _coordinator(hass)
    coord._remove_stale_devices({"AAAAAAAAAA", "BBBBBBBBBB"})
    coord._remove_stale_devices({"AAAAAAAAAA"})

    devices = dr.async_entries_for_config_entry(registry, "entry")
    assert [device.identifiers for device in devices] == [{(DOMAIN, "AAAAAAAAAA")}]
