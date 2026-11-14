# Hardware: breakout and wiring

## The card

- Ebeco **EB-Connect WiFi** card, plugs into the EB500 thermostat (shape of a microSD card).
- Module **ESP32-SOLO-1** (single-core ESP32-S0WD, 4 MB flash). Pinout same as WROOM-32.
- On-card LDO **AIC1733-33** (marking `EE33G`, SOT-23-5): 1 VIN, 2 GND, 3 SHDN (active-high, ON > 1.6 V,
  10k pull-down), 4 BP, 5 VOUT. The thermostat switches the card on by driving SHDN high.
- No flash encryption, no secure boot on the cards seen so far (check yours, howto step 4).

![Card front](../photos/card-front.jpg)
![Card back](../photos/card-back.jpg)

## What you need

- A **microSD-to-SD adapter** you are willing to cut up. The card slides in, wires go on the SD pads.
- A **CP2102** USB-serial module with **3V3, DTR (often labelled RST/DTR), TXD, RXD, GND, 5V** pins.
  Its TXD must idle at 3.2-3.4 V (measure it). Use a USB data cable, not a charge-only one.
- Soldering iron, thin wire, a jumper wire, a multimeter.

## Pin map

SD adapter pads counted **from the right**, contact side up, bevel top-left. The adapter has 9 pads for
8 card contacts: pads 3 and 6 are the same GND contact. Pad 9 sits at the far edge next to pad 1.

| Pad | Card signal                       | Connect to                                       |
|-----|-----------------------------------|--------------------------------------------------|
| 1   | TXD0 (module pin 35)              | CP2102 **RXD**                                   |
| 2   | RXD0 (module pin 34)              | CP2102 **TXD**                                   |
| 3   | GND (module pin 38)               | CP2102 **GND**                                   |
| 4   | IO0 (module pin 25)               | jumper to pad 6 = download mode                  |
| 5   | Power in (LDO VIN)                | CP2102 **5V**                                    |
| 6   | GND                               | other end of the IO0 jumper                      |
| 7   | unknown                           | leave unconnected                                |
| 8   | EN (module pin 3, chip reset)     | CP2102 **DTR** (scripts pulse it to reset)       |
| 9   | LDO SHDN / enable (10k pull-down) | CP2102 **3V3** (required, else the card is off)  |

![Adapter pads](../photos/adapter-pads.jpg)
![Wiring](../photos/wiring.jpg)

Rules:
- Never connect CP2102 **3V3 to pad 5**, and never put **5 V on anything except pad 5** (pad 9 may take 3V3 or 5V).
- Pads 1/2 swapped is the most common mistake. Check each wire with the multimeter (continuity).
- Pad 8 is optional for the first steps (replug USB to reset instead), but the long flash dump and the
  writes use it: the scripts pulse DTR to reset the chip into download mode and retry.
- With the IO0 jumper in, a reset boots into the ROM bootloader (download mode). Without it, the card
  runs its firmware.

## Serial link quirks (seen on this setup)

- The link drops bytes on long transfers. esptool's normal `read-flash` fails; `scripts/dump.py` reads
  64-byte blocks with retries and reconnects, and verifies with the chip's own MD5.
- The ROM bootloader stays at 115200 baud.
- macOS raises DTR when a port opens, which would hold EN low. `scripts/esp_conn.py` opens the port with
  DTR released, so use the scripts rather than plain `esptool` once pad 8 is wired.
- The ROM assumes 2 MB flash until told otherwise ("Flash read error 0109" above 0x200000); the scripts
  set 4 MB.
