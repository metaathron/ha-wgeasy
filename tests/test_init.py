"""Tests of a configured server, from its settings to its entities."""

from __future__ import annotations

from collections.abc import Generator
from datetime import timedelta
import json
from typing import Any
from unittest.mock import AsyncMock, patch

from aiohttp import DummyCookieJar, web
from aiohttp.test_utils import TestServer
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_TOKEN, CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.wg_easy.api import WGEasyV14Client, async_create_session
from custom_components.wg_easy.config_flow import WGEasyConfigFlow
from custom_components.wg_easy.const import (
    API_VERSION_V15,
    CONF_API_VERSION,
    CONF_RESOLVED_API_VERSION,
    CONF_VERIFY_SSL,
    DOMAIN,
    SUMMARY_SENSORS,
)

FETCH = "custom_components.wg_easy.api.WGEasyV15Client.async_fetch_raw"
PROBE = "custom_components.wg_easy.config_flow.async_probe_wg_easy_version"


def _peer(key: str = "AAAAAAAAAA", name: str = "phone", received: int = 0) -> dict:
    return {
        "publicKey": key,
        "name": name,
        "enabled": True,
        "ipv4Address": "10.8.0.2",
        "transferRx": received,
        "transferTx": 0,
        "latestHandshakeAt": "2026-01-01T00:00:00Z",
    }


def _payload(*peers: dict[str, Any]) -> bytes:
    return json.dumps({"clients": list(peers)}).encode()


@pytest.fixture
def fetch() -> Generator[AsyncMock]:
    """What the server returns."""
    with patch(FETCH, return_value=_payload(_peer())) as mock:
        yield mock


async def _setup(hass: HomeAssistant, url: str = "http://wg.local") -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=WGEasyConfigFlow.VERSION,
        unique_id=url,
        data={
            CONF_URL: url,
            CONF_TOKEN: "token",
            CONF_API_VERSION: API_VERSION_V15,
            CONF_RESOLVED_API_VERSION: API_VERSION_V15,
            CONF_VERIFY_SSL: True,
        },
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


async def test_options_apply_immediately(hass: HomeAssistant, fetch: AsyncMock) -> None:
    """A new interval does not wait for a restart."""
    entry = await _setup(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        result["flow_id"], {"poll_interval": 77, "online_timeout_seconds": 300}
    )
    await hass.async_block_till_done()
    assert entry.runtime_data.update_interval == timedelta(seconds=77)


async def test_address_can_be_changed(hass: HomeAssistant, fetch: AsyncMock) -> None:
    """Reconfigure accepts a new address, entities stay."""
    entry = await _setup(hass)
    flow = hass.config_entries.flow
    result = await entry.start_reconfigure_flow(hass)
    with patch(PROBE, return_value=API_VERSION_V15):
        result = await flow.async_configure(
            result["flow_id"],
            {
                CONF_URL: "https://new.local",
                CONF_API_VERSION: API_VERSION_V15,
                CONF_VERIFY_SSL: True,
            },
        )
    assert result["type"] is FlowResultType.FORM, result
    result = await flow.async_configure(result["flow_id"], {CONF_TOKEN: "token"})
    result = await flow.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_URL] == entry.unique_id == "https://new.local"


async def test_address_of_another_entry_is_refused(
    hass: HomeAssistant, fetch: AsyncMock
) -> None:
    """Two entries cannot end up on one server."""
    fetch.side_effect = [_payload(_peer()), _payload(_peer("BBBBBBBBBB", "tablet"))]
    entry = await _setup(hass)
    await _setup(hass, "http://other.local")
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_URL: "http://other.local",
            CONF_API_VERSION: API_VERSION_V15,
            CONF_VERIFY_SSL: True,
        },
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_timeout_is_a_connection_error(hass: HomeAssistant) -> None:
    """A server that does not answer is explained on the form."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    with patch("aiohttp.ClientSession._request", side_effect=TimeoutError):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_URL: "http://slow.local",
                CONF_API_VERSION: "auto",
                CONF_VERIFY_SSL: True,
            },
        )
    assert result["errors"] == {"base": "cannot_connect"}


async def test_two_servers(
    hass: HomeAssistant, fetch: AsyncMock, caplog: pytest.LogCaptureFixture
) -> None:
    """Every server has its own summary sensors and device."""
    fetch.side_effect = [_payload(_peer()), _payload(_peer("BBBBBBBBBB", "tablet"))]
    entries = [await _setup(hass), await _setup(hass, "http://other.local")]
    assert "does not generate unique IDs" not in caplog.text
    registry = er.async_get(hass)
    for entry in entries:
        summary = [
            entity
            for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
            if entity.entity_id.startswith("sensor.wg_server_")
        ]
        assert len(summary) == 3
        # Both are really updated, not only registered.
        assert {hass.states.get(entity.entity_id).state for entity in summary} == {"1"}
    assert len({entity.device_id for entity in registry.entities.values()}) == 4


async def test_summary_sensors_keep_their_history(
    hass: HomeAssistant, fetch: AsyncMock
) -> None:
    """Sensors of older versions get the new ID and stay the same entities."""
    registry = er.async_get(hass)
    entry = await _setup(hass)
    entity_id = "sensor.wg_server_configured"
    await hass.config_entries.async_unload(entry.entry_id)
    registry.async_update_entity(entity_id, new_unique_id="wg_server_configured")
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(entity_id).unique_id == (
        f"{entry.entry_id}_server_configured"
    )
    assert hass.states.get(entity_id).state == "1"
    assert hass.states.get(f"{entity_id}_2") is None


async def test_renamed_entity_has_a_state(
    hass: HomeAssistant, fetch: AsyncMock
) -> None:
    """A new entity ID works right away, not after the next change of the value."""
    await _setup(hass)
    er.async_get(hass).async_update_entity(
        "binary_sensor.wg_phone_enabled", new_entity_id="binary_sensor.renamed"
    )
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.renamed").state == "on"


async def test_rate_of_an_idle_peer_is_zero(
    hass: HomeAssistant, fetch: AsyncMock, freezer: Any
) -> None:
    """The last speed does not stay once the traffic stops."""
    coordinator = (await _setup(hass)).runtime_data
    fetch.return_value = _payload(_peer(received=3000))
    rates = []
    for _ in range(2):
        freezer.tick(30)
        await coordinator.async_refresh()
        rates.append(coordinator.peer_map["AAAAAAAAAA"]["transferRxRate"])
    assert rates == [100.0, 0.0]


@pytest.mark.filterwarnings("error::RuntimeWarning")
async def test_peers_come_and_go(
    hass: HomeAssistant, fetch: AsyncMock, recwarn: pytest.WarningsRecorder
) -> None:
    """Entities follow the peers on the server."""
    entry = await _setup(hass)
    fetch.return_value = _payload(_peer("BBBBBBBBBB", "tablet"))
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.wg_phone_enabled") is None
    assert hass.states.get("binary_sensor.wg_tablet_enabled").state == "on"
    names = {
        device.name
        for device in dr.async_entries_for_config_entry(
            dr.async_get(hass), entry.entry_id
        )
    }
    assert names == {"WireGuard server", "tablet"}
    assert not [item for item in recwarn if "never awaited" in str(item.message)]


@pytest.mark.usefixtures("socket_enabled")
async def test_login_cookie_is_not_shared(hass: HomeAssistant) -> None:
    """The session of wg-easy v14 does not leak to other integrations."""

    async def login(request: web.Request) -> web.Response:
        response = web.json_response({"success": True})
        response.set_cookie("connect.sid", "secret")
        return response

    async def clients(request: web.Request) -> web.Response:
        assert request.cookies == {"connect.sid": "secret"}
        return web.json_response([], headers={"Set-Cookie": "i18n_redirected=en"})

    app = web.Application()
    app.router.add_post("/api/session", login)
    app.router.add_get("/api/wireguard/client", clients)
    server = TestServer(app, host="127.0.0.1")
    await server.start_server()
    try:
        session = async_create_session(hass)
        client = WGEasyV14Client(session, str(server.make_url("/")), "good")
        await client.async_fetch_raw()
        assert await client.async_fetch_raw() == b"[]"
        assert isinstance(session.cookie_jar, DummyCookieJar)
    finally:
        await server.close()


async def test_summary_sensors_have_statistics(
    hass: HomeAssistant, fetch: AsyncMock
) -> None:
    """Home Assistant keeps the long-term history only of sensors with a state class."""
    fetch.return_value = _payload(_peer())
    await _setup(hass)
    for kind in SUMMARY_SENSORS:
        state = hass.states.get(f"sensor.wg_server_{kind}")
        assert state.state == "1"
        assert state.attributes["state_class"] == "measurement"
