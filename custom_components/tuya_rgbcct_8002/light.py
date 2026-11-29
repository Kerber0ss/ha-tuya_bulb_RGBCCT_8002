"""One independent Home Assistant light per configured lamp."""

import asyncio

from homeassistant.components.light import (
    ATTR_BRIGHTNESS, ATTR_COLOR_TEMP_KELVIN, ATTR_HS_COLOR, ColorMode, LightEntity,
)
from homeassistant.const import EVENT_SERVICE_REGISTERED, EVENT_SERVICE_REMOVED, STATE_ON
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import TuyaConfigEntry
from .beacon_codec import color_dp, power_dp, white_dps
from .const import DOMAIN, MAX_KELVIN, MIN_KELVIN

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: TuyaConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([TuyaLight(entry)])


class TuyaLight(LightEntity, RestoreEntity):
    _attr_should_poll = False
    _attr_supported_color_modes = {ColorMode.COLOR_TEMP, ColorMode.HS}
    _attr_color_mode = ColorMode.COLOR_TEMP
    _attr_min_color_temp_kelvin = MIN_KELVIN
    _attr_max_color_temp_kelvin = MAX_KELVIN
    _attr_color_temp_kelvin = 4000
    _attr_brightness = 255
    _attr_hs_color = (0, 100)
    _attr_is_on = False

    def __init__(self, entry: TuyaConfigEntry) -> None:
        self._entry = entry
        self._lock = asyncio.Lock()
        self._attr_name = entry.title
        self._attr_unique_id = entry.unique_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            name=entry.title,
            manufacturer="Tuya",
            model="RGBCCT 8002",
        )

    @property
    def available(self) -> bool:
        return self.hass.services.has_service("esphome", self._entry.data["bridge"])

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            self._attr_is_on = last.state == STATE_ON
            attrs = last.attributes
            if attrs.get("color_mode") in self._attr_supported_color_modes:
                self._attr_color_mode = ColorMode(attrs["color_mode"])
            self._attr_brightness = attrs.get(ATTR_BRIGHTNESS) or self._attr_brightness
            self._attr_color_temp_kelvin = attrs.get(ATTR_COLOR_TEMP_KELVIN) or self._attr_color_temp_kelvin
            self._attr_hs_color = attrs.get(ATTR_HS_COLOR) or self._attr_hs_color
        for event_type in (EVENT_SERVICE_REGISTERED, EVENT_SERVICE_REMOVED):
            self.async_on_remove(self.hass.bus.async_listen(event_type, self._service_updated))

    @callback
    def _service_updated(self, event) -> None:
        if event.data["domain"] == "esphome" and event.data["service"] == self._entry.data["bridge"]:
            self.async_write_ha_state()

    async def async_turn_on(self, **kwargs) -> None:
        async with self._lock:
            brightness = kwargs.get(ATTR_BRIGHTNESS, self._attr_brightness)
            kelvin = kwargs.get(ATTR_COLOR_TEMP_KELVIN, self._attr_color_temp_kelvin)
            hs = kwargs.get(ATTR_HS_COLOR, self._attr_hs_color)
            mode = self._attr_color_mode
            if ATTR_HS_COLOR in kwargs:
                mode = ColorMode.HS
            elif ATTR_COLOR_TEMP_KELVIN in kwargs:
                mode = ColorMode.COLOR_TEMP

            commands = () if self._attr_is_on else (power_dp(True),)
            if mode == ColorMode.HS:
                commands += (color_dp(brightness, *hs),)
            else:
                white = white_dps(brightness, kelvin, MIN_KELVIN, MAX_KELVIN)
                if self._attr_is_on and self._attr_color_mode == mode and ATTR_BRIGHTNESS in kwargs and ATTR_COLOR_TEMP_KELVIN not in kwargs:
                    white = white[:1]
                commands += white
            await self._entry.runtime_data.async_send(self._entry, commands, self._context)
            self._attr_is_on = True
            self._attr_color_mode = mode
            self._attr_brightness = brightness
            self._attr_color_temp_kelvin = kelvin
            self._attr_hs_color = hs
            self.async_write_ha_state()

    async def async_turn_off(self, **kwargs) -> None:
        async with self._lock:
            await self._entry.runtime_data.async_send(self._entry, (power_dp(False),), self._context)
            self._attr_is_on = False
            self.async_write_ha_state()
