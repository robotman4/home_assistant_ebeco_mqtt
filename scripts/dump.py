"""Read-only flash dump over the ESP32 ROM bootloader: 64-byte blocks, retry per block,
automatic reset+reconnect. The serial link drops bytes and the chip sometimes resets mid-read.
Wiring: CP2102 DTR -> pad 8 (ESP32 EN), IO0 jumper in, so a DTR pulse = clean boot into download mode.
Usage: python dump.py backups/flash-X.bin [start_hex] [length_hex]
       python dump.py --md5 [start_hex] [length_hex]   # on-chip MD5, to verify a dump
"""
import sys, time, hashlib
from esp_conn import connect

out = sys.argv[1]
start = int(sys.argv[2], 16) if len(sys.argv) > 2 else 0
length = int(sys.argv[3], 16) if len(sys.argv) > 3 else 0x400000
BLK = 64
esp = connect()
if out == "--md5":  # on-chip MD5 of the range, computed by the ROM from flash (no serial data path)
    print("MD5", esp.flash_md5sum(start, length), flush=True)
    sys.exit()
data, retries, reconnects, t0 = bytearray(), 0, 0, time.time()
while len(data) < length:
    off = start + len(data)
    for attempt in range(10):
        try:
            data += esp.read_flash_slow(off, min(BLK, length - len(data)), None)
            break
        except Exception as e:
            retries += 1
            if attempt >= 2:  # repeated failures: chip probably reset, start over cleanly
                print(f"reconnect @0x{off:x} ({e})", flush=True)
                esp._port.close(); esp = connect(); reconnects += 1
            else:
                time.sleep(0.2); esp.flush_input()
    else:
        sys.exit(f"GAVE UP at 0x{off:x}")
    if len(data) % 0x20000 == 0:
        print(f"{time.strftime('%T')} {len(data)*100//length}% retries={retries} reconnects={reconnects} "
              f"{len(data)/(time.time()-t0)/1024:.1f} KB/s", flush=True)
open(out, "wb").write(data)
print("DONE", out, hashlib.sha256(data).hexdigest(), flush=True)
