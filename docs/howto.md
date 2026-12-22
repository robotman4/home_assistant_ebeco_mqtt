# Step by step

Placeholders used below, replace with yours:

| Placeholder           | Meaning                                                      |
|-----------------------|--------------------------------------------------------------|
| `mqtt.example.com`    | DNS name of your broker (must resolve on the card's WiFi)    |
| `192.168.1.10`        | the host running Docker / Mosquitto                          |
| `192.168.20.0/24`, `192.168.20.1` | IoT WiFi network and its router                  |
| `AA-BB-CC-DD-EE-FF`   | the card's DeviceId (its MAC with dashes, printed in step 7) |
| `my-iot`, `changeme`  | the card's WiFi SSID and password                            |

> Modifying the card voids the warranty and can brick it. Keep the backup from step 5 safe:
> it is the only way back, and it contains the card's secret Azure key.

## 1. Build the breakout

Cut the SD adapter and solder wires per [hardware.md](hardware.md). Leave pad 8 unconnected for now,
put the IO0 jumper (pad 4 to pad 6) in.

## 2. Check the adapter (card NOT connected)

CP2102 plugged in, multimeter on DC volts:
- TXD to GND: **3.2-3.4 V**. Above 3.6 V: stop, the adapter will damage the ESP32.
- 5V to GND: about 5 V.

## 3. Tools

```bash
git clone https://github.com/robotman4/home_assistant_ebeco_mqtt.git && cd home_assistant_ebeco_mqtt
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
ls /dev/cu.*                       # macOS; Linux: /dev/ttyUSB*
export PORT=/dev/cu.usbserial-XXXX
```

No serial port at all: charge-only cable. USB device but no port: install the CP210x driver.

## 4. First contact and go/no-go (read-only)

Card wired, IO0 jumper in, pad 8 still free. Replug USB before each command (that resets the card into
download mode):

```bash
esptool --port "$PORT" --baud 115200 --before no-reset --after no-reset chip-id
esptool --port "$PORT" --baud 115200 --before no-reset --after no-reset flash-id
espefuse --port "$PORT" --before no-reset summary > efuse_summary.txt
grep -E 'FLASH_CRYPT_CNT|ABS_DONE|DISABLE_DL_(EN|DE)CRYPT' efuse_summary.txt
```

Expect ESP32-S0WD, single core, 4 MB flash. **Stop** if `FLASH_CRYPT_CNT` is not 0, `ABS_DONE_0/1` is
true, or `DISABLE_DL_ENCRYPT/DECRYPT` is set: flash encryption or secure boot is on and this method
does not work. Never run any `espefuse burn*` command.

Nothing at all? Swap the wires on pads 1 and 2.

## 5. Full backup (read-only)

Now connect **pad 8 to CP2102 DTR**. The scripts reset the card through it.

```bash
mkdir -p backups
python scripts/dump.py backups/flash-a.bin      # slow (64-byte blocks with retries), expect 15-60 min
python scripts/dump.py backups/flash-b.bin
shasum -a 256 backups/flash-*.bin                # must be identical
python scripts/dump.py --md5 0 0x400000          # chip's own MD5 of the flash ...
md5 backups/flash-a.bin                          # ... must match this
```

Copy `backups/` somewhere safe off the machine. Do not commit it (it is in `.gitignore`).

## 6. Broker certificate

One self-signed cert, valid 100 years. The card will trust exactly this cert, so back up the key:
a new cert means patching the card again.

```bash
mkdir -p certs && H=mqtt.example.com
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 36500 \
  -keyout certs/mqtt.key -out certs/mqtt.crt -subj "/CN=$H" \
  -addext "subjectAltName=DNS:$H" -addext "basicConstraints=critical,CA:TRUE" \
  -addext "keyUsage=critical,digitalSignature,keyCertSign" -addext "extendedKeyUsage=serverAuth"
chmod 600 certs/mqtt.key
```

For a second card, reuse the same cert and key.

## 7. Build the patched images (offline)

```bash
mkdir -p work
python scripts/patch_fw.py --selftest backups/flash-a.bin        # must say "selftest OK"
python scripts/patch_fw.py backups/flash-a.bin certs/mqtt.crt work/app.bin
read -r WIFI_SSID; read -rs WIFI_PWD; export WIFI_SSID WIFI_PWD  # typed, not saved in shell history
python scripts/nvs_edit.py backups/flash-a.bin mqtt.example.com work/nvs.bin
unset WIFI_PWD
python scripts/otadata.py backups/flash-a.bin work/otadata.bin
```

`nvs_edit.py` prints the **DeviceId**: note it, it is the serial for Home Assistant. The WiFi must be
2.4 GHz (WPA2/WPA3). `patch_fw.py` assumes the stock app in ota_0 and `otadata.py` refuses if ota_1 is
already active.

## 8. Write (this changes the card)

IO0 jumper in, pad 8 on DTR:

```bash
python scripts/flash_write.py 0x190000 work/app.bin 0x9000 work/nvs.bin 0xd000 work/otadata.bin
```

Each region is written, then checked with the chip's MD5; "OK" for all three or it exits. `work/`
contains your WiFi password and device key: delete it when done (`rm -r work`).

## 9. Bench boot test (optional)

Remove the IO0 jumper and reset (replug). With the WiFi and broker from the next steps in place, the
card shows up in the broker log within a minute. Without a thermostat it sends nothing else.

## 10. Broker (Mosquitto in Docker, next to Home Assistant)

In the directory with Home Assistant's `compose.yml`:

```bash
mkdir -p mosquitto/config/certs mosquitto/data
cp <repo>/mosquitto/mosquitto.conf <repo>/mosquitto/acl_devices mosquitto/config/
cp <repo>/certs/mqtt.crt <repo>/certs/mqtt.key mosquitto/config/certs/
touch mosquitto/config/passwd
sudo chown -R 1883:1883 mosquitto && sudo chmod 600 mosquitto/config/certs/mqtt.key mosquitto/config/passwd mosquitto/config/acl_devices
```

Paste `mosquitto/compose.snippet.yml` under `services:`, then:

```bash
docker compose up -d mosquitto
docker compose run --rm mosquitto mosquitto_passwd /mosquitto/config/passwd homeassistant   # no -c: file exists
docker compose run --rm --entrypoint chown mosquitto -R mosquitto:mosquitto /mosquitto/config
docker compose restart mosquitto
docker compose logs --tail 20 mosquitto      # "Opening ipv4 listen socket on port 8883", no errors
```

Listeners (see `mosquitto.conf`):
- **1883**: plain MQTT, password required, full access. Home Assistant and other LAN devices
  (one `mosquitto_passwd` user each). Keep it off the internet.
- **8883**: TLS with your cert, anonymous (the card's Azure SAS token cannot be checked). The ACL limits
  each client to `devices/<its client id>/#`.

Open TCP 8883 (and 1883 if used) in the host firewall.

Test from your computer:
```bash
openssl s_client -connect mqtt.example.com:8883 -verify_hostname mqtt.example.com -CAfile certs/mqtt.crt </dev/null | grep 'Verify return code'
# Verify return code: 0 (ok)
```

## 11. Network for the card

The card's WiFi (an isolated IoT network is fine) must allow:
1. **DNS**: `mqtt.example.com` resolves to `192.168.1.10` from the IoT network's DNS server. The card
   asks the router (its DHCP DNS, e.g. `192.168.20.1`) on UDP 53. If the IoT firewall filters traffic to
   the router itself, allow that explicitly: a card without DNS keeps running on cached answers, then
   fails to reconnect at its next token renewal (~95 min) and stays offline.
2. **TCP 8883** from the IoT network to `192.168.1.10`.
3. **NTP**: the card syncs `pool.ntp.org` before it connects. Without internet access, override
   `pool.ntp.org` in the router's DNS to a local NTP server (most routers run one, e.g. `192.168.20.1`),
   or redirect UDP 123 to it. This was the step that made it work here.

If the router NATs between networks, the card shows up in the broker log with the router's address.
Harmless: the ACL uses the client id.

### 11b. Optional: no internet at all (local `GetIpAddress`)

Besides NTP and MQTT, the card calls `https://tools.ebecoconnect.com/api/GetIpAddress` (TCP 443) about
**every 12 minutes**. It is a check in the card's WiFi manager; the answer (your public IP as plain text)
ends up in `device.ip` in the status messages. With internet blocked the check fails; one
`exceeded timeout` was seen after blocking it, but DNS was broken at the same time (see 11.1), so it is
not proven that a failing `GetIpAddress` alone disconnects the card. Answering it locally keeps the card
doing exactly what it does online, and fills `device.ip`.

Fix: answer it locally. The card trusts your broker cert, which is a CA, so a cert for
`tools.ebecoconnect.com` signed by it is accepted.

1. Cert, signed by the broker CA from step 6:
   ```bash
   H=tools.ebecoconnect.com
   openssl ecparam -name prime256v1 -genkey -noout -out certs/tools.key && chmod 600 certs/tools.key
   openssl req -new -key certs/tools.key -subj "/CN=$H" -out tools.csr
   printf 'subjectAltName=DNS:%s\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n' $H > ext.cnf
   openssl x509 -req -in tools.csr -CA certs/mqtt.crt -CAkey certs/mqtt.key -CAcreateserial -days 36500 -sha256 -extfile ext.cnf -out certs/tools.crt
   rm tools.csr ext.cnf; openssl verify -CAfile certs/mqtt.crt -verify_hostname $H certs/tools.crt
   ```
2. A static answer: [`ebeco-ip/`](../ebeco-ip) serves `127.0.0.1` with busybox `httpd` (about 1 MB RAM)
   behind Traefik, which terminates TLS. Copy `ebeco-ip/www` to `./volumes/ebeco-ip/www` next to your
   compose file and add `ebeco-ip/compose.snippet.yml` under `services:`.
3. Traefik: enable the file provider (`--providers.file.directory=/certs/dynamic`, on a mounted folder)
   and put `ebeco-ip/traefik-dynamic/ebeco-tools.yml` plus `tools.crt` / `tools.key` in it. Restart Traefik.
4. DNS: `tools.ebecoconnect.com` -> `192.168.1.10` (the Traefik host) for the card's DNS.
5. Firewall: allow the IoT network to `192.168.1.10` TCP **443**, keep DNS (UDP 53), UDP 123 and TCP 8883, block
   everything else.

Test from your computer, like the card (TLS 1.2, only your CA trusted):
```bash
curl --http1.1 --tlsv1.2 --tls-max 1.2 --cacert certs/mqtt.crt https://tools.ebecoconnect.com/api/GetIpAddress
# 127.0.0.1
```
The Traefik access log then shows the card's request every 12 minutes, and status messages carry
`"ip": "127.0.0.1"`. Without Traefik, any TLS-capable web server with that cert works the same way.

## 12. Install the card

Power off the thermostat circuit, insert the card, power on. Broker log:

```
New client connected from ... as AA-BB-CC-DD-EE-FF (p4, c0, k60, u'mqtt.example.com/AA-BB-CC-DD-EE-FF/?api-version=2020-09-30...')
Client AA-BB-CC-DD-EE-FF negotiated TLSv1.2 cipher ECDHE-ECDSA-AES256-GCM-SHA384
AA-BB-CC-DD-EE-FF 1 devices/+/messages/devicebound/#
```

## 13. Home Assistant

1. **Settings > Devices & services > Add integration > MQTT**: broker `mosquitto`, port `1883`,
   user `homeassistant` and its password.
2. Marketplace (HACS) > custom repositories > `https://github.com/robotman4/home_assistant_ebeco_mqtt`, type **Integration** > download
   **Ebeco MQTT** > restart HA.
3. **Add integration > Ebeco MQTT**, serial `AA-BB-CC-DD-EE-FF`.

The climate entity becomes available with the card's first status heartbeat (every 10 minutes).

## 14. Check it end to end

MQTT integration > Configure > **Listen to a topic** `devices/AA-BB-CC-DD-EE-FF/#` > Start listening,
then **Publish a packet** to `devices/AA-BB-CC-DD-EE-FF/messages/devicebound/data` with payload
`{"azureStatReq":true}`. The card answers with `azureStat` and device info. Read-only and safe; see
[firmware-notes.md](firmware-notes.md) for the commands you must never send.

## Rollback

Boot the stock firmware again (it still sits untouched in ota_0):

```bash
dd if=backups/flash-a.bin of=otadata-orig.bin bs=4096 skip=13 count=2   # 0xd000, 8 KB
dd if=backups/flash-a.bin of=nvs-orig.bin bs=4096 skip=9 count=4        # 0x9000, 16 KB (Azure host, old WiFi)
python scripts/flash_write.py 0xd000 otadata-orig.bin 0x9000 nvs-orig.bin
```

Last resort: write the whole backup (`python scripts/flash_write.py 0x0 backups/flash-a.bin`).

## Troubleshooting

| Symptom | Cause / fix |
|---------|-------------|
| No serial port | charge-only USB cable |
| esptool "Failed to connect" | IO0 jumper missing, pads 1/2 swapped, pad 9 not at 3V3 |
| Plain esptool hangs once pad 8 is wired | macOS raises DTR on open and holds EN low; use the scripts |
| `read-flash` aborts ("No more data", "Invalid head of packet") | flaky link; use `scripts/dump.py` |
| "Flash read error 0109" above 2 MB | ROM default flash size; the scripts set 4 MB |
| Card on WiFi, nothing in the broker log | NTP blocked (step 11.3), DNS, or TCP 8883 blocked |
| Card answers ping but makes no attempt on 8883 | a router policy for the IoT segment blocks DNS/NTP/8883; a packet capture on the router shows which |
| `mosquitto_passwd -c`: "File exists" | newer Mosquitto: drop `-c` when the file exists |
| Mosquitto: "Unable to open pwfile" | ownership; run the `chown` line from step 10 |
| `wrong version number` in the broker log | something spoke plain TCP to 8883 (e.g. a telnet test) |
| Card stops reconnecting a while after blocking internet (ping still works) | DNS to the router was only allowed by the internet rule; allow UDP 53 to the router (step 11.1) |
| `exceeded timeout` in the broker log after blocking internet | check DNS first (step 11.1); the `GetIpAddress` check (TCP 443) also fails without internet, serve it locally (step 11b) |
