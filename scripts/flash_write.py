"""WRITES TO THE CARD. Make and verify a full backup first (docs/howto.md, step 5).
Writes each <addr> <file> pair via the ROM bootloader (uncompressed), then checks the on-chip MD5.
Retries a region (fresh reset + reconnect) if the write or the check fails.
Usage: python flash_write.py 0x190000 work/app_patched.bin [0x9000 work/nvs_patched.bin ...]
"""
import sys, hashlib
from esptool.cmds import write_flash
from esp_conn import connect

pairs = [(int(a, 16), f) for a, f in zip(sys.argv[1::2], sys.argv[2::2])]
for addr, path in pairs:
    data = open(path, "rb").read()
    want = hashlib.md5(data).hexdigest()
    for attempt in range(1, 4):
        esp = connect()
        try:
            write_flash(esp, [(addr, data)], no_compress=True, no_progress=True)
            got = esp.flash_md5sum(addr, len(data))
        except Exception as e:
            print(f"{path} @ {addr:#x}: attempt {attempt} failed: {e}", flush=True)
            esp._port.close()
            continue
        esp._port.close()
        if got == want:
            print(f"OK {path} @ {addr:#x} ({len(data)} bytes), md5 {got}", flush=True)
            break
        print(f"{path} @ {addr:#x}: md5 mismatch {got} != {want}, retrying", flush=True)
    else:
        sys.exit(f"FAILED {path} @ {addr:#x}")
