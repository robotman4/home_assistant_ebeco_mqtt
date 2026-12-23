# Firmware notes

Seen on card firmware `ebeco-esp` **1.15** (built Oct 20 2023, ESP-IDF v4.4.5) in an **EB500**
thermostat (host firmware 2.28). Other versions may differ: check the script output before writing.

## Flash layout (4 MB)

| Partition | Offset   | Size   | Notes                                                    |
|-----------|----------|--------|----------------------------------------------------------|
| nvs       | 0x9000   | 16 KB  | WiFi, Azure connection string (secret!)                  |
| otadata   | 0xd000   | 8 KB   | which app slot boots                                     |
| phy_init  | 0xf000   | 4 KB   |                                                          |
| ota_0     | 0x10000  | 1.5 MB | stock app (active from factory)                          |
| ota_1     | 0x190000 | 1.5 MB | empty from factory; the patched app goes here            |
| spiffs    | 0x310000 | 768 KB |                                                          |

Writing the patched app to the empty ota_1 slot and leaving ota_0 untouched gives a cheap rollback:
restore the original otadata and the card boots the stock app again.

## NVS

Namespaces `wd`, `nvs.net80211`, `phy`, `azure`, `wifi`.
- `azure/connString`: `HostName=ebeco-prod-iot-hub.azure-devices.net;DeviceId=<MAC with dashes>;SharedAccessKey=<secret>`.
  Only `HostName` is changed. The DeviceId is the MQTT client id and the serial the HA integration asks for.
- `wifi/ssid`, `wifi/pwd`: the card's WiFi. Can be set at patch time (`WIFI_SSID` / `WIFI_PWD`).

## TLS trust

The app embeds one PEM block with 8 CA certificates (with duplicates). `patch_fw.py` replaces it with
your broker cert plus the 6 unique originals (fits in the same space), then fixes the image checksum
and appended SHA-256. Only the cert block and the last 33 bytes of the image change.

## MQTT behaviour (Azure IoT Hub style)

- Connects to `<HostName>:8883`, TLS 1.2, client id = DeviceId, username
  `<HostName>/<DeviceId>/?api-version=2020-09-30&DeviceClientType=c%2F1.2.0-beta.1%28FreeRTOS%29`,
  password = SAS token (not checked by our broker), keepalive 60 s.
- Subscribes to `devices/+/messages/devicebound/#` (note the wildcard; the ACL allows it).
- Publishes JSON to `devices/<DeviceId>/messages/events/...`.
- Needs the correct time first: syncs SNTP from **`pool.ntp.org`** before connecting (SAS token and
  certificate validity depend on it). No time, no MQTT.
- Calls `https://tools.ebecoconnect.com/api/GetIpAddress` (Ebeco's API on Azure, TCP 443) about every
  12 minutes, from its WiFi manager (`app_wifi_manager.c`). One HTTP/1.1 GET, the answer is the public IP
  as `text/plain` (e.g. `203.0.113.10`), reported as `device.ip`. Without internet it fails; whether
  that alone disconnects the card is unproven (the one `exceeded timeout` seen coincided with broken
  DNS). It can be served locally, see howto step 11b. TLS works because the original roots are kept.
- Resolves names again at reconnect (every ~95 min, SAS token renewal); without DNS it stays offline.
- Re-syncs NTP periodically too, not only at boot.
- **Year 2038:** the app is built on ESP-IDF v4.4.5 (32-bit `time_t`; 64-bit came in IDF 5.0). After
  2038-01-19 03:14:07 UTC the clock from NTP likely wraps to 1901, every certificate looks "not yet
  valid" and the card stops connecting. Workarounds: serve an older date from a local NTP server (any
  time inside the broker cert's validity works), or replace the firmware. Untested; revisit in 2037.

## Commands (publish JSON to `devices/<DeviceId>/messages/devicebound/data`)

Used by the HA integration:
- `{"userSettings":{"manualControlTemp":220}}`: set point in tenths of a °C (22.0 °C).
- `{"userSettings":{"powerOn":true}}` / `false`.

Safe read-only requests (verified, the card answers on `messages/events`):
- `{"azureStatReq":true}`: connection statistics + device info (card/host model and version, SSID, RSSI).
- `{"wdStatReq":true}`: free heap, watchdog/crash log + device info.

**Never send** (they reset, restart, reflash or rewrite the card or the heater):
`hostFactoryReset`, `hostRestart`, `espRestart`, `azureConnectionString`, `hostOtaFw`, `ownOtaFw`.

### Example status message (redacted)

Pushed by the card on `devices/<DeviceId>/messages/events/...` (about 1.7 KB, marked `"heartbeat": true`,
sent every 10 minutes). `userSettings` comes in
separate messages. Temperatures are tenths of a °C.

```json
{
  "regulatorStatus": {
    "regulatorState": {
      "errorFlags": 16384, "tSet": 220, "tLimiting": 0, "regulatorOutput": 65535, "timeToTarget": 0,
      "regulatingSensor": 1, "limitingSensor": 1, "relayOn": false, "inErrorState": false,
      "limitedByLimit": false, "relayOverTemp": false, "inPowerOff": true, "remoteInput": false
    },
    "sensorReadings": [
      {"index": 0, "errorCode": 0, "tRaw": 151, "tFactory": 151, "tDynamic": 99,  "tUser": 99},
      {"index": 1, "errorCode": 0, "tRaw": 136, "tFactory": 129, "tDynamic": 129, "tUser": 129},
      {"index": 2, "errorCode": 0, "tRaw": 185, "tFactory": 185, "tDynamic": 185, "tUser": 185}
    ],
    "todaysOnMinutes": 183,
    "adaptive": {"history": [{"t": 0, "ro": 0, "age": 0}], "tStart": 682, "maxD": 204, "tMin": 720,
                 "tRange": 70, "tRangeN": 1, "tStartN": 2, "maxDN": 2, "tMinN": 1},
    "program": {"currT": 0, "nextT": 0, "nextDay": 0, "nextHour": 0, "nextMinute": 0,
                "adaptive": 0, "timer": 0, "program": 0, "mode": 0}
  },
  "device": {
    "model": "ebeco-esp", "version": "1.15", "serial": "AA:BB:CC:DD:EE:FF",
    "host": {"model": "EB500", "version": "2.28", "batch": "2404", "serial": "", "bootloader": "1.1"},
    "ip": "203.0.113.10", "ssid": "my-iot", "rssi": -50, "idle": 84
  },
  "heartbeat": true
}
```

- `tSet` 220 = set point 22.0 °C. `inPowerOff` true = switched off from HA, `relayOn` = heating right now.
- The HA integration shows `sensorReadings[1].tUser` as the current temperature; here index 1 is also the
  `regulatingSensor`. `tUser` is the calibrated value shown on the thermostat.
- `device.ip` is the **public** IP, fetched from `tools.ebecoconnect.com` (or `127.0.0.1` with the local stand-in).
- `errorFlags` 16384 (bit 14) with `inErrorState` false: meaning unknown, seen during normal operation.

There is no "get status" request. The card pushes `regulatorStatus` / `userSettings` when the thermostat
reports, which the HA entity needs before it becomes available. During the heater's startup/drying mode
nothing was sent.

Other keys in the firmware: `energyDayData`, `energyWeekData`, `energyMonthData`, `adaptiveState`,
`crashReport`, `factorySettings`, `regulatorState`, `sensorReadings`, `relayOn`, `timeToTarget`,
`inStartupWaitMode`, `errorCode`.

## Card to thermostat link (for an ESPHome port)

UART0 at 115200 baud, frames start with `55 AA` but are **not** the Tuya MCU protocol. With no
thermostat attached the card repeatedly sends short frames like `55 AA 00 20 0n 00 ..` (n = 1..6, looks
like polling) and a longer `55 AA 34 60 ..` frame. A port needs both directions sniffed in a real
thermostat (two RX inputs at 115200) while changing settings. Pad 7 is still unmapped (possibly host
reset/boot control, used for `hostOtaFw`). Any ESPHome build must target `esp32-solo1` (single core).
