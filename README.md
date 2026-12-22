# Ebeco EB-Connect: local MQTT instead of the cloud

Make the **Ebeco EB-Connect WiFi card** (in EB500 floor-heating thermostats) talk to your own MQTT
broker instead of Ebeco's Azure IoT Hub, and control it from Home Assistant.

How it works: the card's own firmware is kept. Three small edits on a copy of it:
1. **NVS**: the MQTT host in the Azure connection string points to your broker (optionally new WiFi).
2. **App**: your broker's self-signed certificate is added to the trusted CA list; checksum and hash fixed.
3. **otadata**: the patched app goes into the empty second OTA slot and is selected; the stock app stays
   in the first slot for rollback.

Then Mosquitto (TLS on 8883) and the **Ebeco MQTT** Home Assistant integration (included, installable
through HACS / the marketplace) do the rest.

## Status

| Part | State |
|------|-------|
| Backup, patching, writing the card | works (card fw `ebeco-esp` 1.15, EB500 host 2.28) |
| Card connects to Mosquitto over TLS | works |
| Commands to the card / replies | works (`azureStatReq`, `wdStatReq`) |
| Thermostat status in HA, on/off and set point from HA | works |

## Contents

| Path | What |
|------|------|
| [docs/howto.md](docs/howto.md) | step by step, from soldering to Home Assistant |
| [docs/hardware.md](docs/hardware.md) | breakout, pin map, photos, serial quirks |
| [docs/firmware-notes.md](docs/firmware-notes.md) | flash layout, MQTT topics, commands (and the ones never to send) |
| `scripts/` | read-only dump, image/NVS/otadata patchers, writer (with MD5 verification) |
| `mosquitto/` | broker config, ACL, compose snippet |
| `ebeco-ip/` | optional local stand-in for `tools.ebecoconnect.com` (card fully offline, howto step 11b) |
| `custom_components/ebeco_mqtt/` + `hacs.json` | the Home Assistant integration (HACS installable) |

## Install the integration (HACS / marketplace)

Custom repository: `https://github.com/robotman4/home_assistant_ebeco_mqtt`, type **Integration**, then add **Ebeco MQTT** with the card's
DeviceId as serial (format `AA-BB-CC-DD-EE-FF`). Needs the MQTT integration set up first.

## Credits

- [lucasdrufva/home_assistant_ebeco_mqtt](https://github.com/lucasdrufva/home_assistant_ebeco_mqtt)
  (MIT, © 2025 Lucas Drufva): the original method (connection string + certificate bundle patch) and the
  Home Assistant integration. `custom_components/ebeco_mqtt/` is based on upstream commit `78bc6c0`
  (2025-06-13), imported unchanged, with these changes on top (see git log):
  available on the status heartbeat alone (on/off and set point fall back to `inPowerOff` / `tSet` until
  `userSettings` arrives), and `native_*` temperature properties for current Home Assistant climate
  entities. `hacs.json` was added. Upstream's license is in `custom_components/ebeco_mqtt/LICENSE`.
- The scripts here are a rewrite for a flaky serial link and an all-Python flow (no esptool fork, no
  esp32knife); `patch_fw.py` does the same job as upstream's `patch_cert_bundle.py` (kept in this repo) + image repair.

## Disclaimer

Not affiliated with Ebeco. Modifying the card voids the warranty and can brick it. The flash backup
contains the card's secret device key: keep it private, never commit it.

## License

MIT, see [LICENSE](LICENSE).
