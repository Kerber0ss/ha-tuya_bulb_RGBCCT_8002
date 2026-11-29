"""Serialize radio use and reserve sequence numbers before transmission."""

import asyncio
from collections.abc import Callable

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store

from .beacon_codec import decode, encode, frame_header, later_sequence
from .const import DOMAIN


class Transport:
    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._lock = asyncio.Lock()
        self._store = Store[dict[str, int]](hass, 1, f"{DOMAIN}.sequences", atomic_writes=True)
        self._sequences: dict[str, int] | None = None
        self._targets: dict[tuple[str, str], tuple[bytes, bytes]] = {}
        self._unsubscribe: Callable[[], None] | None = None

    async def async_add(self, entry: ConfigEntry) -> None:
        data = entry.data
        source, target = data["source"], data["target"]
        async with self._lock:
            if self._sequences is None:
                self._sequences = await self._store.async_load() or {}
            seed = data["sequence"]
            self._sequences[source] = later_sequence(self._sequences.get(source, seed), seed)
            self._targets[source, target] = (bytes.fromhex(data["key"]), bytes.fromhex(data["mask"]))
            if self._unsubscribe is None:
                self._unsubscribe = bluetooth.async_register_callback(
                    self.hass, self._observe, None, bluetooth.BluetoothScanningMode.PASSIVE
                )

    def remove(self, entry: ConfigEntry) -> None:
        self._targets.pop((entry.data["source"], entry.data["target"]), None)
        if not self._targets and self._unsubscribe:
            self._unsubscribe()
            self._unsubscribe = None

    @callback
    def _observe(self, service_info, change) -> None:
        raw = service_info.raw
        if not raw or len(raw) != 31 or raw[3:5] != b"\x1b\x03" or raw[5] not in (0x0A, 0x0B) or raw[12] != 5:
            return
        source, target = raw[6:8].hex(), raw[8:10].hex()
        if (credentials := self._targets.get((source, target))) is None:
            return
        try:
            decode(raw, *credentials)
        except ValueError:
            return
        observed = int.from_bytes(raw[10:12], "big")
        self._sequences[source] = later_sequence(self._sequences[source], observed)

    async def async_send(self, entry: ConfigEntry, commands: tuple[bytes, ...], context: Context) -> None:
        data = entry.data
        source, target, bridge = data["source"], data["target"], data["bridge"]
        async with self._lock:
            if not self.hass.services.has_service("esphome", bridge):
                raise HomeAssistantError("The ESPHome BLE transmit action is unavailable")
            key, mask = self._targets[source, target]
            for command in commands:
                sequence = (self._sequences[source] + 1) % 65536
                self._sequences[source] = sequence
                await self._store.async_save(dict(self._sequences))
                frame = encode(frame_header(int(source, 16), int(target, 16), sequence), command, key, mask)
                await self.hass.services.async_call(
                    "esphome", bridge, {"frame": frame.hex()}, blocking=True, context=context
                )
