"""Configure one lamp using passive power captures or known credentials."""

from itertools import product

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.components import bluetooth
from homeassistant.core import callback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.selector import SelectSelector, SelectSelectorConfig, TextSelector, TextSelectorConfig, TextSelectorType

from .beacon_codec import later_sequence, verify_power_pair
from .const import BRIDGE_SUFFIX, DOMAIN


def _hex(value: str, size: int) -> str:
    data = bytes.fromhex(value)
    if len(data) != size:
        raise ValueError("Incorrect length")
    return data.hex()


class TuyaFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        options = ["capture", "manual"]
        if self._tuya_lamps():
            options.insert(0, "tuya_account")
        return self.async_show_menu(step_id="user", menu_options=options)

    def _tuya_lamps(self):
        devices = {}
        for entry in self.hass.config_entries.async_entries("tuya"):
            manager = getattr(getattr(entry, "runtime_data", None), "manager", None)
            for device in getattr(manager, "device_map", {}).values():
                product = "".join(c for c in (device.product_name or "").lower() if c.isalnum())
                if "rgbcct8002" in product and device.local_key:
                    devices[device.id] = device
        return devices

    async def async_step_tuya_account(self, user_input=None):
        lamps = self._tuya_lamps()
        if not lamps:
            return self.async_abort(reason="no_tuya_lamps")
        bridge = self._bridge_selector()
        if bridge is None:
            return self.async_abort(reason="no_bridge")
        errors = {}
        if user_input is not None and (device := lamps.get(user_input["device"])):
            try:
                key = self._key(device.local_key)
            except ValueError:
                errors["base"] = "invalid_data"
            else:
                self._data = {"name": device.name, "bridge": user_input["bridge"], "key": key}
                return await self.async_step_listen()
        return self.async_show_form(
            step_id="tuya_account",
            data_schema=vol.Schema({
                vol.Required("device"): SelectSelector(SelectSelectorConfig(options=[
                    {"value": device.id, "label": device.name} for device in lamps.values()
                ])),
                vol.Required("bridge"): bridge,
            }),
            errors=errors,
        )

    def _bridge_selector(self):
        services = self.hass.services.async_services().get("esphome", {})
        names = sorted(name for name in services if name.endswith(BRIDGE_SUFFIX))
        if not names:
            return None
        return SelectSelector(SelectSelectorConfig(options=names))

    def _fields(self):
        bridge = self._bridge_selector()
        if bridge is None:
            return None
        return {
            vol.Required("name"): str,
            vol.Required("bridge"): bridge,
            vol.Required("key"): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
        }

    @staticmethod
    def _key(value: str) -> str:
        return value.encode().hex() if len(value.encode()) == 16 else _hex(value, 16)

    async def _finish(self, data):
        await self.async_set_unique_id(f"{data['source']}:{data['target']}")
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title=data["name"], data=data)

    async def async_step_manual(self, user_input=None):
        errors = {}
        fields = self._fields()
        if fields is None:
            return self.async_abort(reason="no_bridge")
        if user_input is not None:
            try:
                data = dict(user_input)
                data["key"] = self._key(data["key"])
                data["mask"] = _hex(data["mask"], 16)
                data["source"] = _hex(data["source"], 2)
                data["target"] = _hex(data["target"], 2)
                data["sequence"] = int(_hex(data["sequence"], 2), 16)
            except ValueError:
                errors["base"] = "invalid_data"
            else:
                return await self._finish(data)
        fields.update({
            vol.Required("mask"): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
            vol.Required("source"): str,
            vol.Required("target"): str,
            vol.Required("sequence"): str,
        })
        return self.async_show_form(step_id="manual", data_schema=vol.Schema(fields), errors=errors)

    async def async_step_capture(self, user_input=None):
        errors = {}
        fields = self._fields()
        if fields is None:
            return self.async_abort(reason="no_bridge")
        if user_input is not None:
            try:
                self._data = dict(user_input, key=self._key(user_input["key"]))
            except ValueError:
                errors["base"] = "invalid_data"
            else:
                return await self.async_step_listen()
        return self.async_show_form(step_id="capture", data_schema=vol.Schema(fields), errors=errors)

    async def async_step_listen(self, user_input=None):
        errors = {}
        if not getattr(self, "_stop_listen", None):
            self._match = None
            self._frames: dict[tuple[bytes, int], bytes] = {}
            self._stop_listen = bluetooth.async_register_callback(
                self.hass, self._power, None, bluetooth.BluetoothScanningMode.PASSIVE,
                replay=bluetooth.BluetoothCallbackReplay.DISABLED,
            )
            async_call_later(self.hass, 120, self._cancel_listen)
        elif user_input is not None:
            if self._match is not None:
                self._cancel_listen()
                return await self._finish(self._match)
            errors["base"] = "no_match"
        return self.async_show_form(step_id="listen", data_schema=vol.Schema({}), errors=errors)

    @callback
    def _cancel_listen(self, _now=None):
        if self._stop_listen:
            self._stop_listen()
            self._stop_listen = None

    @callback
    def _power(self, service_info, _change) -> None:
        raw = service_info.raw
        if not raw or len(raw) != 31 or raw[3:6] != b"\x1b\x03\x0b" or raw[12] != 5 or raw[13] not in (0x33, 0xD6):
            return
        address = raw[6:10]
        self._frames[address, raw[13]] = raw
        on, off = (self._frames.get((address, code)) for code in (0x33, 0xD6))
        if on is None or off is None:
            return
        try:
            mask = verify_power_pair(on, off, bytes.fromhex(self._data["key"]))
        except ValueError:
            return
        sequence = later_sequence(int.from_bytes(off[10:12], "big"), int.from_bytes(on[10:12], "big"))
        self._match = dict(self._data, source=address[:2].hex(), target=address[2:].hex(), sequence=sequence, mask=mask.hex())
