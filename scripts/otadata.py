"""Build an otadata partition (0xd000, 8 KB) that makes the bootloader start ota_1.
Keeps the existing entry, writes a newer sequence number into the other sector.
Usage: python scripts/otadata.py <dump.bin> <out_otadata.bin>
Self-check: python scripts/otadata.py --selftest
Rollback to the original firmware: write the otadata from your backup back to 0xd000.
"""
import sys, struct, zlib

OTA_OFF, SECTOR = 0xD000, 0x1000


def entry(seq: int) -> bytes:
    """One esp_ota_select_entry_t: seq, 20 bytes label (unused), state 2 = VALID, crc32 of seq."""
    return struct.pack("<I", seq) + b"\xff" * 20 + struct.pack("<II", 2, zlib.crc32(struct.pack("<I", seq), 0xFFFFFFFF))


def valid_seq(sector: bytes):
    seq, crc = struct.unpack_from("<I", sector, 0)[0], struct.unpack_from("<I", sector, 28)[0]
    return seq if seq not in (0, 0xFFFFFFFF) and crc == zlib.crc32(sector[:4], 0xFFFFFFFF) else None


def build(otadata: bytes) -> bytes:
    secs = [otadata[:SECTOR], otadata[SECTOR:2 * SECTOR]]
    seqs = [valid_seq(s) for s in secs]
    cur = max([s for s in seqs if s] or [0])
    if cur and (cur - 1) % 2 == 1:
        sys.exit(f"otadata seq {cur} already selects ota_1; nothing to do (check which slot is active first)")
    new = cur + 1                                  # (new - 1) % 2 == 1 -> ota_1
    target = 0 if seqs[0] != cur else 1            # overwrite the sector NOT holding the current entry
    secs[target] = entry(new) + b"\xff" * (SECTOR - 32)
    print(f"otadata: current seq {cur} (ota_0) -> new seq {new} in sector {target} (boots ota_1)")
    return secs[0] + secs[1]


if __name__ == "__main__":
    if sys.argv[1] == "--selftest":
        # The layout seen on a stock card: seq 1 in sector 0, sector 1 empty. Expected result known to boot ota_1.
        stock = entry(1) + b"\xff" * (SECTOR - 32) + b"\xff" * SECTOR
        out = build(stock)
        assert out[:SECTOR] == stock[:SECTOR] and valid_seq(out[SECTOR:]) == 2
        assert entry(2).hex() == "02000000" + "ff" * 20 + "02000000" + struct.pack("<I", zlib.crc32(b"\2\0\0\0", 0xFFFFFFFF)).hex()
        print("selftest OK")
    else:
        dump, out = sys.argv[1:3]
        open(out, "wb").write(build(open(dump, "rb").read()[OTA_OFF:OTA_OFF + 2 * SECTOR]))
        print(f"wrote {out}: flash it at {OTA_OFF:#x}")
