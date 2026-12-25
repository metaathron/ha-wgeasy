from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from . import WGEasyConfigEntry
from .const import DOMAIN, ENTITY_ID_PREFIX
from .entity_manager import DynamicPeerEntityManager


async def async_setup_entry(hass, entry: WGEasyConfigEntry, async_add_entities):
    coordinator = entry.runtime_data

    # v15 needs an (optional) admin account; without it no switches are
    # created at all (rather than a set of permanently unavailable ones).
    if not coordinator.supports_toggle:
        return

    manager = DynamicPeerEntityManager(
        coordinator=coordinator,
        async_add_entities=async_add_entities,
        create_entities=lambda client: [WGPeerSwitch(coordinator, client)],
    )

    initial_entities = manager.build_initial_entities()
    if initial_entities:
        async_add_entities(initial_entities)

    entry.async_on_unload(
        coordinator.async_add_listener(manager.handle_coordinator_update)
    )


class WGPeerSwitch(CoordinatorEntity, SwitchEntity):
    """Enable/disable a WireGuard peer on the wg-easy server (v14 and v15)."""

    def __init__(self, coordinator, client) -> None:
        super().__init__(coordinator)

        self.client_key = client["publicKey"]
        self.client_name_slug = slugify(client.get("name") or self.client_key[:8])
        self._attr_has_entity_name = True
        self._attr_translation_key = "enabled"
        self._attr_unique_id = f"wg_{self.client_key}_switch_enabled"
        self.entity_id = f"switch.{ENTITY_ID_PREFIX}_{self.client_name_slug}_enabled"
        self._optimistic_is_on: bool | None = None

    def _get_client(self) -> dict[str, Any] | None:
        return self.coordinator.peer_map.get(self.client_key)

    @property
    def is_on(self) -> bool | None:
        if self._optimistic_is_on is not None:
            return self._optimistic_is_on
        client = self._get_client()
        if not client:
            return None
        return bool(client.get("enabled"))

    @property
    def available(self) -> bool:
        return self._get_client() is not None and self.coordinator.last_update_success

    @property
    def device_info(self):
        client = self._get_client()
        name = client["name"] if client else self.client_key[:8]
        return DeviceInfo(
            identifiers={(DOMAIN, self.client_key)},
            name=name,
            manufacturer="WireGuard",
            model="Peer",
        )

    async def _async_set(self, enabled: bool) -> None:
        self._optimistic_is_on = enabled
        self.async_write_ha_state()
        try:
            await self.coordinator.async_set_client_enabled(self.client_key, enabled)
        except Exception:
            # Roll back and let Home Assistant show the error to the user.
            self._optimistic_is_on = None
            self.async_write_ha_state()
            raise

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_set(False)

    def _handle_coordinator_update(self) -> None:
        self._optimistic_is_on = None
        super()._handle_coordinator_update()
