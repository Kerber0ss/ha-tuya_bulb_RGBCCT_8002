# Tuya RGBCCT 8002 for Home Assistant

Local control of paired Tuya RGBCCT 8002 BLE lamps through an ESP32 Bluetooth Proxy. Each lamp gets its own Home Assistant light with on/off, brightness, white temperature, and an HSV color picker. For a chandelier, create a Home Assistant **Light group** from the individual lights under **Settings → Devices & services → Helpers**.

The ESP32 transmits BLE advertisements. Home Assistant holds the lamps' keys and encodes commands. Add more lamps in Home Assistant without changing the firmware.

## Requirements

- Home Assistant 2026.11 or newer with Bluetooth and ESPHome integrations.
- A classic ESP32 in range of the lamps, using the ESPHome ESP-IDF Bluetooth Proxy and Bluedroid. The example targets ESPHome 2026.11.0.
- Lamps paired in Tuya Smart and a Tuya **localKey** for each lamp. If the built-in Tuya integration already exposes the lamp in its device cache, setup can use that key automatically. This is the device key from its authorized Tuya device metadata. It differs from the IoT project's API access key. A Tuya cloud account is needed to obtain the device metadata if you do not already have the key. Normal control after setup works locally.

## Install

1. Save a backup of the current ESPHome configuration. Use [the transmitter YAML](esphome/ble-transmitter.yaml) for the ESP32, or merge its `api.actions` and two `globals` into an existing compatible proxy configuration. Keep your existing ESPHome node name, Wi-Fi and API encryption settings. The example uses `wifi_ssid`, `wifi_password`, and `bluetooth_proxy_api_key` from your ESPHome `secrets.yaml`. When switching from the earlier test firmware, the new transmitter supplies no lamp entities or test buttons. Existing dashboard cards may still reference those old entities.
2. Validate, compile, and install via ESPHome. Reconnect the device in Home Assistant if needed. In **Developer Tools → Actions**, confirm that an ESPHome action ending in `_tuya_8002_send` appears.
3. In **HACS → Custom repositories**, add `https://github.com/Kerber0ss/ha-tuya_bulb_RGBCCT_8002` with type **Integration**. Download **Tuya RGBCCT 8002**, then restart Home Assistant when convenient. HACS installs only `custom_components/tuya_rgbcct_8002`. The transmitter YAML is provided separately for manual ESPHome use.

## Add a lamp

1. Go to **Settings → Devices & services → Add integration → Tuya RGBCCT 8002** and choose **Select a lamp from Tuya** if available. **Learn from Tuya Smart** accepts the key manually.
2. Select the lamp from Tuya, or enter a lamp name and its **localKey** manually. Pick the ESPHome transmit action. The setup accepts a 16-byte text key or 32 hexadecimal digits. Keep keys private.
3. When the capture screen opens, use Bluetooth in Tuya Smart to turn **only this lamp OFF and then ON** within two minutes. After it responds, submit the form. The integration checks both captured frames against your key before creating the light.
4. Close Tuya Smart and test the new light in Home Assistant. Repeat the same steps for each extra lamp. A new ESPHome build is required only when installing or changing the transmitter itself.

**Manual setup** accepts the same local key plus the mesh XOR mask, two-byte source and destination addresses, and last two-byte sequence. The latter three fields are entered as four hex digits each. When migrating from an earlier custom transmitter using the same source address, seed with its latest sequence if that is newer than Tuya Smart's. Use the most recent sequence, without adding 1. The integration reserves the next sequence before each transmission and observes subsequent valid app commands.

## Operation

- The ESP32 reports whether it accepted the BLE transmit request. The lamp state in Home Assistant reflects commands sent by the integration. Physical state changes made externally may require sending a fresh command from Home Assistant.
- The white-temperature range is configured as 2700–6500 K. The protocol uses a relative warm-to-cool scale.
- White brightness uses a 10–1000 device scale. Color brightness uses 1–100% and saturation uses 0–100%. The UI provides a slider over the supported steps. Radio sends are serialized, and a white update may send more than one frame.
- This project targets RGBCCT 8002 units that use the confirmed 31-byte Beacon Mesh command format. Scene effects, music, device schedules and Do Not Disturb are outside its scope.
