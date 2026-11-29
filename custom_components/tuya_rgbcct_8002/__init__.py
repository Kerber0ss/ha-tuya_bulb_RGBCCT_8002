"""Set up Tuya RGBCCT 8002 lights."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN, PLATFORMS
from .transport import Transport

type TuyaConfigEntry = ConfigEntry[Transport]


async def async_setup_entry(hass: HomeAssistant, entry: TuyaConfigEntry) -> bool:
    transport = hass.data.setdefault(DOMAIN, Transport(hass))
    await transport.async_add(entry)
    entry.runtime_data = transport
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        transport.remove(entry)
        raise
    return True


async def async_unload_entry(hass: HomeAssistant, entry: TuyaConfigEntry) -> bool:
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    entry.runtime_data.remove(entry)
    return True
